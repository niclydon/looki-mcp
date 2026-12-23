# Looki official-parity API findings

Verified live 2026-11-09 (evening ET) from Furnace with the account API
key resolved in place; zero rate-limit responses. This document records
the second Looki contract layer discovered by the RP-116 parity pass:
four endpoints on the API-key surface that the pre-2026-11-09 contract
did not carry, plus the official hosted-MCP / CLI stack as upstream
context. Field shapes are also documented per-model in
`looki_mcp/models.py`.

## New endpoints on the API-key surface (all live, envelope code 0)

### GET /memory/overview
- data: `{summaries, updated_at}`
- summaries keys: identity, lifestyle, traits, interests, relationships,
  current_experiences, looki_preferences
- A consolidated personal-context summary, not an event timeline.
- Wrapped by tool `get_memory_overview` (OB-69894).

### GET /summaries
- Required params: exactly `start_date`, `end_date`, `type`.
- type enum: daily | weekly | chat | moment (lowercase only; an uppercase
  value returns 422 and the error reveals the full enum). Omitting `type`
  returns 422 (missing query.type).
- data: `{type, items[{on_date, summary}]}`
- Param trap: passing `date=` or `from_date`/`to_date` returns a
  misleading HTTP 400, envelope code 100, "Date parameter is required".
- Range contract (verified live 2026-11-09): spans longer than 7 days
  are rejected for the daily-type records (8-day daily span -> HTTP 400
  code 100; 7 days OK). `get_summaries` pages longer ranges as adjacent
  non-overlapping 7-day windows and merges (OB-69895).

### GET /health-reports
- Required params: exactly `start_date`, `end_date` (same 400 code 100
  trap as /summaries).
- data: `{items[{date, tz, report_data}]}`
- report_data keys: summary, calorie, daily_metrics, dietary_review,
  events, time_range. Values are Looki's own observations/estimates.
- Range contract (verified live 2026-11-09): wide ranges are SILENTLY
  truncated to the first 30 days of the range (a 2026-09-01..2026-11-08
  request returned only 2026-09-01..2026-09-30, code 0, no error).
  `get_health_reports` pages ranges as adjacent non-overlapping 30-day
  windows and merges (OB-69896).
- The route is the plural /health-reports; /health and /health/reports
  are 404.

### GET /chat/history
- Params: `limit`, `since` (ISO 8601 with offset), `cursor`.
- data: `{items[{role, text, created_at}], has_more, next_cursor}`;
  cursor round-trip verified live (page 2 returns code 0).
- Wrapped by tool `get_chat_history` (OB-69897), default limit 50
  (matching the official CLI examples), cursor passed through opaquely.
- /chat, /chats, /chat/messages, /chat/summaries are all 404. Chat
  summaries are the /summaries record with type=chat.

## False routes
- /moments/dates and /journals/dates are NOT endpoints: they return
  HTTP 422 with the validation loc pointing at the detail route's path
  param (["path","moment_id"] / ["path","journal_id"]) — path-param
  capture, the same trap class as /moments/{non-UUID}. The official
  CLI's `moment dates` / `journal dates` commands sit on top of other
  endpoints.
- Singular variants all 404: /memory, /overview, /summary,
  /life-summaries, /health, /health/reports, /chat, /chat/summaries,
  /chats, /chat/messages.

## Official stack inventory (upstream context, NOT our dependencies)

- Repos: looki-ai/looki-plugin (v1.0.3, 2026-11-04) and
  looki-ai/looki-skills — the only two public repos in the looki-ai org.
  Both carry the single skill `looki-personal-memory` (SKILL.md sha256
  prefix 76718777b5d9, byte-identical in both; synced into the plugin by
  workflow; skills releases publish to ClawHub under owner `looki`).
- Hosted MCP: https://open.looki.ai/mcp — OAuth only. Unauthenticated
  GET returns 401 with WWW-Authenticate Bearer and resource_metadata at
  https://open.looki.ai/.well-known/oauth-protected-resource/mcp.
  Authorization server https://open.looki.ai: /oauth/authorize,
  /oauth/token, /oauth/register (dynamic client registration),
  /oauth/revoke; grant types authorization_code + refresh_token; PKCE
  S256 only; scope `read` only. The hosted MCP's tool names/schemas are
  published nowhere; the skill instructs agents to discover them via the
  client. Enumerating them requires an interactive browser OAuth flow.
- CLI: @looki-ai/cli on npm (created 2026-09-24; v0.6.1 published
  2026-11-09). Bin `looki`; device-authorization login (`looki login`,
  `looki auth status`); config at $LOOKI_HOME/config.toml (default
  ~/.looki/config.toml); `--json` returns the original server envelope.
  Command table: `looki memory overview`, `looki moment
  list/search/dates/view/files`, `looki journal list/dates/view`,
  `looki summary list --type daily|weekly|chat`, `looki health list`,
  `looki chat history --limit/--since`.
- The old upstream skill URL
  https://web.looki.ai/agent/looki-memory/SKILL.md returns 404; the
  canonical skill is now `looki-personal-memory` in looki-ai/looki-skills.

## Probe candidate-generation rule

The 2026-11-09 morning probe missed all four endpoints because its
speculative path list lacked the exact names. Future probe candidates
come FIRST from the official CLI command table + the skill's record
types, and only second from speculative names. scripts/api_contract_probe.py
carries this rule in its header (OB-69900).

## Decisions recorded by RP-116
- No migration to the hosted OAuth MCP: it would lose durable media
  capture, backfill, frame extraction, VLM realtime description, and the
  Nexus ingest path, and per-client interactive auth does not fit a
  server.
- @looki-ai/cli is not a runtime dependency (interactive device login,
  per-machine config).
