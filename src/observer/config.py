"""Environment-driven, VPS-portable configuration for Observer."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Populate unset environment variables from a local `.env` file if present."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _parse_bool(value: str, *, default: bool) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


@dataclass(frozen=True, slots=True)
class ObserverConfig:
    """Runtime configuration loaded from environment variables."""

    data_dir: Path
    db_path: Path
    sources_config_path: Path = Path("sources.json")
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8765
    default_poll_interval_s: float = 900.0
    max_retries: int = 2
    retry_backoff_s: float = 0.5
    run_immediately: bool = True
    node_id: str = ""
    harness_database_url: str | None = None
    harness_lock_lease_seconds: float = 30.0

    def __post_init__(self) -> None:
        if self.api_port < 0 or self.api_port > 65535:
            raise ValueError("OBSERVER_API_PORT must be between 0 and 65535")
        if self.default_poll_interval_s <= 0:
            raise ValueError("OBSERVER_DEFAULT_POLL_INTERVAL_S must be positive")
        if self.max_retries < 0:
            raise ValueError("OBSERVER_MAX_RETRIES must be >= 0")
        if self.retry_backoff_s < 0:
            raise ValueError("OBSERVER_RETRY_BACKOFF_S must be >= 0")
        if self.harness_lock_lease_seconds <= 0:
            raise ValueError("HARNESS_LOCK_LEASE_SECONDS must be positive")

    @classmethod
    def from_env(
        cls,
        env: Mapping[str, str] | None = None,
        *,
        env_file: str | Path | None = None,
    ) -> ObserverConfig:
        """Load configuration from `env` (defaults to `os.environ`).

        If `env` is None and `env_file` is provided, unset variables are loaded
        from `env_file` first without overriding existing process environment
        variables.
        """
        if env is None and env_file is not None:
            _load_dotenv(Path(env_file))
        source = os.environ if env is None else env
        data_dir = Path(source.get("OBSERVER_DATA_DIR", "data"))
        raw_db_path = source.get("OBSERVER_DB_PATH")
        db_path = Path(raw_db_path) if raw_db_path else data_dir / "observer.db"
        sources_config_path = Path(source.get("OBSERVER_SOURCES_CONFIG", "sources.json"))
        log_level = source.get("OBSERVER_LOG_LEVEL", "INFO").upper()
        api_host = source.get("OBSERVER_API_HOST", "127.0.0.1")
        api_port = int(source.get("OBSERVER_API_PORT", "8765"))
        default_poll_interval_s = float(
            source.get("OBSERVER_DEFAULT_POLL_INTERVAL_S", "900")
        )
        max_retries = int(source.get("OBSERVER_MAX_RETRIES", "2"))
        retry_backoff_s = float(source.get("OBSERVER_RETRY_BACKOFF_S", "0.5"))
        run_immediately = _parse_bool(
            source.get("OBSERVER_RUN_IMMEDIATELY", "true"),
            default=True,
        )
        node_id = source.get("OBSERVER_NODE_ID", "").strip()
        harness_database_url = source.get("HARNESS_DATABASE_URL") or None
        harness_lock_lease_seconds = float(
            source.get("HARNESS_LOCK_LEASE_SECONDS", "30")
        )
        return cls(
            data_dir=data_dir,
            db_path=db_path,
            sources_config_path=sources_config_path,
            log_level=log_level,
            api_host=api_host,
            api_port=api_port,
            default_poll_interval_s=default_poll_interval_s,
            max_retries=max_retries,
            retry_backoff_s=retry_backoff_s,
            run_immediately=run_immediately,
            node_id=node_id,
            harness_database_url=harness_database_url,
            harness_lock_lease_seconds=harness_lock_lease_seconds,
        )
