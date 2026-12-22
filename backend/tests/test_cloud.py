from pathlib import Path

import pytest
from pydantic import SecretStr

from app.cloud_check import validate
from app.config import Settings


def test_cloud_settings_require_persistent_storage_and_auth():
    settings = Settings(_env_file=None, data_dir=Path("/var/lib/firmscope"),
                        database_url="sqlite:////var/lib/firmscope/firmscope.db",
                        sec_user_agent="Test test@invalid.test", firmscope_password=None)
    with pytest.raises(SystemExit, match="FIRMSCOPE_PASSWORD"):
        validate(settings)
    settings.firmscope_password = SecretStr("short")
    with pytest.raises(SystemExit, match="FIRMSCOPE_PASSWORD"):
        validate(settings)
    settings.firmscope_password = SecretStr("test-only-long-password")
    validate(settings)
    settings.database_url = "sqlite://"
    with pytest.raises(SystemExit, match="state volume"):
        validate(settings)
