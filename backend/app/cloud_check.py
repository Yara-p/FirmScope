"""Fail closed before starting the private VM service. Local installs remain optional-auth."""
from pathlib import Path

from app.config import Settings, get_settings


def validate(settings: Settings) -> None:
    password = settings.firmscope_password
    if not password or len(password.get_secret_value().strip()) < 20:
        raise SystemExit("Set FIRMSCOPE_PASSWORD to a long random password in /etc/firmscope.env.")
    if "@" not in settings.sec_user_agent or "example.com" in settings.sec_user_agent.lower():
        raise SystemExit("Set SEC_USER_AGENT to your name and email in /etc/firmscope.env.")
    if (settings.data_dir != Path("/var/lib/firmscope")
            or settings.database_url != "sqlite:////var/lib/firmscope/firmscope.db"):
        raise SystemExit("Keep the database and cache on the service state volume. Check unit settings.")


if __name__ == "__main__":
    validate(get_settings())
    if not (Path(__file__).resolve().parents[2] / "frontend/dist/index.html").is_file():
        raise SystemExit("Missing frontend production build.")
