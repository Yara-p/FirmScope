"""生成发给朋友的安装包（用户 2026-12-15）：release/FirmScope-windows-<日期>.zip 和 FirmScope-mac-<日期>.zip。

    backend\\.venv\\Scripts\\python scripts\\make_release.py            # 先构建前端，再打包
    backend\\.venv\\Scripts\\python scripts\\make_release.py --no-build # 用现有 frontend/dist

- 文件清单 = git 跟踪的文件 + 未被 .gitignore 排除的新文件（取工作区当前内容），所以 .env、backend/data（数据库、
  收藏、聊天、笔记、缓存）、node_modules 天然不在内；再按下面的规则去掉开发用文件，加上已构建的 frontend/dist。
- 打包后逐个文件检查：不能有数据库 / .env；文本里不能出现你 backend/.env 里的任何密钥值、SEC User-Agent、
  本机用户目录。发现就报错、不生成压缩包（只报文件名和是哪一项，不打印值）。
- Mac 版：zip 里给 .command 设可执行权限；在 Mac 上用 scripts/make-mac-dmg.sh 转成 dmg（不签名）。
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import stat
import subprocess
import sys
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "release"

EXCLUDE_PREFIXES = (".claude/", "backend/tests/", "backend/scripts/", "frontend/", "docs/", "deploy/")
EXCLUDE_FILES = {"CLAUDE.md", ".gitattributes", "scripts/make-icons.ps1", "scripts/make_release.py",
                 "scripts/make-mac-dmg.sh"}
DOCS_KEEP = {"docs/朋友安装说明.md", "docs/iPhone使用.md"}
WINDOWS_ONLY = (".ps1", ".bat")
MAC_ONLY = (".command",)
FORBIDDEN_NAMES = re.compile(r"(^|/)(\.env|.*\.db|.*\.sqlite3?|.*\.db-wal|.*\.db-shm)$")
TEXT_EXT = {".py", ".md", ".yaml", ".yml", ".txt", ".ps1", ".bat", ".command", ".sh", ".ini", ".toml", ".mako",
            ".json", ".html", ".js", ".css", ".svg", ".webmanifest", ".example", ""}


def git_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode("utf-8")
    return sorted({p for p in out.split("\0") if p and (ROOT / p).is_file()})


def keep(path: str) -> bool:
    if path in DOCS_KEEP:
        return True
    if path in EXCLUDE_FILES or path.startswith(EXCLUDE_PREFIXES):
        return False
    return "/__pycache__/" not in path


def build_frontend() -> None:
    npm = shutil.which("npm") or shutil.which("npm.cmd")
    if npm is None:
        cand = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "nodejs" / "npm.cmd"
        npm = str(cand) if cand.is_file() else None
    if npm is None:
        sys.exit("找不到 npm：安装 Node.js，或加 --no-build 用现有 frontend/dist")
    env = dict(os.environ)
    env["PATH"] = str(Path(npm).parent) + os.pathsep + env.get("PATH", "")
    fe = ROOT / "frontend"
    if not (fe / "node_modules").is_dir():
        subprocess.run([npm, "ci"], cwd=fe, check=True, env=env)
    subprocess.run([npm, "run", "build"], cwd=fe, check=True, env=env)


def secrets() -> dict[str, str]:
    """backend/.env 里所有非空值（密钥、口令、User-Agent 及其中的邮箱）+ 本机用户目录。只用于比对，不输出。"""
    found: dict[str, str] = {}
    env = ROOT / "backend" / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" not in line or line.lstrip().startswith("#"):
                continue
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if len(v) >= 6 and not v.startswith(("http://localhost", "sqlite:")) and not v.isdigit():
                found[k.strip()] = v
                if k.strip() == "SEC_USER_AGENT":
                    for m in re.findall(r"[^\s@]+@[^\s@]+", v):
                        found["SEC_USER_AGENT 邮箱"] = m
    home = Path.home()
    found["用户目录"] = str(home)
    found["用户目录（/）"] = home.as_posix()
    user = os.environ.get("USERNAME") or os.environ.get("USER")
    if user and len(user) >= 4:
        found["用户名路径"] = f"Users\\{user}"
        found["用户名路径（/）"] = f"Users/{user}"
    return found


def scan(files: dict[str, Path]) -> list[str]:
    problems = []
    needles = {k: v.lower() for k, v in secrets().items()}
    for arc, src in files.items():
        if FORBIDDEN_NAMES.search(arc) or arc.startswith("backend/data/"):
            problems.append(f"{arc}：不允许打包的文件（数据库 / .env / 本机数据）")
            continue
        if src.suffix.lower() not in TEXT_EXT and not arc.startswith("frontend/dist/assets/"):
            continue
        try:
            text = src.read_text(encoding="utf-8").lower()
        except UnicodeDecodeError:
            continue
        for k, v in needles.items():
            if v in text:
                problems.append(f"{arc}：包含 {k}")
        if "sk-ant-" in text:
            problems.append(f"{arc}：包含疑似 Anthropic 密钥（sk-ant-）")
    return problems


def write_zip(target: Path, files: dict[str, Path], top: str) -> None:
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for arc, src in sorted(files.items()):
            info = zipfile.ZipInfo.from_file(src, f"{top}/{arc}")
            executable = arc.endswith((".command", ".sh"))
            info.external_attr = ((0o755 if executable else 0o644) | stat.S_IFREG) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            data = src.read_bytes()
            if executable:
                data = data.replace(b"\r\n", b"\n")
            z.writestr(info, data)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser()
    p.add_argument("--no-build", action="store_true")
    args = p.parse_args()
    if not args.no_build:
        build_frontend()
    dist = ROOT / "frontend" / "dist"
    if not (dist / "index.html").is_file():
        sys.exit("缺少 frontend/dist/index.html")

    base = {f: ROOT / f for f in git_files() if keep(f)}
    for f in dist.rglob("*"):
        if f.is_file():
            base[f.relative_to(ROOT).as_posix()] = f
    missing = [d for d in DOCS_KEEP if d not in base]
    if missing:
        print(f"注意：缺少文档 {missing}")

    problems = scan(base)
    if problems:
        print("发现不能分发的内容，未生成安装包：")
        for x in problems:
            print("  - " + x)
        return 1

    dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    if dirty:
        print("注意：工作区有未提交的改动，安装包包含它们的当前内容。")

    OUT.mkdir(exist_ok=True)
    stamp = date.today().strftime("%Y%m%d")
    win = {a: s for a, s in base.items() if not a.endswith(MAC_ONLY)}
    mac = {a: s for a, s in base.items() if not a.endswith(WINDOWS_ONLY)}
    for name, files in (("windows", win), ("mac", mac)):
        target = OUT / f"FirmScope-{name}-{stamp}.zip"
        write_zip(target, files, "FirmScope")
        print(f"{target}  {len(files)} 个文件  {target.stat().st_size / 1e6:.1f} MB")
    print("Mac dmg：把 mac 压缩包和 scripts/make-mac-dmg.sh 一起拷到 Mac 上，运行 bash make-mac-dmg.sh <压缩包>")
    return 0


if __name__ == "__main__":
    sys.exit(main())
