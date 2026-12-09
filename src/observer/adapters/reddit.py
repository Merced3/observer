"""Public Reddit JSON adapter for local, niche, and small-business communities."""

from __future__ import annotations

import json
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from observer.adapters.base import AdapterError, SourceConfig
from observer.adapters.http import HttpFetcher, default_http_fetch, parse_optional_datetime
from observer.models import Observation, ensure_utc
from observer.text import clean_html_text, parse_location

REDDIT_SUBREDDIT_URL_TEMPLATE = (
    "https://www.reddit.com/r/{subreddit}/{sort}.json?limit={limit}&raw_json=1"
)


class RedditAdapter:
    """Neutral adapter for public subreddit JSON listings.

    Required settings:
        - `subreddit` (e.g. `"sanantonio"`, `"smallbusiness"`) OR `feed_url` override.
    Optional settings:
        - `sort`: `"new"` (default), `"hot"`, `"rising"`, `"top"`.
        - `limit`: integer 1..100 (default 25).
        - `source_type`: neutral observation source_type (default `"community_post"`).
        - `default_location`: dict with optional `raw`, `city`, `state`, `country`, `work_mode`.
        - `timeout_s`: HTTP timeout in seconds (default 15.0).
    """

    adapter_type = "reddit"
    default_source_type = "community_post"

    def __init__(self, fetcher: HttpFetcher | None = None) -> None:
        self._fetcher: HttpFetcher = fetcher or default_http_fetch

    def build_url(self, source: SourceConfig) -> str:
        override = source.settings.get("feed_url")
        if isinstance(override, str) and override.strip():
            return override.strip()
        subreddit = str(source.settings.get("subreddit", "")).strip().lstrip("r/")
        if not subreddit:
            raise AdapterError(
                f"source {source.source_id!r} missing required setting 'subreddit'"
            )
        sort = str(source.settings.get("sort", "new")).strip() or "new"
        limit = max(1, min(100, int(source.settings.get("limit", 25))))
        return REDDIT_SUBREDDIT_URL_TEMPLATE.format(
            subreddit=subreddit,
            sort=sort,
            limit=limit,
        )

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

        data = payload.get("data") if isinstance(payload, dict) else None
        children = data.get("children") if isinstance(data, dict) else None
        if not isinstance(children, list):
            raise AdapterError(f"Expected 'data.children' list in response from {url}")

        observations: list[Observation] = []
        for child in children:
            if not isinstance(child, dict):
                continue
            post = child.get("data")
            if not isinstance(post, dict):
                continue

            ext_id = post.get("name") or post.get("id")
            external_id = str(ext_id).strip() if ext_id is not None else None
            title = str(post.get("title") or "").strip() or None
            permalink = str(post.get("permalink") or "").strip()
            canonical_url = (
                f"https://www.reddit.com{permalink}"
                if permalink.startswith("/")
                else (str(post.get("url") or "").strip() or None)
            )
            published_at = parse_optional_datetime(post.get("created_utc"))

            selftext = clean_html_text(post.get("selftext") or post.get("selftext_html"))
            flair = str(post.get("link_flair_text") or "").strip() or None
            external_url = str(post.get("url") or "").strip() or None
            if selftext:
                summary = selftext
            elif external_url and external_url != canonical_url:
                summary = f"[{flair}] {external_url}" if flair else external_url
            else:
                summary = flair

            location = parse_location(None, default=default_loc_dict)
            raw_content = json.dumps(post, sort_keys=True, ensure_ascii=False)
            provenance: dict[str, Any] = {
                "adapter": self.adapter_type,
                "feed_url": url,
                "subreddit": post.get("subreddit") or source.settings.get("subreddit"),
                "fetched_at": observed_at.isoformat(),
            }
            if post.get("author"):
                provenance["author"] = post["author"]
            if flair:
                provenance["flair"] = flair
            if post.get("score") is not None:
                provenance["score"] = post["score"]
            if post.get("num_comments") is not None:
                provenance["num_comments"] = post["num_comments"]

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
