"""运行配置：密钥和路径来自 backend/.env，业务配置来自仓库根目录 /config 下的 YAML。"""

from __future__ import annotations

import copy
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    # SEC 要求每个请求带 User-Agent（姓名 + 邮箱），见 SPEC 5.2
    sec_user_agent: str = ""
    sec_max_requests_per_second: float = 10.0

    anthropic_api_key: SecretStr | None = None
    # 本机 Claude Code CLI 路径；不填则自动查找（PATH → ~/.local/bin → 桌面 App 自带的最新版本）
    claude_cli_path: str | None = None
    fmp_api_key: SecretStr | None = None
    fred_api_key: SecretStr | None = None
    alphavantage_api_key: SecretStr | None = None
    ollama_base_url: str = "http://localhost:11434"

    # 可选单用户口令：设置后所有 /api（除 /api/auth/*）都要先登录；不设置则不启用（本机开发）。
    # 通过 Tailscale Funnel 对公网开放时必须设置。
    firmscope_password: SecretStr | None = None
    # Only use behind Tailscale Serve on a loopback-only listener.
    firmscope_tailscale_login: str | None = None

    database_url: str = f"sqlite:///{(BACKEND_DIR / 'data' / 'firmscope.db').as_posix()}"
    data_dir: Path = BACKEND_DIR / "data"
    config_dir: Path = REPO_ROOT / "config"


@lru_cache
def get_settings() -> Settings:
    return Settings()


_YAML_CACHE: dict[Path, tuple[int, dict[str, Any]]] = {}


def load_yaml_config(name: str) -> dict[str, Any]:
    """读取 /config/<name>.yaml；文件缺失时直接报错，不静默使用默认值。

    阶段 8 性能：按文件修改时间缓存解析结果（改了 YAML 下次读取即生效，不用重启）；
    返回深拷贝，调用方修改返回值不会污染缓存。"""
    path = get_settings().config_dir / f"{name}.yaml"
    mtime = path.stat().st_mtime_ns
    hit = _YAML_CACHE.get(path)
    if hit is None or hit[0] != mtime:
        with path.open(encoding="utf-8") as f:
            data = yaml.safe_load(f)
        if not isinstance(data, dict):
            raise ValueError(f"{path} 顶层必须是映射")
        _YAML_CACHE[path] = hit = (mtime, data)
    return copy.deepcopy(hit[1])
