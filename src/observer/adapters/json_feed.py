"""JSON Feed 1.0/1.1 and generic structured JSON list adapter."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from observer.adapters.base import AdapterError, SourceConfig
from observer.adapters.http import HttpFetcher, default_http_fetch, parse_optional_datetime
from observer.models import Observation, ensure_utc
from observer.text import clean_html_text, parse_location


def _get_nested(obj: Any, dotted_path: str | None) -> Any:
    if not dotted_path:
        return None
    cur = obj
    for part in dotted_path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


class JsonFeedAdapter:
    """Neutral adapter for JSON Feed 1.0/1.1 and configurable JSON list APIs.

    Required settings:
        - `feed_url`: HTTP(S) URL returning JSON.
    Optional settings:
        - `items_path`: dotted path to the list of items (default `"items"`, or root list).
        - `id_field`: field name for external_id (default `"id"`).
        - `title_field`: field name for title (default `"title"`).
        - `url_field`: field name for canonical_url (default `"url"`).
        - `summary_field`: field name for summary/description (default checks
          `content_text`, `content_html`, `summary`, `description`).
        - `location_field`: optional dotted field name for location string (default `"location"`).
        - `published_field`: field name for timestamp (default checks `date_published`,
          `published_at`, `created_at`).
        - `source_type`: neutral observation source_type (default `"feed"`).
        - `default_location`: dict with optional `raw`, `city`, `state`, `country`, `work_mode`.
        - `max_items`: optional cap on items returned per poll.
        - `timeout_s`: HTTP timeout in seconds (default 15.0).
    """

    adapter_type = "json_feed"
    default_source_type = "feed"

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self._fetcher: HttpFetcher = fetcher or default_http_fetch

    def build_url(self, source: SourceConfig) -> str:
        feed_url = str(source.settings.get("feed_url", "")).strip()
        if not feed_url:
            raise AdapterError(
                f"source {source.source_id!r} missing required setting 'feed_url'"
            )
        return feed_url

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
        max_items_raw = source.settings.get("max_items")
        max_items = int(max_items_raw) if max_items_raw is not None else None

        raw_bytes = self._fetcher(url, timeout_s)
        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise AdapterError(f"Invalid JSON from {url}: {exc}") from exc

        items_path = source.settings.get("items_path", "items")
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict) and isinstance(items_path, str):
            items = _get_nested(payload, items_path)
        else:
            items = None

        if not isinstance(items, list):
            raise AdapterError(
                f"Expected list at {items_path!r} in JSON response from {url}"
            )

        if max_items is not None and max_items > 0:
            items = items[:max_items]

        id_field = str(source.settings.get("id_field", "id"))
        title_field = str(source.settings.get("title_field", "title"))
        url_field = str(source.settings.get("url_field", "url"))
        summary_field = source.settings.get("summary_field")
        location_field = str(source.settings.get("location_field", "location"))
        published_field = source.settings.get("published_field")

        observations: list[Observation] = []
        for item in items:
            if not isinstance(item, dict):
                continue

            ext_val = _get_nested(item, id_field)
            external_id = str(ext_val).strip() if ext_val is not None else None
            title_val = _get_nested(item, title_field)
            title = str(title_val).strip() if title_val is not None else None
            url_val = _get_nested(item, url_field) or item.get("external_url")
            canonical_url = str(url_val).strip() if url_val is not None else None

            if isinstance(published_field, str) and published_field:
                pub_val = _get_nested(item, published_field)
            else:
                pub_val = (
                    item.get("date_published")
                    or item.get("published_at")
                    or item.get("created_at")
                    or item.get("date_modified")
                )
            published_at = parse_optional_datetime(pub_val)

            if isinstance(summary_field, str) and summary_field:
                raw_summary = _get_nested(item, summary_field)
            else:
                raw_summary = (
                    item.get("content_text")
                    or item.get("content_html")
                    or item.get("summary")
                    or item.get("description")
                )
            summary = clean_html_text(str(raw_summary)) if raw_summary is not None else None

            loc_val = _get_nested(item, location_field)
            if isinstance(loc_val, dict):
                raw_loc = str(loc_val.get("name") or loc_val.get("raw") or "").strip() or None
            elif isinstance(loc_val, str):
                raw_loc = loc_val
            else:
                raw_loc = None
            location = parse_location(raw_loc, default=default_loc_dict)

            raw_content = json.dumps(item, sort_keys=True, ensure_ascii=False)
            provenance: dict[str, Any] = {
                "adapter": self.adapter_type,
                "feed_url": url,
                "fetched_at": observed_at.isoformat(),
            }
            if isinstance(item.get("tags"), list) and item["tags"]:
                provenance["tags"] = item["tags"]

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
