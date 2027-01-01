# looki-mcp

An MCP (Model Context Protocol) server for the [Looki](https://web.looki.ai) wearable
camera — giving Claude, ChatGPT, and other AI assistants access to your personal
memories, moments, photos, AI-generated highlights, and written journal entries.

> **October 2026 upstream change:** Looki retired `GET /for_you/items` (it now returns
> HTTP 400, envelope code 105). On 2026-10-16 `get_highlights` was rebuilt on top of
> `GET /journals`. If you deployed before then, pull and restart; older copies return
> errors from `get_highlights`. Details in [CHANGES.md](./CHANGES.md).

## What It Does

Looki L1 is a wearable camera that passively captures your daily life. This MCP server
exposes your Looki data through 35 tools that AI assistants can use to answer questions like:

- "What did I do last Thursday?"
- "Find the moment where I was at the coffee shop"
- "Show me my recent highlights"
- "What have I been up to this week?"
- "Recap my week from my journal" / "What does my journal say about today?"
- "Find the journal entry where I wrote about the hike"
- "What am I doing right now?" *(requires Proactive Mode)*

## Prerequisites

- **Python** 3.11 or later (or Docker)
- A **Looki account** with an L1 device
- Your Looki **base URL** and **API key** (see below)
- **ffmpeg** 5.1 or newer if you want to use `extract_video_frames`

## Getting Your Credentials

1. Go to [web.looki.ai/api-keys](https://web.looki.ai/api-keys)
2. Generate a new API key (or use an existing one)
3. Copy your **Base URL** and **API Key** (starts with `lk-`)

## Installation

```bash
git clone https://github.com/niclydon/looki-mcp.git
cd looki-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.lock
python main.py setup        # interactive credentials wizard
python main.py              # start the server
```

`requirements.txt` holds the human-readable dependency bounds (every direct
dependency carries both a lower and an upper bound); `requirements.lock` is the
pinned resolution the deploy installs from, regenerated from a clean
Python 3.12 resolution with:

```bash
uv pip compile requirements.txt --python-version 3.12 -o requirements.lock
```

After changing a bound, regenerate the lock in the same commit so deploys keep
carrying the verified resolution instead of floating on the day's pip resolve.

The Looki logo (`assets/looki-logo.ico`) ships with the repo — nothing to fetch.

## Configuration

The easiest path is the **interactive wizard** — it prompts for your credentials,
verifies them against the live Looki API, auto-generates a strong origin secret
if you want one, and writes a properly-permissioned `.env` for you:

```bash
python main.py setup
```

The wizard:
- Asks for your Looki base URL and API key (the API key prompt hides your typing)
- Validates them by calling `/me` against your account, so typos fail fast
- Asks for optional settings (port, timezone, public URL) with sensible defaults
- Offers to auto-generate `ORIGIN_SHARED_SECRET` so you don't have to think about it
- Re-running the wizard preserves your existing values as defaults — press Enter to keep them
- Writes `.env` with mode `600` (owner read/write only)

You can re-run `python main.py setup` any time to update credentials.

### Manual configuration

If you'd rather edit a file directly:

```bash
cp .env.example .env
```

Edit `.env`:

```
LOOKI_BASE_URL=https://your-looki-base-url
LOOKI_API_KEY=lk-your-api-key-here
LOOKI_PORT=3456
LOOKI_BIND_HOST=0.0.0.0
LOOKI_MCP_BASE_URL=https://looki-mcp.yourdomain.com   # optional, enables icon display
ORIGIN_SHARED_SECRET=                                  # optional, request-level auth
```

### Environment Variables

| Variable | Required | Description |
|---|---|---|
| `LOOKI_BASE_URL` | yes | Your Looki API base URL — generate at [web.looki.ai/api-keys](https://web.looki.ai/api-keys) |
| `LOOKI_API_KEY` | yes | API key starting with `lk-` |
| `LOOKI_PORT` | no | HTTP port for the server (default: `3456`) |
| `LOOKI_BIND_HOST` | no | Bind address for uvicorn (default: `0.0.0.0`). Set `127.0.0.1` for same-host reverse-proxy setups (Cloudflare Tunnel, Caddy, nginx on the box) so the raw server isn't on the network. Docker users must use `0.0.0.0` (default) or published ports won't reach the process. |
| `LOOKI_MCP_BASE_URL` | no | Public URL of this server, used for icon display in MCP clients |
| `LOOKI_USER_TIMEZONE` | no | IANA timezone name (e.g. `America/New_York`) for "today"/"recent" date calculations. Defaults to UTC when unset. See [Timezone Handling](#timezone-handling) below. |
| `LOOKI_TLS_CERT_PATH` | no | Path to TLS certificate file (PEM). When set together with `LOOKI_TLS_KEY_PATH`, the server serves HTTPS directly. See [TLS / HTTPS](#tls--https) below. |
| `LOOKI_TLS_KEY_PATH` | no | Path to TLS private key file (PEM). Must be set together with `LOOKI_TLS_CERT_PATH`. |
| `ORIGIN_SHARED_SECRET` | no | Shared secret required in the `x-origin-secret` header on every request. Strongly recommended for any public deployment. See [Origin Secret](#origin-secret) below. |
| `FFMPEG_BIN` | no | Path to the `ffmpeg` binary for `extract_video_frames` (default: `ffmpeg` on `PATH`). |

### Origin Secret

`ORIGIN_SHARED_SECRET` is a simple but effective gate: every request to `/mcp`
must include an `x-origin-secret: <value>` header that matches the env-var
value, or the server returns `401 Unauthorized`.

**Why you want this for public deployments:**
Without the secret, the server URL itself is your only "auth" — anyone who
discovers it can call your tools, drain your 60 req/min Looki rate limit, and
read your captured memories. With it, even if someone finds the URL they
can't make tool calls without the matching secret.

**Generate a strong secret:**
```bash
openssl rand -hex 32
# 64 hex chars — copy this into .env as ORIGIN_SHARED_SECRET=...
```

**Configure your MCP client to send the header.** In Claude Desktop's
`claude_desktop_config.json`:
```json
{
  "mcpServers": {
    "looki": {
      "type": "http",
      "url": "https://looki-mcp.example.com/mcp",
      "headers": { "x-origin-secret": "your-64-char-hex-string" }
    }
  }
}
```

In claude.ai, add it under **Request headers** when you add the custom connector
(`x-origin-secret` as the name, your secret as the value).

**What's exempt:** `/health` (so monitoring still works) and `/logo.ico` (so
MCP clients can fetch the icon during pre-session metadata exchange).

**What it does NOT replace:**
- TLS — the secret is sent in cleartext over plain HTTP and can be sniffed.
  Only meaningful when paired with HTTPS (direct or via reverse proxy).
- Per-user auth — anyone with the secret can impersonate the legit client.

The startup banner reports `Origin-secret guard ENABLED` or `DISABLED` so
you can see which mode is active in your logs.

### Bind Host (LOOKI_BIND_HOST)
The server binds to `LOOKI_BIND_HOST` (default `0.0.0.0`). 

- Leave default for Docker, direct exposure, or when a proxy is on a different host.
- Set to `127.0.0.1` for "localhost only" when the reverse proxy (Caddy, Cloudflare
  Tunnel, nginx) runs on the *same machine* — the proxy reaches the MCP via loopback
  while nothing on the LAN can hit the raw port directly.
- The startup log now prints the actual bound address (no more hard-coded 0.0.0.0 lie).

Docker healthchecks and published ports require the default `0.0.0.0` inside the
container; the compose file and Dockerfile assume this.

### Optional Video Extras

`extract_video_frames` shells out to `ffmpeg` to sample stills from a Looki
video file. If `ffmpeg` is unavailable, the base server still runs and that
tool returns a clear error instead of crashing startup. The binary path can be
overridden with `FFMPEG_BIN` (see Environment Variables table and `.env.example`).

### Optional Realtime / Forge Extras

The `describe_realtime_event` tool (see Available Tools) can optionally augment
the raw realtime payload with a one-sentence visual description of a device
snapshot by calling a Forge VLM instance.

- Set `FORGE_URL` (and optionally `FORGE_API_KEY` and `FORGE_VLM_MODEL`) to
  enable this. The call is best-effort; failures are swallowed so the tool
  still returns the raw event.
- `LANGFUSE_*` vars (when `LANGFUSE_ENABLED=true`) will trace the VLM call
  using the Langfuse Python SDK (trace/generation names prefixed
  `looki-mcp.realtime.describe`). This is the same observability stack used
  elsewhere; useful for cost/quality analysis of the descriptions.
- These are advanced/optional — most users only need the core Looki creds.
  Requires a separate Forge deployment (see your Forge docs) that supports
  the vision model you choose.

See `.env.example` for the exact variable names and example values.

### TLS / HTTPS

MCP clients like claude.ai require the server URL to be HTTPS for any public deployment.
You have two ways to satisfy that:

#### Option 1 — Reverse proxy in front (recommended for most users)

Run the server as plain HTTP on a private network or localhost, and put a TLS-terminating
reverse proxy in front. The server doesn't need to know about TLS.

Common choices:
- **Cloudflare Tunnel** — zero-config public HTTPS, free tier covers personal use
- **Tailscale Funnel** — public HTTPS over Tailscale, no port forwarding needed
- **Caddy** — `caddy reverse-proxy --to localhost:3456 --from looki-mcp.example.com`
- **nginx** — standard `proxy_pass` config

Leave `LOOKI_TLS_CERT_PATH` and `LOOKI_TLS_KEY_PATH` unset for this mode.

#### Option 2 — Direct HTTPS (server binds TLS itself)

Set both env vars to PEM-format files:

```
LOOKI_TLS_CERT_PATH=/etc/letsencrypt/live/looki-mcp.example.com/fullchain.pem
LOOKI_TLS_KEY_PATH=/etc/letsencrypt/live/looki-mcp.example.com/privkey.pem
```

The server validates both files exist on startup; it exits with an error if either
is missing or only one of the pair is set. The startup banner reports `https://`
when TLS is active.

For a Let's Encrypt cert via certbot:

```bash
sudo certbot certonly --standalone -d looki-mcp.example.com
# Then point the env vars at /etc/letsencrypt/live/looki-mcp.example.com/{fullchain.pem,privkey.pem}
# Make sure the user running looki-mcp can read those paths.
```

For testing locally with a self-signed cert:

```bash
openssl req -x509 -newkey rsa:2048 -keyout key.pem -out cert.pem -days 365 \
    -nodes -subj "/CN=localhost"
LOOKI_TLS_CERT_PATH=$(pwd)/cert.pem LOOKI_TLS_KEY_PATH=$(pwd)/key.pem python main.py
# MCP clients won't accept self-signed certs by default — this is for verification only.
```

### Timezone Handling

Most tools take explicit `YYYY-MM-DD` dates as arguments and pass them through to the
Looki API verbatim — those tools are timezone-agnostic.

The two convenience tools that compute dates themselves (`get_recent_activity`,
`get_todays_moments`) need to know what "today" means. Behavior:

- **`LOOKI_USER_TIMEZONE` set** (e.g. `America/New_York`): "today" is the current
  date in that timezone. The value is validated on startup against `zoneinfo` —
  invalid names cause the server to exit with a clear error.
- **`LOOKI_USER_TIMEZONE` unset**: "today" is the current UTC date.

Either way, every response from these tools includes **both** `*_local` and `*_utc`
date fields plus the configured `timezone` name, so the AI assistant or human consumer
can always see exactly which calendar boundary was used. Example response from
`get_todays_moments`:

```json
{
  "date_local": "2026-04-29",
  "date_utc":   "2026-04-30",
  "timezone":   "America/New_York",
  "moments":    [ ... ]
}
```

Why a server-level setting (not per-request)? The typical deployment is one user
running their own MCP server. The user knows their own timezone once at deploy
time. A public MCP server has no reliable way to detect the consumer's timezone
across firewalls/proxies/cloud deploys, so an explicit env var beats guessing.

If you're sharing one server across multiple users in different timezones, leave
`LOOKI_USER_TIMEZONE` unset — UTC is the only correct shared default — and have the
AI assistant convert in the conversation.

## Running

```bash
python main.py
```

Expected startup output:

```
looki-mcp: Verifying Looki base URL...
looki-mcp: Base URL verified OK.
[looki-mcp] Server running on http://0.0.0.0:3456/mcp (35 tools)
```

The server validates your credentials before accepting connections — if anything is
wrong (missing var, malformed API key, unreachable base URL), it exits with a clear
error message explaining what to fix.

## Development

Run the offline test suite with the single gate command every lane and
`scripts/deploy.sh` use (OB-69925). It runs each `scripts/test_*.py` offline
suite plus `compileall`, and exits nonzero if any suite fails:

```bash
bash scripts/run_offline_tests.sh   # or: scripts/run_offline_tests.sh
```

- Suite list is an explicit allowlist in the script (22 suites); new offline
  suites must be added there. `scripts/test_all_tools.py` (live — needs real
  Looki credentials) and `scripts/test_deploy.sh` (deploy machinery) are
  excluded by design.
- `scripts/deploy.sh` runs this gate before restarting the service; a red
  suite means no deploy and the old process keeps serving.
- In PR evidence, name this script and its exit status (e.g. "`scripts/run_offline_tests.sh` exit 0, 22/22 suites passed") so a reviewer can re-run it verbatim.

## Connecting to Claude

### claude.ai

1. Go to **Customize → Connectors**, click **+ Add**, then **Add custom connector**
2. Enter a name and your server URL: `https://your-server.example.com/mcp`
3. If you set `ORIGIN_SHARED_SECRET`, add `x-origin-secret` under **Request headers**
4. Choose **No sign in** unless you've put an OAuth front door in front of the server
5. The Looki logo will appear if `LOOKI_MCP_BASE_URL` is set

Team and Enterprise owners add custom connectors under **Organization settings → Connectors**.

### Claude Desktop (remote HTTP)

Add to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "looki": {
      "type": "http",
      "url": "https://your-server.example.com/mcp"
    }
  }
}
```


### Muse (Meta)

Muse reaches an MCP server through a custom connector: a small command-line
client Muse runs itself, with the credential held in Muse's secure connection
store and never written to a file or passed in chat. If you use Muse, you do
not configure anything by hand. Paste this repo's URL into your Muse and ask
it to connect your Looki. What follows is the map your Muse needs.

**What Muse needs from you**

- Your server's public MCP endpoint: `https://your-server.example.com/mcp`
  (HTTPS on port 443; Muse's MCP client template refuses anything else)
- Your `ORIGIN_SHARED_SECRET`, if you set one. You enter it on Muse's secure
  credential page, never in chat.

Your Looki API key is not part of this. It stays in the server's own `.env`,
where the server uses it. Muse never sees it, and yours should never ask
for it.

**What your Muse should do**

1. Register the credential through its API-access flow: provider slug
   `looki`, host = your server's host, scheme = API key, placement = custom
   header `x-origin-secret`. If you set no origin secret, skip the credential;
   the client connects without the header.
2. Scaffold a custom connector as `custom.looki` from the MCP client
   template. Set `ENDPOINT` to the `/mcp` URL and configure the client to send
   the credential in the `x-origin-secret` header.
3. Run `list-tools`, paging through every cursor, and review the returned
   tool schemas before adding any tool name to `ALLOWED_TOOLS`.
4. Verify the connection: `GET /health` (exempt from the origin secret) plus
   one harmless read tool against your account, before relying on it.

**Notes**

- Adding the server creates no new built-in tool in Muse; every call goes
  through the connector's client, and only allowlisted tools can be called.
- On a 401 or 403, the first checks are that the request carried the
  `x-origin-secret` header and that the registered host matches the endpoint
  exactly.

## Deployment (systemd)

If you're running on a Linux server and prefer systemd to Docker, a unit file
ships in [`systemd/looki-mcp.service`](systemd/looki-mcp.service). Defaults
assume `/opt/looki-mcp` as the working directory, a dedicated `looki` service
account, and a `.venv` virtualenv inside that directory; adjust the paths and
`User`/`Group` to match your setup.

```bash
# Place repo under /opt and create a dedicated service account
sudo useradd --system --create-home --shell /usr/sbin/nologin looki || true
sudo mkdir -p /opt/looki-mcp
sudo chown looki:looki /opt/looki-mcp
git clone https://github.com/niclydon/looki-mcp /opt/looki-mcp
cd /opt/looki-mcp

# Set up venv + deps (installs from the committed lock; see Installation)
python3 -m venv .venv
.venv/bin/pip install -r requirements.lock

# Configure .env (copy from .env.example, fill in your credentials)
cp .env.example .env
# edit .env

# Install + enable the unit
sudo cp systemd/looki-mcp.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now looki-mcp.service

# Check status / logs
systemctl status looki-mcp
journalctl -u looki-mcp -f
```

## Deployment (Docker)

Set your `.env`, then:

```bash
docker compose up -d        # Build and start
docker compose logs -f      # Follow logs
docker compose down         # Stop
```

Set `LOOKI_MCP_BASE_URL` to your public URL to enable the Looki icon in MCP clients:

```
LOOKI_MCP_BASE_URL=https://looki-mcp.yourdomain.com
```

## Available Tools

| Tool | Description | Key Parameters |
|------|-------------|----------------|
| `get_profile` | User profile (name, email, timezone) | — |
| `get_memory_overview` | Consolidated Looki memory overview (identity, lifestyle, traits, relationships, current experiences) | — |
| `get_summaries` | Looki life summaries (daily/weekly/chat/moment) over a date range; long ranges paged in 7-day windows | `start_date`, `end_date`, `type` |
| `get_health_reports` | Looki daily health reports (diet, activity metrics, estimates); long ranges paged in 30-day windows | `start_date`, `end_date` |
| `get_chat_history` | Past conversations with the Looki assistant (cursor-paged) | `limit`, `since`, `cursor` |
| `get_day_context` | One date assembled across record types (moments, daily summary, health report, journals), per-section failure isolation; the health section carries `freshness` (latest report date, age, `stale` past 3 days, label) | `date` |
| `get_personal_context` | Standing context: memory overview + latest daily + latest weekly summary | — |
| `get_range_timeline` | Per-day timeline over a range (daily summary, moments, journals per day) in an insight envelope with budget meta; 14-day cap, partial coverage labelled | `start_date`, `end_date`, `mode` |
| `commitment_harvester` | To-do list mined from the follow-up sections of recent journals (recap "Suggestions for Today", audio "Action items" / "Follow-ups", older Actionable Suggestions / TODOs) plus explicit `TODO:` lines, by date; narration in entries with no such section is counted, never returned. `commitment_count` (= `total`) is the number of items returned | `days` |
| `the_unwritten` | Significant moments on days with no event-level journal entry (the gaps in your story) | `days`, `min_significance` |
| `places_of_my_life` | Places ranked by visits and time spent, from moment cover locations | `days`, `top_n` |
| `get_moments_calendar` | Calendar view of active days | `start_date`, `end_date` |
| `get_moments_by_date` | All moments on a specific date | `date` |
| `get_moments_in_range` | Moments across a date range as one paginated feed (cursor via `next_cursor`) | `start_date`, `end_date`, `limit`, `cursor`, `sort` |
| `get_moment_details` | Full details for one moment | `moment_id` |
| `get_moment_files` | Photos/videos from a moment | `moment_id`, `highlight`, `limit` |
| `search_moments` | Natural language memory search (page-based, or cursor via `next_cursor`; cursor wins over `page`) | `query`, `start_date`, `end_date`, `page`, `page_size`, `cursor` |
| `get_highlights` | AI-generated highlights (daily vlogs, comic pages, photo logs), derived from journals; scans up to 93 days per call | `limit`, `cursor_id`, `recorded_from`, `recorded_to` |
| `get_realtime_event` | Current real-time detection (beta) | — |
| `describe_realtime_event` | Latest realtime + optional Forge VLM one-sentence visual description (if snapshot + Forge configured) | — |
| `get_recent_activity` | Calendar summary for last N days | `days` |
| `get_todays_moments` | All moments captured today (user TZ) | — |
| `get_moment_with_media` | Moment + media in one call | `moment_id`, `highlight_only` |
| `search_moments_with_details` | Search + fetch details in one call | `query`, `max_results` |
| `extract_video_frames` | Sample still frames from a moment's video file | `moment_id`, `max_frames` |
| `get_journals` | Journal feed (diary recaps, dietary/meeting summaries, storyboards) grouped by day | `cursor_date`, `max_days`, `sort_order`, `mode` |
| `get_journals_calendar` | Which days have journal entries (cheap probe) | `start_date`, `end_date` |
| `get_journals_by_date` | All journal entries for one specific date | `date`, `mode` |
| `get_journal_entry` | Full, untruncated single journal entry by ID | `journal_id` |
| `get_recent_journals` | Journal entries from the last N days (user TZ) | `days`, `mode` |
| `get_todays_journal` | Today's journal, daily recap first (user TZ) | `mode` |
| `backfill_journals` | Walk journal history backwards (bounded date-cursor loop) | `cursor_date`, `max_total_days`, `mode`, `max_pages` |
| `search_journals` | Substring search over recent journal text (client-side) | `query`, `days`, `max_results` |
| `capture_journal_media` | Save one entry's AI images to durable MinIO storage | `journal_id`, `overwrite` |
| `backfill_journal_media` | Sweep history and save all journal media to MinIO | `cursor_date`, `max_total_days`, `max_pages`, `overwrite` |

Journal listing tools accept a `mode` knob — `index` (id/title spine, no content),
`summary` (full content, the default), or `full` (verbatim payload). Looki content
is never truncated in this server (operator rule, 2026-11-09); `index` is the way to
get a spine without bodies.

**Journal media capture.** Journal images are AI-generated and their `temporary_url`s are
short-lived (~10 min) JWTs. When MinIO is configured (see below), `capture_journal_media`
and `backfill_journal_media` copy those images into durable object storage, and
`get_journal_entry` captures on read. Capture is idempotent (already-stored media is
skipped). Without MinIO configured, these tools return a `disabled` status and the rest of
the server works unchanged.

## Saving the Newest Entry to a Folder

A program on the same machine, such as a picture frame or a wall display, can show your
newest comic page (or any other journal type with a picture) without a key of its own:

```bash
python main.py save-latest COMIC_PAGE /path/to/folder
```

Run it from the server's directory, as often as you like (a timer once an hour is plenty).
It writes the picture and a `latest.json` with its date, title and description, replaces both
only when there is a newer entry, and leaves the folder alone when Looki cannot be reached.

## Health Endpoint

```
GET /health
{"status":"ok","server":"looki-mcp","version":"1.2.0","tools":33,"git_commit":"<sha or unknown>","deployed_at":"<UTC mtime of .deployed-sha or unknown>"}
```

Useful for Docker healthchecks, load balancers, and uptime monitoring.

## Rate Limits

The Looki API enforces **60 requests per minute** per API key. Tools return a clear
error message when this limit is reached so the AI assistant can suggest waiting.

## Troubleshooting

**"Missing required environment variables"**
→ Ensure `.env` exists in the project directory and both `LOOKI_BASE_URL` and `LOOKI_API_KEY` are set.

**"Base URL verification failed"**
→ Copy `LOOKI_BASE_URL` exactly as shown at [web.looki.ai/api-keys](https://web.looki.ai/api-keys). Even a trailing slash mismatch will fail verification.

**"LOOKI_API_KEY must start with lk-"**
→ Verify you copied the API key, not the base URL.

**"Rate limit reached (60 requests/minute)"**
→ Wait 60 seconds. If you hit this often, reduce how often the AI calls polling tools like `get_realtime_event`.

**Icon not showing in MCP client**
→ Set `LOOKI_MCP_BASE_URL` to your public server URL (e.g. `https://looki-mcp.example.com`).
→ Confirm `/logo.ico` is accessible: `curl https://your-server.example.com/logo.ico`

**`fastmcp` not found / ImportError on startup**
→ Activate your virtualenv: `source .venv/bin/activate` and re-run `pip install -r requirements.lock`.

## Project Layout

```
looki-mcp/
├── looki_mcp/             # Package
│   ├── config.py          # Env loading + base_url verification
│   ├── client.py          # httpx async client + error formatting
│   ├── models.py          # Pydantic v2 response models
│   ├── server.py          # FastMCP instance, custom routes, tool registration
│   └── tools/             # Tool definitions (one module per category)
├── assets/looki-logo.ico  # Ships with repo, served at /logo.ico
├── scripts/
│   ├── download_logo.py   # Maintenance script — re-fetch logo if Looki updates it
│   └── smoke_test.py      # Import/registration test (no .env needed)
├── main.py                # Entry point
├── requirements.txt       # Human-readable dependency bounds (lock source)
├── requirements.lock      # Pinned resolution the deploy installs from
├── pyproject.toml
├── .env.example
├── Dockerfile
├── docker-compose.yml
├── DECISIONS.md           # Architecture decisions
└── README.md
```

## Design Decisions

For the reasoning behind language choice, framework selection, transport mode, and
other architectural decisions, see [DECISIONS.md](./DECISIONS.md).

## Contributing

1. Fork the repo
2. Create a branch: `git checkout -b feature/my-feature`
3. Run the smoke test: `python scripts/smoke_test.py`
4. Commit your changes: `git commit -m "feat: add my feature"`
5. Push and open a pull request

For significant changes, please open an issue first to discuss the approach.

## License

MIT
