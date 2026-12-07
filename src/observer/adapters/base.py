"""Pluggable, source-neutral adapter interface and registry."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from observer.models import Observation


class AdapterError(RuntimeError):
    """Base error raised by a SourceAdapter."""


class TransientAdapterError(AdapterError):
    """Retryable error (e.g. network timeout, HTTP 429/5xx)."""


@dataclass(frozen=True, slots=True)
class SourceConfig:
    """Declarative configuration for a single external source."""

    source_id: str
    adapter: str
    poll_interval_s: float = 900.0
    enabled: bool = True
    settings: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise ValueError("source_id must be non-empty")
        if not self.adapter.strip():
            raise ValueError("adapter must be non-empty")
        if self.poll_interval_s <= 0:
            raise ValueError("poll_interval_s must be positive")

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        *,
        default_poll_interval_s: float = 900.0,
    ) -> SourceConfig:
        """Build a SourceConfig from a JSON/dict entry."""
        settings = data.get("settings")
        if settings is None:
            settings = {}
        if not isinstance(settings, dict):
            raise ValueError("settings must be a mapping")
        return cls(
            source_id=str(data["source_id"]).strip(),
            adapter=str(data["adapter"]).strip(),
            poll_interval_s=float(data.get("poll_interval_s", default_poll_interval_s)),
            enabled=bool(data.get("enabled", True)),
            settings=dict(settings),
        )


def load_sources_config(
    path: str | Path,
    *,
    default_poll_interval_s: float = 900.0,
) -> list[SourceConfig]:
    """Load a list of SourceConfig entries from a local JSON file."""
    config_path = Path(path)
    raw = json.loads(config_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        items = raw.get("sources", [])
    elif isinstance(raw, list):
        items = raw
    else:
        raise ValueError("sources config must be a JSON object with 'sources' or a JSON list")
    if not isinstance(items, list):
        raise ValueError("'sources' must be a list")
    return [
        SourceConfig.from_dict(item, default_poll_interval_s=default_poll_interval_s)
        for item in items
    ]


@runtime_checkable
class SourceAdapter(Protocol):
    """Protocol that every pluggable Observer source adapter must implement."""

    adapter_type: str

    def fetch(
        self,
        source: SourceConfig,
        *,
        now: datetime | None = None,
    ) -> Sequence[Observation]:
        """Fetch and normalize current items from `source` into Observations."""
        ...


class SourceRegistry:
    """Registry mapping adapter type names to SourceAdapter instances."""

    def __init__(self) -> None:
        self._adapters: dict[str, SourceAdapter] = {}

    def register(self, adapter: SourceAdapter) -> None:
        """Register an adapter instance under its `adapter_type`."""
        key = adapter.adapter_type.strip()
        if not key:
            raise ValueError("adapter_type must be non-empty")
        if key in self._adapters:
            raise ValueError(f"adapter {key!r} is already registered")
        self._adapters[key] = adapter

    def get(self, adapter_type: str) -> SourceAdapter:
        """Return the registered adapter for `adapter_type`."""
        key = adapter_type.strip()
        if key not in self._adapters:
            raise KeyError(f"unknown adapter {key!r}")
        return self._adapters[key]

    def resolve(self, source: SourceConfig) -> SourceAdapter:
        """Resolve the adapter for a given SourceConfig."""
        return self.get(source.adapter)

    def registered_types(self) -> tuple[str, ...]:
        """Return all registered adapter type names in sorted order."""
        return tuple(sorted(self._adapters))
