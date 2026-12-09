"""Neutral text cleaning and structured location parsing helpers."""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from observer.models import Location

_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_BLOCK_TAG_RE = re.compile(
    r"</?(?:p|div|br|li|ul|ol|h[1-6]|tr|td|th|section|article|blockquote|hr)\b[^>]*>",
    re.IGNORECASE,
)
_ANY_TAG_RE = re.compile(r"<[^>]+>")
_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")

_US_STATE_ABBREVS: dict[str, str] = {
    "AL": "AL", "AK": "AK", "AZ": "AZ", "AR": "AR", "CA": "CA",
    "CO": "CO", "CT": "CT", "DE": "DE", "FL": "FL", "GA": "GA",
    "HI": "HI", "ID": "ID", "IL": "IL", "IN": "IN", "IA": "IA",
    "KS": "KS", "KY": "KY", "LA": "LA", "ME": "ME", "MD": "MD",
    "MA": "MA", "MI": "MI", "MN": "MN", "MS": "MS", "MO": "MO",
    "MT": "MT", "NE": "NE", "NV": "NV", "NH": "NH", "NJ": "NJ",
    "NM": "NM", "NY": "NY", "NC": "NC", "ND": "ND", "OH": "OH",
    "OK": "OK", "OR": "OR", "PA": "PA", "RI": "RI", "SC": "SC",
    "SD": "SD", "TN": "TN", "TX": "TX", "UT": "UT", "VT": "VT",
    "VA": "VA", "WA": "WA", "WV": "WV", "WI": "WI", "WY": "WY",
    "DC": "DC",
}

_US_STATE_NAMES: dict[str, str] = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR",
    "california": "CA", "colorado": "CO", "connecticut": "CT", "delaware": "DE",
    "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS",
    "kentucky": "KY", "louisiana": "LA", "maine": "ME", "maryland": "MD",
    "massachusetts": "MA", "michigan": "MI", "minnesota": "MN", "mississippi": "MS",
    "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY",
    "north carolina": "NC", "north dakota": "ND", "ohio": "OH", "oklahoma": "OK",
    "oregon": "OR", "pennsylvania": "PA", "rhode island": "RI", "south carolina": "SC",
    "south dakota": "SD", "tennessee": "TN", "texas": "TX", "utah": "UT",
    "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}

_COUNTRY_ALIASES: dict[str, str] = {
    "us": "US",
    "usa": "US",
    "u.s.": "US",
    "u.s.a.": "US",
    "united states": "US",
    "united states of america": "US",
    "uk": "UK",
    "u.k.": "UK",
    "united kingdom": "UK",
    "canada": "CA",
    "germany": "DE",
    "france": "FR",
    "spain": "ES",
    "italy": "IT",
    "netherlands": "NL",
    "australia": "AU",
    "india": "IN",
    "japan": "JP",
    "singapore": "SG",
    "ireland": "IE",
    "mexico": "MX",
    "brazil": "BR",
}

_WORK_MODE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("hybrid", re.compile(r"\bhybrid\b", re.IGNORECASE)),
    ("remote", re.compile(r"\b(?:remote|work\s+from\s+home|wfh|distributed)\b", re.IGNORECASE)),
    ("onsite", re.compile(r"\b(?:on-?site|in-?person|in\s+office)\b", re.IGNORECASE)),
)

_WORK_MODE_STRIP_RE = re.compile(
    r"\b(?:hybrid|remote|work\s+from\s+home|wfh|on-?site|in-?person|in\s+office)\b",
    re.IGNORECASE,
)


def clean_html_text(raw: str | None, *, max_length: int | None = None) -> str | None:
    """Convert raw HTML or plain text into clean, readable plain text.

    Handles double-encoded HTML entities (common in Greenhouse/RSS feeds),
    strips tags, and normalizes whitespace while preserving paragraph breaks.
    """
    if not raw or not isinstance(raw, str):
        return None

    # Unescape twice to handle double-encoded HTML (e.g. &lt;p&gt;).
    text = html.unescape(html.unescape(raw))
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _SCRIPT_STYLE_RE.sub(" ", text)
    text = _BLOCK_TAG_RE.sub("\n", text)
    text = _ANY_TAG_RE.sub(" ", text)
    text = html.unescape(text)

    lines = [_MULTI_SPACE_RE.sub(" ", line).strip() for line in text.split("\n")]
    cleaned = "\n".join(line for line in lines if line)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned).strip()
    if not cleaned:
        return None
    if max_length is not None and max_length > 0 and len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip()
    return cleaned


