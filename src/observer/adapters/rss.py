"""RSS 2.0 and Atom 1.0 feed adapter for forums, listings, events, and contract feeds."""

from __future__ import annotations

import json
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from observer.adapters.base import AdapterError, SourceConfig
from observer.adapters.http import HttpFetcher, default_http_fetch, parse_optional_datetime
from observer.models import Observation, ensure_utc
from observer.text import clean_html_text, parse_location

_ATOM_NS = "http://www.w3.org/2005/Atom"
_CONTENT_NS = "http://purl.org/rss/1.0/modules/content/"
_DC_NS = "http://purl.org/dc/elements/1.1/"
_EV_NS = "http://purl.org/rss/1.0/modules/event/"


def _local_name(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1].lower()
    return tag.lower()


def _child_text(elem: ET.Element, *names: str) -> str | None:
    wanted = {n.lower() for n in names}
    for child in elem:
        if _local_name(child.tag) in wanted and child.text and child.text.strip():
            return child.text.strip()
    return None


def _child_text_exact(elem: ET.Element, tag: str) -> str | None:
    found = elem.find(tag)
    if found is not None and found.text and found.text.strip():
        return found.text.strip()
    return None


def _extract_atom_link(entry: ET.Element) -> str | None:
    fallback: str | None = None
    for child in entry:
        if _local_name(child.tag) != "link":
            continue
        href = (child.attrib.get("href") or "").strip()
        if not href:
            continue
        rel = (child.attrib.get("rel") or "alternate").strip().lower()
        if rel == "alternate":
            return href
        if fallback is None:
            fallback = href
    return fallback


def _extract_categories(elem: ET.Element) -> list[str]:
    cats: list[str] = []
    for child in elem:
        if _local_name(child.tag) != "category":
            continue
        val = (child.attrib.get("term") or child.attrib.get("label") or child.text or "").strip()
        if val and val not in cats:
            cats.append(val)
    return cats


class RssAtomAdapter:
    """Neutral adapter for RSS 2.0 and Atom 1.0 feeds.

    Required settings:
        - `feed_url`: HTTP(S) URL of the RSS/Atom feed.
    Optional settings:
        - `source_type`: neutral observation source_type (default `"feed"`).
        - `default_location`: dict with optional `raw`, `city`, `state`, `country`, `work_mode`.
        - `max_items`: optional cap on items returned per poll.
        - `timeout_s`: HTTP timeout in seconds (default 15.0).
    """

    adapter_type = "rss"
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
            root = ET.fromstring(raw_bytes)
        except ET.ParseError as exc:
            raise AdapterError(f"Invalid XML from {url}: {exc}") from exc

        root_name = _local_name(root.tag)
        if root_name == "feed":
            entries = [c for c in root if _local_name(c.tag) == "entry"]
            feed_title = _child_text(root, "title")
            is_atom = True
        else:
            channel = next((c for c in root if _local_name(c.tag) == "channel"), root)
            entries = [c for c in channel if _local_name(c.tag) == "item"]
            feed_title = _child_text(channel, "title")
            is_atom = False

        if max_items is not None and max_items > 0:
            entries = entries[:max_items]

        observations: list[Observation] = []
        for entry in entries:
            if is_atom:
                external_id = _child_text(entry, "id")
                title = _child_text(entry, "title")
                canonical_url = _extract_atom_link(entry)
                published_at = parse_optional_datetime(
                    _child_text(entry, "published", "updated")
                )
                raw_desc = _child_text(entry, "content") or _child_text(entry, "summary")
                author_elem = next((c for c in entry if _local_name(c.tag) == "author"), None)
                author = _child_text(author_elem, "name") if author_elem is not None else None
            else:
                external_id = _child_text(entry, "guid") or _child_text(entry, "link")
                title = _child_text(entry, "title")
                canonical_url = _child_text(entry, "link")
                published_at = parse_optional_datetime(
                    _child_text(entry, "pubdate")
                    or _child_text_exact(entry, f"{{{_DC_NS}}}date")
                    or _child_text(entry, "updated")
                )
                raw_desc = (
                    _child_text_exact(entry, f"{{{_CONTENT_NS}}}encoded")
                    or _child_text(entry, "description")
                    or _child_text(entry, "summary")
                )
                author = _child_text(entry, "author") or _child_text_exact(
                    entry, f"{{{_DC_NS}}}creator"
                )

            raw_loc = (
                _child_text(entry, "location")
                or _child_text_exact(entry, f"{{{_EV_NS}}}location")
            )
            summary = clean_html_text(raw_desc)
            location = parse_location(raw_loc, default=default_loc_dict)
            categories = _extract_categories(entry)

            item_payload: dict[str, Any] = {
                "id": external_id,
                "title": title,
                "url": canonical_url,
                "published_at": published_at.isoformat() if published_at else None,
                "summary": summary,
                "location": location.to_dict() if location else None,
                "author": author,
                "categories": categories,
            }
            raw_content = json.dumps(item_payload, sort_keys=True, ensure_ascii=False)
            provenance: dict[str, Any] = {
                "adapter": self.adapter_type,
                "feed_url": url,
                "fetched_at": observed_at.isoformat(),
            }
            if feed_title:
                provenance["feed_title"] = feed_title
            if author:
                provenance["author"] = author
            if categories:
                provenance["categories"] = categories

            observations.append(
                Observation.create(
                    source_type=source_type,
                    source_id=source.source_id,
                    external_id=external_id,
                    canonical_url=canonical_url,
                    observed_at=observed_at,
                    published_at=published_at,
                    title=clean_html_text(title) if title else None,
                    summary=summary,
                    location=location,
                    raw_content=raw_content,
                    provenance=provenance,
                )
            )
        return observations
