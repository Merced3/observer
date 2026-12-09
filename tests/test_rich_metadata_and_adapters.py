"""Offline tests for rich neutral metadata (location & summary) and broader source adapters."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from observer.adapters import (
    GreenhouseCareerAdapter,
    HackerNewsAdapter,
    JsonFeedAdapter,
    RedditAdapter,
    RssAtomAdapter,
    SourceConfig,
    build_default_registry,
)
from observer.api import create_app
from observer.models import Location, Observation
from observer.store import ObservationStore
from observer.text import clean_html_text, parse_location

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_clean_html_text_handles_html_and_double_encoded_entities() -> None:
    raw = (
        "&lt;p&gt;Build &amp; ship &lt;strong&gt;reliable&lt;/strong&gt; "
        "systems.&lt;/p&gt;&lt;p&gt;Second line.&lt;/p&gt;"
    )
    assert clean_html_text(raw) == "Build & ship reliable systems.\nSecond line."
    assert clean_html_text("   <script>alert(1)</script>   ") is None


def test_parse_location_variants_and_defaults() -> None:
    loc1 = parse_location("Remote - US")
    assert loc1 == Location(raw="Remote - US", country="US", work_mode="remote")

    loc2 = parse_location("San Antonio, TX")
    assert loc2 == Location(
        raw="San Antonio, TX",
        city="San Antonio",
        state="TX",
        country="US",
        work_mode=None,
    )

    loc3 = parse_location("Hybrid - Austin, Texas")
    assert loc3 == Location(
        raw="Hybrid - Austin, Texas",
        city="Austin",
        state="TX",
        country="US",
        work_mode="hybrid",
    )

    loc4 = parse_location(
        None,
        default={"city": "San Antonio", "state": "TX", "country": "US", "work_mode": "onsite"},
    )
    assert loc4 == Location(
        raw=None,
        city="San Antonio",
        state="TX",
        country="US",
        work_mode="onsite",
    )

    with pytest.raises(ValueError, match="work_mode"):
        Location(work_mode="telepathic")


def test_store_migrates_legacy_db_and_exposes_summary_and_location_via_api(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "legacy.db"
    # Create a pre-Session-05 observations table without summary/location_json
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE observations (
            seq INTEGER PRIMARY KEY AUTOINCREMENT,
            id TEXT NOT NULL UNIQUE,
            source_type TEXT NOT NULL,
            source_id TEXT NOT NULL,
            external_id TEXT,
            dedupe_key TEXT NOT NULL UNIQUE,
            canonical_url TEXT,
            observed_at TEXT NOT NULL,
            last_observed_at TEXT NOT NULL,
            published_at TEXT,
            title TEXT,
            raw_content TEXT NOT NULL,
            content_hash TEXT NOT NULL,
            provenance_json TEXT NOT NULL,
            seen_count INTEGER NOT NULL DEFAULT 1
        );
        """
    )
    conn.execute(
        """
        INSERT INTO observations (
            id, source_type, source_id, external_id, dedupe_key, canonical_url,
            observed_at, last_observed_at, published_at, title, raw_content,
            content_hash, provenance_json, seen_count
        ) VALUES (
            'obs_legacy', 'career_page', 'acme', '1', 'career_page:acme:ext:1',
            'https://example.com/1', '2026-12-01T00:00:00+00:00',
            '2026-12-01T00:00:00+00:00', NULL, 'Legacy Row', '{}', 'abc', '{}', 1
        )
        """
    )
    conn.commit()
    conn.close()

    with ObservationStore(db_path) as store:
        legacy = store.get("obs_legacy")
        assert legacy is not None
        assert legacy.summary is None
        assert legacy.location is None

        rich = Observation.create(
            source_type="community_post",
            source_id="sanantonio_community",
            external_id="post_42",
            canonical_url="https://example.com/post/42",
            observed_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
            title="Need help automating invoice intake",
            summary="Small shop in San Antonio looking for a simple automation.",
            location=Location(
                raw="San Antonio, TX",
                city="San Antonio",
                state="TX",
                country="US",
                work_mode="onsite",
            ),
            raw_content='{"id":"post_42"}',
        )
        store.upsert(rich)

        client = TestClient(create_app(store))
        resp = client.get("/v1/observations", params={"limit": 10})
        assert resp.status_code == 200
        items = resp.json()["items"]
        assert len(items) == 2
        assert items[0]["summary"] is None
        assert items[0]["location"] is None
        assert items[1]["summary"] == "Small shop in San Antonio looking for a simple automation."
        assert items[1]["location"] == {
            "raw": "San Antonio, TX",
            "city": "San Antonio",
            "state": "TX",
            "country": "US",
            "work_mode": "onsite",
        }


