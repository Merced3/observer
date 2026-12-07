"""Pluggable source adapters for Observer."""

from observer.adapters.base import (
    AdapterError,
    SourceAdapter,
    SourceConfig,
    SourceRegistry,
    TransientAdapterError,
    load_sources_config,
)
from observer.adapters.greenhouse import (
    GreenhouseCareerAdapter,
    HttpFetcher,
    default_http_fetch,
)


def build_default_registry(*, fetcher: HttpFetcher | None = None) -> SourceRegistry:
    """Create a SourceRegistry populated with built-in adapters."""
    registry = SourceRegistry()
    registry.register(GreenhouseCareerAdapter(fetcher=fetcher))
    return registry


__all__ = [
    "AdapterError",
    "GreenhouseCareerAdapter",
    "HttpFetcher",
    "SourceAdapter",
    "SourceConfig",
    "SourceRegistry",
    "TransientAdapterError",
    "build_default_registry",
    "default_http_fetch",
    "load_sources_config",
]
