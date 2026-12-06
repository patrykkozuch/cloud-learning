"""Runtime configuration, read from CLOUDLEARN_* environment variables (or a .env file)."""

from __future__ import annotations

import os
import secrets
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CLOUDLEARN_", env_file=".env", extra="ignore")

    # Where course folders live. Several roots can be given, separated by ":" or ",".
    courses_dirs: str = "courses"
    # SQLite database and other app state.
    data_dir: Path = Path(".data")
    # Lab workspaces (used by the runner).
    workspaces_dir: Path = Path(".data/workspaces")
    # Internal URL of the lab runner service.
    runner_url: str = "http://127.0.0.1:8001"
    # Shared secret between app and runner. Alternatively name a file in runner_token_file:
    # the runner then writes a random secret there on first start and the app reads it.
    runner_token: str = ""
    runner_token_file: str = ""
    # AWS emulator endpoint (Floci, Moto, LocalStack, ...). Empty disables the integration.
    cloud_endpoint: str = "http://localhost:4566"
    # IANA time zone used for streaks and "today". Falls back to $TZ, then UTC.
    timezone: str = ""
    # How often (seconds) to check course folders for changes. 0 disables hot reload.
    content_reload_interval: float = 2.0
    # Default timeout for a single lab check command (seconds).
    check_timeout: int = 180
    # Host names the web app answers to (protects the lab terminal against DNS rebinding).
    # Comma-separated; "*" allows any host. Add your LAN name/IP to use the app from another device.
    allowed_hosts: str = "localhost,127.0.0.1,app"

    @field_validator("data_dir", "workspaces_dir", mode="after")
    @classmethod
    def _absolute(cls, value: Path) -> Path:
        return value.expanduser().resolve()

    @property
    def course_roots(self) -> list[Path]:
        parts = [p for chunk in self.courses_dirs.split(",") for p in chunk.split(":")]
        return [Path(p).expanduser().resolve() for p in parts if p.strip()]

    @property
    def allowed_host_list(self) -> list[str]:
        return [h.strip() for h in self.allowed_hosts.split(",") if h.strip()] or ["*"]

    @property
    def tz(self) -> ZoneInfo:
        name = self.timezone or os.environ.get("TZ", "") or "UTC"
        try:
            return ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            return ZoneInfo("UTC")

    def resolve_runner_token(self, create: bool = False) -> str:
        """The runner secret: ``runner_token``, else the contents of ``runner_token_file``.

        With ``create`` (the runner, at start-up) a missing or empty file gets a new random secret.
        """
        if self.runner_token or not self.runner_token_file:
            return self.runner_token
        path = Path(self.runner_token_file).expanduser()
        try:
            token = path.read_text().strip()
        except FileNotFoundError:
            token = ""
        if token or not create:
            return token
        path.parent.mkdir(parents=True, exist_ok=True)
        token = secrets.token_urlsafe(32)
        partial = path.with_name(f".{path.name}.{os.getpid()}")
        with os.fdopen(os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
            file.write(token)
        partial.replace(path)  # atomic: the app never reads half a secret
        return token

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.data_dir / 'cloudlearn.db'}"


@lru_cache
def get_settings() -> Settings:
    return Settings()
