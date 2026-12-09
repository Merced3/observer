"""Hacker News Algolia Search API adapter for Ask HN, Show HN, and hiring/demand threads."""

from __future__ import annotations

import json
import urllib.parse
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from observer.adapters.base import AdapterError, SourceConfig
from observer.adapters.http import HttpFetcher, default_http_fetch, parse_optional_datetime
from observer.models import Observation, ensure_utc
from observer.text import clean_html_text, parse_location

HN_ALGOLIA_SEARCH_URL = "https://hn.algolia.com/api/v1/search_by_date"


class HackerNewsAdapter:
    """Neutral adapter for Hacker News via the public Algolia Search API.

    Optional settings:
        - `tags`: Algolia tag filter (default `"ask_hn"`, e.g. `"show_hn"`, `"job"`, `"story"`).
        - `query`: optional search query string.
        - `limit`: hitsPerPage 1..100 (default 30).
        - `feed_url`: optional full URL override.
        - `source_type`: neutral observation source_type (default `"community_post"`).
        - `default_location`: dict with optional `raw`, `city`, `state`, `country`, `work_mode`.
        - `timeout_s`: HTTP timeout in seconds (default 15.0).
    """

    adapter_type = "hackernews"
    default_source_type = "community_post"

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self._fetcher: HttpFetcher = fetcher or default_http_fetch

    def build_url(self, source: SourceConfig) -> str:
        override = source.settings.get("feed_url")
        if isinstance(override, str) and override.strip():
            return override.strip()
        tags = str(source.settings.get("tags", "ask_hn")).strip() or "ask_hn"
        limit = max(1, min(100, int(source.settings.get("limit", 30))))
        params: dict[str, str] = {
            "tags": tags,
            "hitsPerPage": str(limit),
        }
        query = str(source.settings.get("query", "")).strip()
        if query:
            params["query"] = query
        return f"{HN_ALGOLIA_SEARCH_URL}?{urllib.parse.urlencode(params)}"

    def fetch(
        self,
        source: SourceConfig,
        *,
        now: datetime | None = None,
    ) -> Sequence[Observation]:
        observed_at = ensure_utc(now) if now is not None else datetime.now(UTC)
        url = self.build_url(source)
        timeout_s = float(source.settings.get("timeout_s", 15.0))
        source_type = str(
            source.settings.get("source_type", self.default_source_type)
        ).strip() or self.default_source_type
        default_loc = source.settings.get("default_location")
        default_loc_dict = default_loc if isinstance(default_loc, dict) else None

        raw_bytes = self._fetcher(url, timeout_s)
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AdapterError(f"Invalid JSON from {url}: {exc}") from exc

        hits = payload.get("hits") if isinstance(payload, dict) else None
        if not isinstance(hits, list):
            raise AdapterError(f"Expected 'hits' list in response from {url}")

        observations: list[Observation] = []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            obj_id = hit.get("objectID")
            external_id = str(obj_id).strip() if obj_id is not None else None
            title = str(hit.get("title") or hit.get("story_title") or "").strip() or None
            hn_url = f"https://news.ycombinator.com/item?id={external_id}" if external_id else None
            canonical_url = str(hit.get("url") or "").strip() or hn_url
            published_at = parse_optional_datetime(
                hit.get("created_at") or hit.get("created_at_i")
            )
            summary = clean_html_text(hit.get("story_text") or hit.get("comment_text"))
            if summary is None and canonical_url and hn_url and canonical_url != hn_url:
                summary = canonical_url

            location = parse_location(None, default=default_loc_dict)
            raw_content = json.dumps(hit, sort_keys=True, ensure_ascii=False)
            provenance: dict[str, Any] = {
                "adapter": self.adapter_type,
                "feed_url": url,
                "fetched_at": observed_at.isoformat(),
            }
            if hn_url:
                provenance["hn_url"] = hn_url
            if hit.get("author"):
                provenance["author"] = hit["author"]
            if hit.get("points") is not None:
                provenance["points"] = hit["points"]
            if hit.get("num_comments") is not None:
                provenance["num_comments"] = hit["num_comments"]

            observations.append(
                Observation.create(
                    source_type=source_type,
                    source_id=source.source_id,
                    external_id=external_id,
                    canonical_url=canonical_url,
                    observed_at=observed_at,
                    published_at=published_at,
                    title=title,
                    summary=summary,
                    location=location,
                    raw_content=raw_content,
                    provenance=provenance,
                )
            )
        return observations
