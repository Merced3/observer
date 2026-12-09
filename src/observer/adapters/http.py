"""Shared polite HTTP fetching and timestamp parsing helpers for adapters."""

from __future__ import annotations

import email.utils
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from observer.adapters.base import AdapterError, TransientAdapterError
from observer.models import ensure_utc

HttpFetcher = Callable[[str, float], bytes]

DEFAULT_USER_AGENT = "observer/0.1 (+https://github.com/Merced3/observer)"
_TRANSIENT_HTTP_CODES = {408, 425, 429, 500, 502, 503, 504}


DEFAULT_ACCEPT = (
    "application/json, application/rss+xml, application/atom+xml, "
    "application/xml, text/xml;q=0.9, */*;q=0.8"
)


def default_http_fetch(
    url: str,
    timeout_s: float = 15.0,
    *,
    accept: str = DEFAULT_ACCEPT,
) -> bytes:
    """Fetch raw bytes over HTTP(S) using stdlib urllib with polite headers."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": accept,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return bytes(resp.read())
    except urllib.error.HTTPError as exc:
        if exc.code in _TRANSIENT_HTTP_CODES:
            raise TransientAdapterError(f"HTTP {exc.code} fetching {url}") from exc
        raise AdapterError(f"HTTP {exc.code} fetching {url}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise TransientAdapterError(f"Network error fetching {url}: {exc}") from exc


def parse_optional_datetime(value: Any) -> datetime | None:
    """Parse ISO-8601, RFC-2822 (RSS), or Unix epoch timestamps into UTC datetime."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC)
        except (OSError, OverflowError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(iso_candidate)
    except ValueError:
        try:
            dt = email.utils.parsedate_to_datetime(raw)
        except (TypeError, ValueError):
            return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return ensure_utc(dt)
