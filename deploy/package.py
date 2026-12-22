"""Bundle Linux runtime files and the full production UI. No database or credentials."""
import io
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.make_release import scan


def build() -> Path:
    names = subprocess.check_output(
        ["git", "ls-files", "-z", "backend/app", "backend/alembic", "backend/alembic.ini",
         "backend/requirements.txt", "config", "deploy/firmscope.service", "deploy/firmscope-data.service", "deploy/install.sh",
         "deploy/README.md"], cwd=ROOT).decode().split("\0")
    files = {name: ROOT / name for name in names if name}
    dist = ROOT / "frontend/dist"
    files.update({p.relative_to(ROOT).as_posix(): p for p in dist.rglob("*") if p.is_file()})
    for required in ("frontend/dist/index.html", "backend/app/cloud_check.py", "deploy/install.sh",
                     "deploy/firmscope.service", "deploy/firmscope-data.service", "deploy/README.md"):
        if required not in files:
            sys.exit(f"Missing {required}. Build the full UI and use a complete Git checkout.")
    errors = scan(files)
    if errors:
        sys.exit("\n".join(errors))
    out = ROOT / "release/FirmScope-linux.tar.gz"
    out.parent.mkdir(exist_ok=True)
    with tarfile.open(out, "w:gz") as archive:
        for name, path in sorted(files.items()):
            if path.is_symlink() or not path.is_file():
                sys.exit(f"Unexpected file type: {name}")
            data = path.read_bytes()
            if name.endswith((".sh", ".service")):
                data = data.replace(b"\r\n", b"\n")
            info = tarfile.TarInfo("FirmScope/" + name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith(".sh") else 0o644
            archive.addfile(info, io.BytesIO(data))
    return out


if __name__ == "__main__":
    print(build())
