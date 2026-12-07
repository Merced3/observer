"""Greenhouse public job-board adapter for direct company career pages."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any

from observer.adapters.base import AdapterError, SourceConfig, TransientAdapterError
from observer.models import Observation, ensure_utc

HttpFetcher = Callable[[str, float], bytes]

DEFAULT_USER_AGENT = "observer/0.1 (+https://github.com/Merced3/observer)"
GREENHOUSE_BOARD_URL_TEMPLATE = (
    "https://boards-api.greenhouse.io/v1/boards/{board_token}/jobs?content=true"
)
_TRANSIENT_HTTP_CODES = {408, 425, 429, 500, 502, 503, 504}


def default_http_fetch(url: str, timeout_s: float = 15.0) -> bytes:
    """Fetch raw bytes over HTTP(S) using stdlib urllib with polite headers."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept": "application/json",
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


def _parse_optional_iso(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return ensure_utc(dt)


class GreenhouseCareerAdapter:
    """Adapter for public Greenhouse career-page JSON boards.

    Expects `source.settings["board_token"]` (e.g. `"stripe"`, `"anthropic"`),
    with optional `timeout_s` (default 15.0) and `board_url` override.
    """

    adapter_type = "greenhouse"
    source_type = "career_page"

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self._fetcher: HttpFetcher = fetcher or default_http_fetch

    def build_url(self, source: SourceConfig) -> str:
        override = source.settings.get("board_url")
        if isinstance(override, str) and override.strip():
            return override.strip()
        board_token = str(source.settings.get("board_token", "")).strip()
        if not board_token:
            raise AdapterError(
                f"source {source.source_id!r} missing required setting 'board_token'"
            )
        return GREENHOUSE_BOARD_URL_TEMPLATE.format(board_token=board_token)

    def fetch(
        self,
        source: SourceConfig,
        *,
        now: datetime | None = None,
    ) -> Sequence[Observation]:
        observed_at = ensure_utc(now) if now is not None else datetime.now(UTC)
        url = self.build_url(source)
        timeout_s = float(source.settings.get("timeout_s", 15.0))
        board_token = str(source.settings.get("board_token", "")).strip()

        raw_bytes = self._fetcher(url, timeout_s)
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AdapterError(f"Invalid JSON from {url}: {exc}") from exc

        jobs = payload.get("jobs") if isinstance(payload, dict) else None
        if not isinstance(jobs, list):
            raise AdapterError(f"Expected 'jobs' list in response from {url}")

        observations: list[Observation] = []
        for item in jobs:
            if not isinstance(item, dict):
                continue
            ext_id = item.get("id")
            external_id = str(ext_id).strip() if ext_id is not None else None
            title = item.get("title")
            canonical_url = item.get("absolute_url")
            published_at = _parse_optional_iso(
                item.get("first_published") or item.get("updated_at")
            )
            raw_content = json.dumps(item, sort_keys=True, ensure_ascii=False)
            provenance: dict[str, Any] = {
                "adapter": self.adapter_type,
                "board_url": url,
                "fetched_at": observed_at.isoformat(),
            }
            if board_token:
                provenance["board_token"] = board_token

            observations.append(
                Observation.create(
                    source_type=self.source_type,
                    source_id=source.source_id,
                    external_id=external_id,
                    canonical_url=str(canonical_url) if canonical_url else None,
                    observed_at=observed_at,
                    published_at=published_at,
                    title=str(title) if title else None,
                    raw_content=raw_content,
                    provenance=provenance,
                )
            )
        return observations
