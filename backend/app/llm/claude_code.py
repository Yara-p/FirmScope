"""claude_code 后端：子进程调用本机 Claude Code CLI（claude -p），用订阅额度（SPEC 6.1）。

调用要求（官方文档 https://code.claude.com/docs/en/cli-reference 、/headless 、/authentication）：
- 子进程环境删除 ANTHROPIC_API_KEY / ANTHROPIC_AUTH_TOKEN（-p 模式下只要存在就走 API 计费）。
  另外删除所有 CLAUDE* / ANTHROPIC* 变量：从 Claude 桌面 App 启动的进程会继承 CLAUDE_CODE_SIMPLE（等同 --bare，
  不读订阅登录）、ANTHROPIC_BASE_URL 等会话变量。不使用 --bare。
- 纯对话：--tools "" 禁用内置工具，--disallowedTools "mcp__*" 禁用 MCP 工具，--no-session-persistence 不留会话。
- 工作目录：CLAUDE.md 会从工作目录逐级向上加载，所以专用空目录放在项目之外
  （默认 %LOCALAPPDATA%/FirmScope/claude_workdir；Mac 为 ~/Library/Application Support/FirmScope/claude_workdir；
  config/llm_routing.yaml 可改）。
- 结构化输出：--output-format stream-json --verbose --json-schema，读取最后的 result 事件的 structured_output，
  再用 jsonschema 校验。用 stream-json 是为了拿到 rate_limit_event（订阅 5 小时 / 7 天窗口的已用比例，
  2026-12-03 实测存在，官方文档未写明；取不到时只是不显示额度，不影响抽取）。
- prompt 从 stdin 传入（避开 Windows 命令行长度限制；stdin 上限 10MB）。
- 额度用尽：文档没有写 -p 模式的错误格式和退出码，只给了交互界面的文字
  （"You've hit your session limit · resets 3:45pm"）。这里按文字匹配识别，识别出来抛 LLMRateLimited；
  其他错误一律抛 LLMError，批处理同样停下，不会静默继续。
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jsonschema

from app.config import BACKEND_DIR, REPO_ROOT, get_settings, load_yaml_config
from app.llm.base import (
    ChatControl,
    ChatDone,
    LLMError,
    LLMJsonResult,
    LLMNotConfigured,
    LLMParseError,
    LLMProvider,
    LLMRateLimited,
    LLMRequest,
    LLMUsage,
)

_PARSE_ATTEMPTS = 2
_ENV_DROP_PREFIXES = ("ANTHROPIC_", "CLAUDE", "CLAUDECODE")


# ---------------------------------------------------------------- CLI 查找

def _version_key(path: str) -> tuple[int, ...]:
    m = re.search(r"[\\/](\d+(?:\.\d+)+)[\\/]", path)
    return tuple(int(x) for x in m.group(1).split(".")) if m else (0,)


def find_cli() -> str:
    """按顺序：.env 的 CLAUDE_CLI_PATH → PATH 上的 claude → ~/.local/bin/claude(.exe) 等固定位置
    （Mac 另查 Homebrew）→ Claude 桌面 App 自带的 CLI（取版本号最大的）。"""
    configured = get_settings().claude_cli_path
    if configured:
        if Path(configured).is_file():
            return configured
        raise LLMNotConfigured(f"CLAUDE_CLI_PATH 指向的文件不存在：{configured}")
    found = shutil.which("claude")
    if found:
        return found
    home = Path.home()
    # 官方原生安装器放在 ~/.local/bin；Mac 上从 Finder 双击启动时 PATH 往往不含它和 Homebrew 目录
    fixed = [home / ".local" / "bin" / "claude.exe", home / ".local" / "bin" / "claude",
             home / ".claude" / "local" / "claude"]
    if sys.platform == "darwin":
        fixed += [Path("/opt/homebrew/bin/claude"), Path("/usr/local/bin/claude")]
    for p in fixed:
        if p.is_file():
            return str(p)
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")
        roaming = os.environ.get("APPDATA") or str(home / "AppData" / "Roaming")
        candidates = (glob.glob(os.path.join(local, "Claude-Data", "*", "claude-code", "*", "*", "claude.exe"))
                      + glob.glob(os.path.join(roaming, "Claude", "claude-code", "*", "claude.exe")))
    else:
        support = home / "Library" / "Application Support" / "Claude"
        candidates = glob.glob(str(support / "claude-code" / "*" / "claude"))
    if candidates:
        return max(candidates, key=_version_key)
    raise LLMNotConfigured("找不到 Claude Code CLI：请安装（https://code.claude.com/docs/en/setup）"
                           "或在 backend/.env 设置 CLAUDE_CLI_PATH")


def clean_env(base: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ if base is None else base)
    for k in list(env):
        if k.upper().startswith(_ENV_DROP_PREFIXES):
            del env[k]
    return env


def parse_stream(stdout: str) -> dict[str, Any] | None:
    """解析 stream-json（每行一个事件）：返回 result 事件，附带 _rate_limit（最后一个 rate_limit_event 的
    rate_limit_info）和 _api_key_source（init 事件；订阅登录时为 "none"）。
    兼容整段只有一个 JSON 对象的旧输出格式。"""
    if not stdout:
        return None
    result: dict[str, Any] | None = None
    rate_limit = None
    key_source = None
    single = None
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        single = ev if single is None else single
        t = ev.get("type")
        if t == "result":
            result = ev
        elif t == "rate_limit_event" and isinstance(ev.get("rate_limit_info"), dict):
            rate_limit = ev["rate_limit_info"]
        elif t == "system" and ev.get("subtype") == "init":
            key_source = ev.get("apiKeySource")
    if result is None:
        try:
            whole = json.loads(stdout)
        except json.JSONDecodeError:
            whole = None
        result = whole if isinstance(whole, dict) else (single if single and "type" not in single else None)
    if result is None:
        return None
    if rate_limit is not None:
        result["_rate_limit"] = rate_limit
    if key_source is not None:
        result["_api_key_source"] = key_source
    return result


def app_data_dir() -> Path:
    """项目之外的本机数据目录：Windows %LOCALAPPDATA%/FirmScope；Mac ~/Library/Application Support/FirmScope；
    其他 ~/.local/share/FirmScope。"""
    home = Path.home()
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA") or str(home / "AppData" / "Local")) / "FirmScope"
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "FirmScope"
    return Path(os.environ.get("XDG_DATA_HOME") or str(home / ".local" / "share")) / "FirmScope"


def workdir() -> Path:
    cfg = (load_yaml_config("llm_routing").get("claude_code") or {})
    raw = cfg.get("workdir")
    if raw:
        p = Path(os.path.expandvars(os.path.expanduser(raw)))
        if not p.is_absolute():
            p = BACKEND_DIR / p
    else:
        p = app_data_dir() / "claude_workdir"
    p = p.resolve()
    if p == REPO_ROOT or REPO_ROOT in p.parents:
        raise LLMNotConfigured(f"claude_code 工作目录 {p} 在项目内，会加载项目 CLAUDE.md；请放到项目外")
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- 限流识别

_LIMIT_PATTERNS = [
    re.compile(r"hit your (?:[\w ]+ )?limit", re.I),
    re.compile(r"usage limit reached", re.I),
    re.compile(r"rate[_ ]limit", re.I),
]
_RESET_RE = re.compile(r"resets?\s+(?:at\s+)?([^\n·|()]+?)(?:\s*\(([^)]+)\))?\s*(?:$|[.\n·|])", re.I)
_EPOCH_RE = re.compile(r"limit reached\|(\d{9,11})", re.I)
_WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _parse_clock(s: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", s.strip(), re.I)
    if not m:
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    return (h, mi) if h < 24 and mi < 60 else None


def parse_reset(text: str, now: datetime | None = None) -> tuple[str | None, datetime | None]:
    """从限流提示中取恢复时间。返回（原文，解析出的 UTC 时间或 None）。按本机时区理解，不带时区信息时可能有偏差。"""
    m = _EPOCH_RE.search(text)
    if m:
        dt = datetime.fromtimestamp(int(m.group(1)), UTC)
        return m.group(1), dt
    m = _RESET_RE.search(text)
    if not m:
        return None, None
    raw = m.group(1).strip()
    now_local = (now or datetime.now(UTC)).astimezone()
    parts = raw.split()
    target = None
    if parts and parts[0][:3].lower() in _WEEKDAYS and len(parts) >= 2:
        clock = _parse_clock(" ".join(parts[1:]))
        if clock:
            days = (_WEEKDAYS.index(parts[0][:3].lower()) - now_local.weekday()) % 7
            target = (now_local + timedelta(days=days)).replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
            if target <= now_local:
                target += timedelta(days=7)
    else:
        clock = _parse_clock(raw)
        if clock:
            target = now_local.replace(hour=clock[0], minute=clock[1], second=0, microsecond=0)
            if target <= now_local:
                target += timedelta(days=1)
        else:
            for fmt in ("%b %d", "%b %d, %I%p", "%b %d %I%p", "%b %d, %I:%M%p", "%b %d %I:%M%p"):
                try:
                    d = datetime.strptime(raw.title().replace("Am", "AM").replace("Pm", "PM"), fmt)
                except ValueError:
                    continue
                target = d.replace(year=now_local.year, tzinfo=now_local.tzinfo)
                if target < now_local - timedelta(days=1):
                    target = target.replace(year=now_local.year + 1)
                break
    return raw, (target.astimezone(UTC) if target else None)


def looks_rate_limited(text: str) -> bool:
    return any(p.search(text or "") for p in _LIMIT_PATTERNS)


# ---------------------------------------------------------------- provider

class ClaudeCodeProvider(LLMProvider):
    name = "claude_code"

    def __init__(self, runner: Any = None, timeout_seconds: float | None = None, popen: Any = None):
        self._runner = runner or subprocess.run
        self._popen = popen or subprocess.Popen
        cfg = (load_yaml_config("llm_routing").get("claude_code") or {})
        self.timeout = timeout_seconds or float(cfg.get("timeout_seconds", 900))

    def _system_file(self, request: LLMRequest, wd: Path) -> Path | None:
        text = "\n\n".join(t for t in (request.stable_system, request.system) if t)
        if not text:
            return None
        d = wd / "prompts"
        d.mkdir(exist_ok=True)
        p = d / f"{hashlib.sha256(text.encode('utf-8')).hexdigest()[:24]}.md"
        if not p.exists():
            p.write_text(text, encoding="utf-8")
        return p

    @staticmethod
    def _prompt(request: LLMRequest) -> str:
        if len(request.messages) == 1:
            return request.messages[0].content
        # 多轮对话（结构化任务一般只有一轮）：按顺序拼接
        return "\n\n".join(f"[{m.role}]\n{m.content}" for m in request.messages)

    def build_command(self, cli: str, *, model: str, schema: dict[str, Any] | None, system_file: Path | None,
                      effort: str | None = None) -> list[str]:
        cmd = [cli, "-p", "--output-format", "stream-json", "--verbose", "--model", model,
               "--tools", "", "--disallowedTools", "mcp__*", "--no-session-persistence"]
        if effort:
            # --effort low|medium|high|xhigh|max（cli-reference）；clean_env 已删掉优先级更高的 CLAUDE_CODE_EFFORT_LEVEL
            cmd += ["--effort", effort]
        if schema is not None:
            cmd += ["--json-schema", json.dumps(schema, ensure_ascii=False, separators=(",", ":"))]
        if system_file is not None:
            cmd += ["--append-system-prompt-file", str(system_file)]
        return cmd

    def run_raw(self, request: LLMRequest, schema: dict[str, Any] | None, *, model: str,
                effort: str | None = None) -> dict[str, Any]:
        """执行一次 CLI，返回解析后的结果 JSON（未校验 structured_output）。"""
        cli = find_cli()
        wd = workdir()
        cmd = self.build_command(cli, model=model, schema=schema, system_file=self._system_file(request, wd),
                                 effort=effort)
        try:
            proc = self._runner(cmd, input=self._prompt(request).encode("utf-8"), capture_output=True,
                                cwd=str(wd), env=clean_env(), timeout=self.timeout)
        except subprocess.TimeoutExpired as e:
            raise LLMError(f"Claude Code 调用超时（{self.timeout:.0f} 秒）") from e
        except OSError as e:
            raise LLMNotConfigured(f"无法启动 Claude Code CLI（{cli}）：{e}") from e
        stdout = (proc.stdout or b"").decode("utf-8", "replace").strip()
        stderr = (proc.stderr or b"").decode("utf-8", "replace").strip()
        data = parse_stream(stdout)
        if not isinstance(data, dict):
            text = stdout or stderr
            if looks_rate_limited(text):
                raw, dt = parse_reset(text)
                raise LLMRateLimited(f"Claude 订阅额度用尽或被限流：{text[:300]}", raw, dt)
            raise LLMError(f"Claude Code 返回无法解析（退出码 {proc.returncode}）：{text[:500]}")
        self._raise_for_result(data, proc.returncode)
        return data

    @staticmethod
    def _raise_for_result(data: dict[str, Any], returncode: int | None) -> None:
        """result 事件是错误时按类型抛出：未登录 → LLMNotConfigured；限流 → LLMRateLimited；其他 → LLMError。"""
        if data.get("is_error") or returncode != 0:
            text = str(data.get("result") or "") + " " + " ".join(map(str, data.get("errors") or []))
            api_error = str(data.get("api_error") or "")
            if api_error in ("no_credential", "authentication_failed", "oauth_org_not_allowed"):
                raise LLMNotConfigured(f"Claude Code 未登录订阅账号（{api_error}）：{text.strip()[:300]}")
            if (data.get("api_error_status") == 429 or api_error in ("rate_limit", "usage_limit")
                    or looks_rate_limited(text)):
                raw, dt = parse_reset(text)
                raise LLMRateLimited(f"Claude 订阅额度用尽或被限流：{text.strip()[:300]}", raw, dt)
            low = text.lower()
            if "not logged in" in low or "/login" in low or data.get("api_error_status") == 401:
                raise LLMNotConfigured(f"Claude Code 未登录订阅账号：{text.strip()[:300]}")
            raise LLMError(f"Claude Code 调用失败（{data.get('subtype')}，退出码 {returncode}）：{text.strip()[:500]}")

    @staticmethod
    def _usage(data: dict[str, Any]) -> LLMUsage:
        u = data.get("usage") or {}
        return LLMUsage(
            input_tokens=int(u.get("input_tokens") or 0),
            output_tokens=int(u.get("output_tokens") or 0),
            cache_read_input_tokens=int(u.get("cache_read_input_tokens") or 0),
            cache_creation_input_tokens=int(u.get("cache_creation_input_tokens") or 0),
        )

    @staticmethod
    def _answered_model(data: dict[str, Any], requested: str) -> str:
        mu = data.get("modelUsage") or data.get("model_usage") or {}
        if isinstance(mu, dict) and mu:
            # 取输出 tokens 最多的模型（CLI 可能用小模型做辅助调用）
            def out(v: Any) -> int:
                return int((v or {}).get("outputTokens") or (v or {}).get("output_tokens") or 0)
            return max(mu.items(), key=lambda kv: out(kv[1]))[0]
        return requested

    def complete_json(self, request: LLMRequest, schema: dict[str, Any], *, model: str, effort: str | None,
                      max_tokens: int) -> LLMJsonResult:
        last_error: Exception | None = None
        total = LLMUsage()
        cost = 0.0
        rate_limit: dict[str, Any] | None = None
        for _ in range(_PARSE_ATTEMPTS):
            data = self.run_raw(request, schema, model=model, effort=effort)
            u = self._usage(data)
            total = LLMUsage(total.input_tokens + u.input_tokens, total.output_tokens + u.output_tokens,
                             total.cache_read_input_tokens + u.cache_read_input_tokens,
                             total.cache_creation_input_tokens + u.cache_creation_input_tokens)
            cost += float(data.get("total_cost_usd") or 0)
            rate_limit = data.get("_rate_limit") or rate_limit
            out = data.get("structured_output")
            if out is None and isinstance(data.get("result"), str):
                try:
                    out = json.loads(data["result"])
                except json.JSONDecodeError:
                    out = None
            if not isinstance(out, dict):
                last_error = LLMParseError("结果中没有 structured_output")
                continue
            try:
                jsonschema.validate(out, schema)
            except jsonschema.ValidationError as e:
                last_error = e
                continue
            return LLMJsonResult(data=out, model=self._answered_model(data, model), usage=total,
                                 cost_usd=cost, session_id=data.get("session_id"), rate_limit=rate_limit)
        err = LLMParseError(f"结构化输出校验失败（重试 {_PARSE_ATTEMPTS} 次）：{last_error}")
        err.usage = total  # type: ignore[attr-defined]
        err.cost_usd = cost  # type: ignore[attr-defined]
        raise err

    def stream_chat(self, request: LLMRequest, *, model: str, effort: str | None, max_tokens: int,
                    control: ChatControl | None = None) -> Iterator[str | ChatDone]:
        """流式聊天：--include-partial-messages 后 stream_event 里的 text_delta 逐段输出（2026-12-04 实测）。
        多轮历史由调用方拼进 prompt（本地库是唯一来源），所以仍用 --no-session-persistence、不用 --resume。"""
        cli = find_cli()
        wd = workdir()
        cmd = self.build_command(cli, model=model, schema=None, system_file=self._system_file(request, wd),
                                 effort=effort)
        cmd.append("--include-partial-messages")
        try:
            # stderr 并入 stdout，避免两个管道互相堵塞；非 JSON 行收集起来作为错误信息
            proc = self._popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                               cwd=str(wd), env=clean_env())
        except OSError as e:
            raise LLMNotConfigured(f"无法启动 Claude Code CLI（{cli}）：{e}") from e

        def kill() -> None:
            # Windows 上 claude.exe 可能有子进程占着输出管道，只结束父进程时读取要等很久才返回：结束整棵进程树
            pid = getattr(proc, "pid", None)
            if os.name == "nt" and isinstance(pid, int):
                try:
                    subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=10)
                except (OSError, subprocess.SubprocessError):
                    pass
            try:
                proc.kill()
            except OSError:
                pass

        timed_out = threading.Event()

        def on_timeout() -> None:
            timed_out.set()
            kill()

        timer = threading.Timer(self.timeout, on_timeout)
        timer.daemon = True
        timer.start()
        if control is not None:
            control.attach(kill)
        result: dict[str, Any] | None = None
        rate_limit: dict[str, Any] | None = None
        other: list[str] = []
        try:
            proc.stdin.write(self._prompt(request).encode("utf-8"))
            proc.stdin.close()
            for raw in proc.stdout:
                line = raw.decode("utf-8", "replace").strip()
                try:
                    ev = json.loads(line) if line.startswith("{") else None
                except json.JSONDecodeError:
                    ev = None
                if not isinstance(ev, dict):
                    if line:
                        other.append(line)
                    continue
                t = ev.get("type")
                if t == "stream_event":
                    e = ev.get("event") or {}
                    d = e.get("delta") or {}
                    if e.get("type") == "content_block_delta" and d.get("type") == "text_delta" and d.get("text"):
                        yield d["text"]
                elif t == "result":
                    result = ev
                elif t == "rate_limit_event" and isinstance(ev.get("rate_limit_info"), dict):
                    rate_limit = ev["rate_limit_info"]
            returncode = proc.wait()
        except (OSError, ValueError):
            # 停止生成时管道被关闭
            returncode = None
        finally:
            timer.cancel()
            if proc.poll() is None:
                kill()
        if control is not None and control.cancelled:
            yield ChatDone(model=model, usage=self._usage(result or {}), stopped=True, rate_limit=rate_limit)
            return
        if result is None:
            text = "\n".join(other)
            if looks_rate_limited(text):
                raw_t, dt = parse_reset(text)
                raise LLMRateLimited(f"Claude 订阅额度用尽或被限流：{text[:300]}", raw_t, dt)
            if timed_out.is_set():
                raise LLMError(f"Claude Code 调用超时（{self.timeout:.0f} 秒）")
            raise LLMError(f"Claude Code 返回无法解析（退出码 {returncode}）：{text[:500]}")
        self._raise_for_result(result, returncode)
        yield ChatDone(model=self._answered_model(result, model), usage=self._usage(result),
                       cost_usd=result.get("total_cost_usd"), session_id=result.get("session_id"),
                       rate_limit=rate_limit)

    def auth_status(self) -> dict[str, Any]:
        """claude auth status：返回 JSON（loggedIn、authMethod 等）。"""
        cli = find_cli()
        proc = self._runner([cli, "auth", "status"], capture_output=True, cwd=str(workdir()), env=clean_env(),
                            timeout=60)
        try:
            return json.loads((proc.stdout or b"").decode("utf-8", "replace"))
        except json.JSONDecodeError:
            return {"loggedIn": False, "raw": (proc.stdout or b"").decode("utf-8", "replace")[:300]}

    def start_login(self) -> dict[str, Any]:
        """在新的控制台窗口运行 claude auth login --claudeai（订阅账号登录）。
        登录在浏览器里由用户本人完成，本 App 不接触密码或令牌；窗口里如需粘贴授权码也由用户操作。"""
        cli = find_cli()
        if sys.platform == "darwin":
            # Mac：在“终端”App 里打开一个窗口运行官方登录命令（用户在那里和浏览器中完成登录）
            cmd = f"{shlex.quote(cli)} auth login --claudeai"
            quoted = cmd.replace("\\", "\\\\").replace('"', '\\"')   # AppleScript 字符串转义
            script = f'tell application "Terminal" to do script "{quoted}"'
            proc = subprocess.Popen(["osascript", "-e", script, "-e", 'tell application "Terminal" to activate'],
                                    cwd=str(workdir()), env=clean_env())
            return {"started": True, "pid": proc.pid, "cli": cli}
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        proc = subprocess.Popen([cli, "auth", "login", "--claudeai"], cwd=str(workdir()), env=clean_env(),
                                creationflags=flags)
        return {"started": True, "pid": proc.pid, "cli": cli}


def require_subscription(status: dict[str, Any]) -> None:
    """批处理前检查：必须已登录且走订阅（authMethod = claude.ai），否则不调用，避免改走 API 计费。"""
    if not status.get("loggedIn"):
        raise LLMNotConfigured("Claude Code 还没有登录订阅账号：在页面右上角用量圆环的面板里点“登录 Claude”，"
                               "或在终端运行 claude auth login --claudeai")
    method = status.get("authMethod")
    if method != "claude.ai":
        raise LLMNotConfigured(f"Claude Code 当前登录方式是 {method}，不是 Claude 订阅（claude.ai）；"
                               "为避免按 API 计费，已停止。请改用订阅账号登录")

