# Observer Operations Guide

This guide covers running **observer** as an always-on, standalone service on a
Linux VPS (via `systemd`), managing watched sources, and connecting downstream
consumers without coupling `observer` to any single consumer.

## 1. VPS Installation & `systemd` Setup

1. Clone `observer` and `automation-harness` onto the VPS (for example under
   `/opt/observer` and `/opt/automation-harness`), create a Python 3.11+
   virtual environment, and install dependencies:

   ```bash
   cd /opt/observer
   python3 -m venv .venv
   .venv/bin/pip install -e /opt/automation-harness -e .
   ```

2. Create runtime configuration files (never commit `.env` or `sources.json`):

   ```bash
   cp .env.example .env
   cp sources.example.json sources.json
   ```

   Edit `.env` to set `OBSERVER_DATA_DIR`, `OBSERVER_SOURCES_CONFIG`,
   `OBSERVER_API_HOST`, `OBSERVER_API_PORT`, and polling defaults as needed.
   All paths and ports are environment-driven; no machine-specific paths are
   hardcoded in the codebase.

3. Install the `systemd` unit from `deploy/observer.service`:

   ```bash
   sudo cp /opt/observer/deploy/observer.service /etc/systemd/system/observer.service
   # Edit User, WorkingDirectory, EnvironmentFile, and ExecStart if needed
   sudo systemctl daemon-reload
   sudo systemctl enable --now observer
   ```

## 2. Start, Stop, Restart, and Health Checks

### Service lifecycle

```bash
sudo systemctl start observer
sudo systemctl stop observer
sudo systemctl restart observer
sudo systemctl status observer
```

`automation-harness` enforces a single-instance lock (`$OBSERVER_DATA_DIR/harness.lock`)
so a second copy cannot run against the same data directory, and handles
`SIGTERM`/`SIGINT` cleanly by stopping both scheduled pollers and the HTTP API
before closing SQLite.

### Structured logs (journald)

`automation-harness` emits structured JSON logs to stdout/stderr, which
`systemd`/`journald` captures and rotates automatically:

```bash
journalctl -u observer -f
journalctl -u observer -n 100 --no-pager
```

### Health & status checks

- **HTTP health endpoint:**
  ```bash
  curl -s http://127.0.0.1:8765/health | python3 -m json.tool
  ```
  Returns HTTP `200` with `status` (`"ok"` or `"degraded"`),
  `total_observations`, per-source health (`last_success_at`, `last_error`,
  `consecutive_failures`, item counts), and `harness` runtime status.
- **On-disk harness snapshot:**
  ```bash
  cat /opt/observer/data/status.json
  ```

## 3. Adding or Removing Watched Sources

Watched sources are declared in the JSON file pointed to by
`OBSERVER_SOURCES_CONFIG` (default `sources.json`; see `sources.example.json`
for the schema).

1. **Add a source:** append an entry to `"sources"` with a unique `source_id`,
   registered `adapter` (e.g. `"greenhouse"`), optional `poll_interval_s`
   (falls back to `OBSERVER_DEFAULT_POLL_INTERVAL_S`), `enabled: true`, and
   adapter `settings`.
2. **Pause or remove a source:** set `"enabled": false` (keeps historical
   observations and `source_health` intact) or remove the entry from
   `sources.json`.
3. **Apply changes:** restart the service:
   ```bash
   sudo systemctl restart observer
   ```
   Existing observations, sequence cursors, and source health history are
   preserved in SQLite across restarts.

## 4. Connecting Downstream Consumers (Multi-Consumer Access)

Observer is a neutral, read-only ingestion service. Consumers **must not**
read Observer's SQLite database directly; instead, they pull from the HTTP API
documented in [`docs/api.md`](api.md).

### Independent cursors per consumer

Each consumer (`opportunity-runner`, a future dashboard, an ad-hoc script, etc.)
tracks its own `after_seq` cursor:

```bash
curl -s "http://127.0.0.1:8765/v1/observations?after_seq=0&limit=50"
```

Because `GET /v1/observations` is strictly read-only, multiple consumers can
read at different speeds, filter by `source_type` or `source_id`, or replay
from an older `after_seq` cursor without affecting Observer or each other.

### Local consumers (same VPS)

Keep the default bind address in `.env`:

```dotenv
OBSERVER_API_HOST=127.0.0.1
OBSERVER_API_PORT=8765
```

Co-located services (such as `opportunity-runner`) connect to
`http://127.0.0.1:8765`.

### Cross-host consumers (over Tailscale)

To let a consumer on another machine (e.g. your laptop or another VPS) read
from Observer without exposing it to the public internet:

1. Find the VPS's Tailscale IPv4 address (`tailscale ip -4`, e.g. `100.x.y.z`).
2. Bind Observer to that Tailscale IP in `.env`:
   ```dotenv
   OBSERVER_API_HOST=100.x.y.z
   OBSERVER_API_PORT=8765
   ```
   *(If you need both localhost and Tailscale access, bind `0.0.0.0` and
   restrict port `8765` in the VPS firewall to `lo` and `tailscale0` only.)*
3. Restart Observer (`sudo systemctl restart observer`) and point the remote
   consumer at `http://100.x.y.z:8765`.
