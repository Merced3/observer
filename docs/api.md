# Observer Consumer API (`v1`)

Observer exposes a **read-only, pull-based HTTP API** so downstream consumers (such as `opportunity-runner`) can ingest normalized `Observation` records without touching Observer's SQLite database directly.

- **Default bind address:** `http://127.0.0.1:8765` (configurable via `OBSERVER_API_HOST` and `OBSERVER_API_PORT`)
- **Read-only & replay-safe:** No endpoint mutates Observer's state. Consumers track their own cursor (`after_seq`) and can replay from any earlier cursor or timestamp safely.
- **Source-neutral:** Filtering is strictly by `source_type` and `source_id`. Observer never exposes domain-specific scoring or relevance fields.

---

## Endpoints

### `GET /v1/observations`

Fetch observations strictly ordered by monotonic sequence number (`seq ASC`).

#### Query Parameters

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `after_seq` | integer (`>= 0`) | `null` | Return observations with `seq > after_seq`. |
| `since` | string (ISO-8601 UTC) | `null` | Return observations with `observed_at >= since`. Must include a timezone offset (e.g. `Z` or `+00:00`). |
| `source_type` | string | `null` | Optional exact match on `source_type` (e.g. `career_page`). |
| `source_id` | string | `null` | Optional exact match on `source_id` (e.g. `stripe`). |
| `limit` | integer (`1..500`) | `50` | Maximum number of observations to return in one page. |

#### Response (`200 OK`)

```json
{
  "items": [
    {
      "seq": 1,
      "id": "obs_4f1c...",
      "source_type": "career_page",
      "source_id": "acme",
      "external_id": "101",
      "canonical_url": "https://boards.greenhouse.io/acme/jobs/101",
      "observed_at": "2026-12-07T10:00:00+00:00",
      "published_at": "2026-12-06T18:30:00+00:00",
      "title": "Senior Backend Engineer",
      "raw_content": "{...}",
      "content_hash": "a3b9...",
      "provenance": {
        "adapter": "greenhouse",
        "board_token": "acme"
      }
    }
  ],
  "next_cursor": 1,
  "has_more": false
}
```

- `next_cursor`: `seq` of the last returned item, or the supplied `after_seq` if no new items were returned (or `null` if the store is empty and no `after_seq` was provided).
- `has_more`: `true` if at least one more matching observation exists after this page.

#### Error Responses

- `400 Bad Request`: `since` is empty, malformed, or missing a timezone offset.
- `422 Unprocessable Entity`: `after_seq < 0` or `limit` outside `1..500`.

---

### `GET /v1/observations/{observation_id}`

Fetch a single observation by its deterministic `id` (`obs_...`).

- **`200 OK`**: Returns a single sequenced observation object (same shape as an element of `items` above).
- **`404 Not Found`**: No observation exists with that `id`.

---

### `GET /health`

Returns Observer's operational health and per-source ingestion metrics.

#### Response (`200 OK`)

```json
{
  "status": "ok",
  "healthy": true,
  "total_observations": 1420,
  "sources": {
    "stripe": {
      "source_id": "stripe",
      "adapter": "greenhouse",
      "healthy": true,
      "last_poll_at": "2026-12-07T11:00:00+00:00",
      "last_success_at": "2026-12-07T11:00:00+00:00",
      "last_error_at": null,
      "last_error": null,
      "consecutive_failures": 0,
      "total_polls": 12,
      "total_failures": 0,
      "last_fetched": 746,
      "last_created": 0,
      "last_updated": 746,
      "total_items_created": 746
    }
  },
  "harness": {
    "harness": "observer",
    "healthy": true,
    "health_checks": {
      "sources": true
    }
  }
}
```

- `status` is `"ok"` when all sources and harness checks are healthy, or `"degraded"` when any source has `consecutive_failures > 0` or a harness health check fails.
- `/health` always returns HTTP `200` when the API process itself is alive so callers can inspect the JSON payload cleanly.
- The `harness` key is included whenever the API is attached to a running `automation-harness` instance.

---

## Consumer Pattern (e.g. `opportunity-runner`)

```python
cursor = load_local_cursor()  # e.g. 0 on first run
while True:
    resp = httpx.get(
        "http://127.0.0.1:8765/v1/observations",
        params={"after_seq": cursor, "source_type": "career_page", "limit": 100},
        timeout=10.0,
    )
    resp.raise_for_status()
    page = resp.json()
    for obs in page["items"]:
        process_observation(obs)
        cursor = obs["seq"]
        save_local_cursor(cursor)
    if not page["has_more"]:
        break
```