def test_greenhouse_adapter_populates_summary_and_location() -> None:
    payload = (FIXTURES_DIR / "greenhouse_board.json").read_bytes()
    adapter = GreenhouseCareerAdapter(fetcher=lambda _url, _t: payload)
    source = SourceConfig(
        source_id="acme",
        adapter="greenhouse",
        settings={"board_token": "acme"},
    )
    obs = adapter.fetch(source, now=datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    assert len(obs) == 2
    assert obs[0].summary == "Build reliable distributed systems."
    assert obs[0].location == Location(raw="Remote - US", country="US", work_mode="remote")
    assert obs[1].summary == "Own ingestion pipelines and storage reliability."
    assert obs[1].location == Location(
        raw="San Francisco, CA",
        city="San Francisco",
        state="CA",
        country="US",
    )


def test_rss_and_atom_adapter_extracts_summary_and_location() -> None:
    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0" xmlns:ev="http://purl.org/rss/1.0/modules/event/">
      <channel>
        <title>San Antonio Maker Events</title>
        <item>
          <guid>evt-101</guid>
          <title>Hardware &amp; Automation Meetup</title>
          <link>https://example.org/events/101</link>
          <pubDate>Tue, 08 Dec 2026 18:00:00 GMT</pubDate>
          <description>&lt;p&gt;Bring your projects and meet local builders.&lt;/p&gt;</description>
          <ev:location>San Antonio, TX</ev:location>
          <category>makers</category>
        </item>
      </channel>
    </rss>"""

    adapter = RssAtomAdapter(fetcher=lambda _u, _t: rss_xml)
    source = SourceConfig(
        source_id="sa_events",
        adapter="rss",
        settings={
            "feed_url": "https://example.org/events.rss",
            "source_type": "event",
            "default_location": {"work_mode": "onsite"},
        },
    )
    obs = adapter.fetch(source, now=datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    assert len(obs) == 1
    assert obs[0].source_type == "event"
    assert obs[0].external_id == "evt-101"
    assert obs[0].title == "Hardware & Automation Meetup"
    assert obs[0].summary == "Bring your projects and meet local builders."
    assert obs[0].location == Location(
        raw="San Antonio, TX",
        city="San Antonio",
        state="TX",
        country="US",
        work_mode="onsite",
    )
    assert obs[0].provenance["categories"] == ["makers"]

    atom_xml = b"""<?xml version="1.0" encoding="utf-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <title>r/sanantonio</title>
      <entry>
        <id>t3_abc123</id>
        <title>Anyone know a reliable local welder?</title>
        <link rel="alternate" href="https://www.reddit.com/r/sanantonio/comments/abc123/" />
        <updated>2026-12-09T10:00:00Z</updated>
        <content type="html">
          &lt;div&gt;Need a small trailer hitch repair this week.&lt;/div&gt;
        </content>
      </entry>
    </feed>"""

    atom_adapter = RssAtomAdapter(fetcher=lambda _u, _t: atom_xml)
    atom_source = SourceConfig(
        source_id="sa_reddit_rss",
        adapter="rss",
        settings={
            "feed_url": "https://www.reddit.com/r/sanantonio/new/.rss",
            "source_type": "community_post",
            "default_location": {"city": "San Antonio", "state": "TX", "country": "US"},
        },
    )
    atom_obs = atom_adapter.fetch(atom_source, now=datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    assert len(atom_obs) == 1
    assert atom_obs[0].external_id == "t3_abc123"
    assert atom_obs[0].summary == "Need a small trailer hitch repair this week."
    assert atom_obs[0].location == Location(city="San Antonio", state="TX", country="US")


def test_reddit_adapter_extracts_selftext_and_default_location() -> None:
    payload = json.dumps(
        {
            "data": {
                "children": [
                    {
                        "data": {
                            "name": "t3_xyz",
                            "title": "Looking for someone to build a quick inventory tracker",
                            "permalink": "/r/smallbusiness/comments/xyz/inventory/",
                            "created_utc": 1796817600,
                            "selftext": (
                                "We run a 5-person warehouse and spreadsheets are breaking."
                            ),
                            "author": "shopowner",
                            "link_flair_text": "Operations",
                            "score": 14,
                            "num_comments": 6,
                        }
                    }
                ]
            }
        }
    ).encode("utf-8")

    adapter = RedditAdapter(fetcher=lambda _u, _t: payload)
    source = SourceConfig(
        source_id="smallbusiness",
        adapter="reddit",
        settings={"subreddit": "smallbusiness"},
    )
    obs = adapter.fetch(source, now=datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    assert len(obs) == 1
    assert obs[0].external_id == "t3_xyz"
    assert obs[0].canonical_url == "https://www.reddit.com/r/smallbusiness/comments/xyz/inventory/"
    assert obs[0].summary == "We run a 5-person warehouse and spreadsheets are breaking."
    assert obs[0].provenance["subreddit"] == "smallbusiness"


def test_hackernews_adapter_extracts_story_text() -> None:
    payload = json.dumps(
        {
            "hits": [
                {
                    "objectID": "424242",
                    "title": "Ask HN: What boring local business workflows still run on paper?",
                    "created_at": "2026-12-09T11:30:00Z",
                    "story_text": "<p>Curious what manual bottlenecks people see in trades.</p>",
                    "author": "builder1",
                    "points": 45,
                    "num_comments": 22,
                }
            ]
        }
    ).encode("utf-8")

    adapter = HackerNewsAdapter(fetcher=lambda _u, _t: payload)
    source = SourceConfig(
        source_id="hn_ask",
        adapter="hackernews",
        settings={"tags": "ask_hn", "limit": 10},
    )
    obs = adapter.fetch(source, now=datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    assert len(obs) == 1
    assert obs[0].external_id == "424242"
    assert obs[0].canonical_url == "https://news.ycombinator.com/item?id=424242"
    assert obs[0].summary == "Curious what manual bottlenecks people see in trades."


def test_json_feed_adapter_extracts_summary_and_location() -> None:
    payload = json.dumps(
        {
            "version": "https://jsonfeed.org/version/1.1",
            "title": "Municipal RFPs",
            "items": [
                {
                    "id": "rfp-2026-9",
                    "url": "https://example.gov/rfp/2026-9",
                    "title": "Fleet Maintenance Data Dashboard",
                    "content_text": "Seeking contractor for lightweight reporting portal.",
                    "date_published": "2026-12-08T15:00:00Z",
                    "location": "San Antonio, TX",
                    "tags": ["rfp", "municipal"],
                }
            ],
        }
    ).encode("utf-8")

    adapter = JsonFeedAdapter(fetcher=lambda _u, _t: payload)
    source = SourceConfig(
        source_id="sa_rfps",
        adapter="json_feed",
        settings={
            "feed_url": "https://example.gov/rfp/feed.json",
            "source_type": "contract_feed",
        },
    )
    obs = adapter.fetch(source, now=datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    assert len(obs) == 1
    assert obs[0].source_type == "contract_feed"
    assert obs[0].summary == "Seeking contractor for lightweight reporting portal."
    assert obs[0].location == Location(
        raw="San Antonio, TX",
        city="San Antonio",
        state="TX",
        country="US",
    )


def test_default_registry_contains_all_builtin_adapters() -> None:
    registry = build_default_registry()
    assert registry.registered_types() == (
        "greenhouse",
        "hackernews",
        "json_feed",
        "reddit",
        "rss",
    )
