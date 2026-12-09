"""Pluggable source adapters for Observer."""

from observer.adapters.base import (
    AdapterError,
    SourceAdapter,
    SourceConfig,
    SourceRegistry,
    TransientAdapterError,
    load_sources_config,
)
from observer.adapters.greenhouse import GreenhouseCareerAdapter
from observer.adapters.hackernews import HackerNewsAdapter
from observer.adapters.http import HttpFetcher, default_http_fetch
from observer.adapters.json_feed import JsonFeedAdapter
from observer.adapters.reddit import RedditAdapter
from observer.adapters.rss import RssAtomAdapter


def build_default_registry(*, fetcher: HttpFetcher | None = None) -> SourceRegistry:
    """Create a SourceRegistry populated with built-in adapters."""
    registry = SourceRegistry()
    registry.register(GreenhouseCareerAdapter(fetcher=fetcher))
    registry.register(RssAtomAdapter(fetcher=fetcher))
    registry.register(RedditAdapter(fetcher=fetcher))
    registry.register(HackerNewsAdapter(fetcher=fetcher))
    registry.register(JsonFeedAdapter(fetcher=fetcher))
    return registry


__all__ = [
    "AdapterError",
    "GreenhouseCareerAdapter",
    "HackerNewsAdapter",
    "HttpFetcher",
    "JsonFeedAdapter",
    "RedditAdapter",
    "RssAtomAdapter",
    "SourceAdapter",
    "SourceConfig",
    "SourceRegistry",
    "TransientAdapterError",
    "build_default_registry",
    "default_http_fetch",
    "load_sources_config",
]