- No /moments/dates- or /journals/dates-style tools (false routes).


## Dec 2026 parity pass (RP-118, verified live 2026-12-22)

This section is the Dec 2026 layer (OB-71677..OB-71681). It does not
rewrite the Nov 2026 record above. Runtime behaviour for the items in
OB-71677..OB-71680 shipped in those OBs; OB-71681 is documentation
only (models.py + this record) for the remaining drift.

### Dual-mode surfaces (already documented in models.py by OB-71679 / OB-71680)

- GET /journals has two modes. The documented flat mode
  (start_date / end_date / limit / cursor / sort -> flat entries +
  opaque next_cursor, cursor round-trip verified live 2026-12-22) is
  canonical since OB-71679; the undocumented legacy bucket mode
  (max_days / cursor_date / sort_order -> day buckets +
  next_cursor_id) is historical only and no production code path
  requests it. Flat entries carry exactly the key set
  {content, created_at, date, description, id, media_items,
  recorded_at, title, type, tz} — no start_date and no bucket fields.
- GET /moments likewise has two live modes (OB-71680): the legacy
  on_date bare-list mode and the documented range mode
  (start_date / end_date / limit / cursor / sort -> {items, has_more,
  next_cursor}). GET /moments/search returns next_cursor and accepts
  limit/cursor as well as page/page_size; the two styles are mutually
  exclusive upstream (page/page_size combined with cursor returns
  HTTP 400).

### GET /events/latest (OB-71678)

- The deprecated GET /realtime/latest-event (still HTTP 200 on
  2026-12-22, detail says deprecated) is replaced by the canonical
  GET /events/latest from the platform API reference and CLI
  (`looki event latest`), verified live 200 code 0 on 2026-12-22.
  The deprecation message's suggested GET /agents/events/latest
  returns 404 on every probed base and is not used. The probe window
  had no event (data null), so the event-present shape on the new
  path is unverified; models.py records the legacy shape as the
  documented expectation.

### GET /chat/history start_time (OB-71677)

- Upstream renamed the chat-history filter from `since` to
  `start_time`: sending `since` was silently ignored, while
  `start_time` filtered correctly in the 2026-12-22 live probe.
  The tool's public argument stays `since` and is sent upstream as
  `start_time`. Upstream caps `limit` at 100 (101 returns HTTP 422,
  envelope code 100).

### New journal type: MOMENT_TEXT

- A new journal type MOMENT_TEXT appears live (legacy bucket scan of
  2026-12-21/22 and the flat-mode type set) but was absent from
  models.py. The observed flat-100 type set is 9 types:
  AUDIO_SUMMARY, COMIC_PAGE, DAILY_HEALTH_REPORT, DAILY_VLOG, DIARY,
  MANUAL_AUDIO_SUMMARY, MOMENT_TEXT, PLOG, YESTERDAY_RECAP.
  models.py records this set as
  JOURNAL_TYPES_OBSERVED_FLAT_2026_12_22 (OB-71681).
  scripts/api_contract_probe.py carries its own KNOWN_JOURNAL_TYPES
  copy; registering MOMENT_TEXT there is OB-71682, not this OB.
- Downstream measured shape (Nexus raw and silver, 2026-12-22,
  RP-119 F-6 dedupe note): 121 MOMENT_TEXT entries, 2026-11-19 to
  2026-12-21 (~3.7/day); no title, no media, no moment link;
  description averaging 63 chars; content present on 40% of entries.
  Downstream raw journal vocabulary is 14 types (the upstream 9
  plus WEEKLY_JOURNAL, STORYBOARD, DIETARY, DAILY_ROUTINE,
  SYSTEM_POST). Gold named counters miss MOMENT_TEXT among 629 of
  2,078 journals with no named counter (a consumer-discipline issue;
  entries_by_type is complete). KG eligibility of MOMENT_TEXT is a
  separate requires_decision item in RP-119; harvester/coverage
  semantics are likewise separate (RP-119 F-8).

### GET /summaries: moment enum, docs-vs-live discrepancy

- Platform docs list /summaries `type` as only daily | weekly | chat,
  but the live 422 enum error for an invalid value (e.g. type=DAILY)
  lists 'daily', 'weekly', 'chat' or 'moment', and type=moment
  returns items (all verified live 2026-12-22). `moment` is a fourth
  accepted value live, absent from the platform docs. models.py
  already carried the live enum; this record makes the discrepancy
  explicit.

### GET /health-reports: cap wording

- Platform docs say `end_date` is 'capped at 29 days after
  start_date'. Live behaviour (2026-12-22) matches the cap in effect
  but is silent truncation, not an error: a 40-day request still
  returned only the first 30 inclusive days
  (2026-11-12..2026-12-11), envelope code 0, no error. Record both:
  docs cap wording (29 days after start) and live silent truncation
  (first 30 inclusive days). This extends, and does not contradict,
  the Nov 2026 30-day truncation note above.
- Operational note, not a defect: the latest health report date was
  2026-12-15 on 2026-12-22 (upstream generation lag).

### Doc hashes and upstream versions (2026-12-22)

- Doc hashes moved: platform api-reference HTML sha256 prefix
  c4e2d875d39c8838, cli 48e8955f9cb54e8c, looki-personal-memory
  skill 4e7add06a36b8b8a (was 76718777b5d9 in the Nov 2026 record
  above).
- CLI is now 0.7.0 (2026-12-09), with config * and auth refresh
  commands (the Nov record above carries CLI v0.6.1, 2026-11-09).
- Plugin 1.0.6 / skills 1.1.0 (2026-12-11) (the Nov record above
  carries plugin v1.0.3, 2026-11-04).
