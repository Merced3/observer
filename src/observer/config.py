"""Environment-driven, VPS-portable configuration for Observer."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True, slots=True)
class ObserverConfig:
    """Runtime configuration loaded from environment variables."""

    data_dir: Path
    db_path: Path
    sources_config_path: Path = Path("sources.json")
    log_level: str = "INFO"
    api_host: str = "127.0.0.1"
    api_port: int = 8765

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> ObserverConfig:
        """Load configuration from `env` (defaults to `os.environ`)."""
        source = os.environ if env is None else env
        data_dir = Path(source.get("OBSERVER_DATA_DIR", "data"))
        raw_db_path = source.get("OBSERVER_DB_PATH")
        db_path = Path(raw_db_path) if raw_db_path else data_dir / "observer.db"
        sources_config_path = Path(source.get("OBSERVER_SOURCES_CONFIG", "sources.json"))
        log_level = source.get("OBSERVER_LOG_LEVEL", "INFO").upper()
        api_host = source.get("OBSERVER_API_HOST", "127.0.0.1")
        api_port = int(source.get("OBSERVER_API_PORT", "8765"))
        return cls(
            data_dir=data_dir,
            db_path=db_path,
            sources_config_path=sources_config_path,
            log_level=log_level,
            api_host=api_host,
            api_port=api_port,
        )