def detect_work_mode(text: str | None) -> str | None:
    """Detect neutral work/attendance mode ('remote', 'hybrid', 'onsite') from text."""
    if not text:
        return None
    for mode, pattern in _WORK_MODE_PATTERNS:
        if pattern.search(text):
            return mode
    return None


def _normalize_country(token: str) -> str | None:
    key = token.strip().lower()
    return _COUNTRY_ALIASES.get(key)


def _normalize_us_state(token: str) -> str | None:
    stripped = token.strip()
    upper = stripped.upper()
    if upper in _US_STATE_ABBREVS:
        return _US_STATE_ABBREVS[upper]
    return _US_STATE_NAMES.get(stripped.lower())


def parse_location(
    raw: str | None,
    *,
    default: dict[str, Any] | None = None,
) -> Location | None:
    """Parse a raw location string into a structured `Location`, with optional defaults.

    Examples:
        - "San Antonio, TX" -> city="San Antonio", state="TX", country="US"
        - "Remote - US" -> country="US", work_mode="remote"
        - "Hybrid - Austin, TX" -> city="Austin", state="TX", country="US", work_mode="hybrid"
    """
    from observer.models import Location

    clean_raw = " ".join(raw.split()).strip() if isinstance(raw, str) and raw.strip() else None

    city: str | None = None
    state: str | None = None
    country: str | None = None
    work_mode: str | None = None

    if clean_raw:
        work_mode = detect_work_mode(clean_raw)
        # Take the first location if multiple are separated by ';' or '|'
        primary = re.split(r"[;|]", clean_raw)[0].strip()
        # Strip work-mode tokens and surrounding punctuation
        stripped = _WORK_MODE_STRIP_RE.sub("", primary)
        stripped = re.sub(r"[\(\)\[\]]", " ", stripped)
        stripped = re.sub(r"^[\s,\-–—:/]+|[\s,\-–—:/]+$", "", stripped).strip()

        if stripped:
            parts = [p.strip(" -–—") for p in stripped.split(",") if p.strip(" -–—")]
            if len(parts) == 1:
                single = parts[0]
                norm_country = _normalize_country(single)
                norm_state = _normalize_us_state(single)
                if norm_country:
                    country = norm_country
                elif norm_state:
                    state = norm_state
                    country = "US"
                else:
                    city = single
            elif len(parts) == 2:
                first, second = parts[0], parts[1]
                norm_state = _normalize_us_state(second)
                norm_country = _normalize_country(second)
                if norm_state:
                    city = first
                    state = norm_state
                    country = "US"
                elif norm_country:
                    norm_first_state = _normalize_us_state(first)
                    if norm_first_state:
                        state = norm_first_state
                    else:
                        city = first
                    country = norm_country
                else:
                    city = first
                    state = second
            else:
                city = parts[0]
                norm_state = _normalize_us_state(parts[1])
                state = norm_state or parts[1]
                norm_country = _normalize_country(parts[-1])
                country = norm_country or parts[-1]
                if norm_state and not country:
                    country = "US"

    if default and isinstance(default, dict):
        if city is None and default.get("city"):
            city = str(default["city"]).strip() or None
        if state is None and default.get("state"):
            state = str(default["state"]).strip() or None
        if country is None and default.get("country"):
            country = str(default["country"]).strip() or None
        if work_mode is None and default.get("work_mode"):
            work_mode = str(default["work_mode"]).strip().lower() or None
        if clean_raw is None and default.get("raw"):
            clean_raw = str(default["raw"]).strip() or None

    if not any((clean_raw, city, state, country, work_mode)):
        return None

    return Location(
        raw=clean_raw,
        city=city,
        state=state,
        country=country,
        work_mode=work_mode,
    )
