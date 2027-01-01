# Changes

Chronological per-phase log. Each entry points at the long-form story in
`docs/narrative/`.

## 2026-12-31 — save-latest: the newest entry as files

`python main.py save-latest TYPE DIR` keeps the newest journal entry of
one type in a folder: its picture and a latest.json with date, title and
description. Made for displays on the same machine, which then need no
key. It reads the flat /journals feed for the last three days, fetches
the picture only when the entry is new, replaces latest.json last, and
never writes or prints a media URL. Tests: scripts/test_save_latest.py.

## 2026-12-27 — Frame extraction works on current ffmpeg

`extract_video_frames` passed `-vsync 0`, which current ffmpeg releases
no longer accept (9.1 stops with "Unrecognized option 'vsync'"). It now
passes `-fps_mode passthrough`, the same behavior under the name ffmpeg
has used since 5.1, so 5.1 is the new minimum. The offline gate runs the
real command against the installed ffmpeg, so a dropped option fails there.

## 2026-12-26 — Health freshness label in get_day_context (OB-71716)

Looki had generated no health report since 2026-12-15, and
`get_day_context` returned an empty `health_report` section for every day
after it, which reads the same as a day with nothing to report. The Looki
Today refresh takes its health section from this tool and its cron body is
never executed, so the staleness guard OB-71689 wrote there has no effect.

- `sections.health_report` gains `freshness` = {`latest_report_date`,
  `age_days`, `stale`, `label`}. `stale` is true when the latest report is
  more than 3 days older than the asked date, when the 14 days before it
  hold no report, or when the fetch failed.
- Still one governed call: it now asks for the 14 days before the date
  through the date instead of the one day. `data` keeps its shape, the
  asked day's reports only, and a failed fetch keeps its `error`.
- `get_personal_context` and `get_range_timeline` have no health section,
  so they are unchanged.

## 2026-12-22 — API parity pass RP-118: discovery to ship (OB-71677..OB-71683)

Umbrella entry for the full Dec 2026 parity arc; the seven per-item
entries below this one carry each item's diff, and the long-form
record is docs/narrative/2026-12-22-api-parity.md.

Trigger: on 2026-12-22 the operator asked for a fresh look at the
Looki API to see what could update the MCP. Discovery (track RP-118,
looki-mcp-api-parity-2026-12) probed ~110 live requests from Furnace
and read the redesigned platform documentation (api-reference sha256
prefix c4e2d875d39c8838, CLI 48e8955f9cb54e8c, skill
4e7add06a36b8b8a; upstream CLI 0.7.0 2026-12-09, plugin 1.0.6 /
skills 1.1.0 2026-12-11). Six findings: (1) GET /chat/history renamed
its filter since -> start_time, with since silently ignored (a
filtered call returned items back to 2026-11-21) and limit >100
hard-422ing while the tool allowed 200; (2) /realtime/latest-event
deprecated, its own suggested replacement /agents/events/latest
404ing on every probed base, canonical replacement GET
/events/latest per platform docs and CLI; (3) documented dual modes
on /moments (range mode) and /journals (flat mode), both
cursor-verified live, with every journal tool resting on the
undocumented legacy bucket mode; (4) new journal type MOMENT_TEXT
(9 live types; downstream measured 121 entries 2026-11-19..
2026-12-21, ~3.7/day, no title/media/moment link); (5) docs-vs-live
discrepancies recorded with both sides kept (summaries type=moment
live but undocumented; health-reports silently truncating to the
first 30 inclusive days against the documented 29-days-after-start
cap; latest health report 2026-12-15 on 2026-12-22 is upstream
generation lag, not a defect); (6) hosted MCP still an OAuth wall
(401, read scope only) and no OpenAPI JSON anywhere; rejected
candidates are listed by name in official_parity_api_findings.md.

Ship: seven items, all closed verified in one evening run (runner
muse:projectworker:20261223-0305-daeb). OB-71677 PR #49 a6f28bb
(chat start_time, limit 100); OB-71678 PR #50 f48c496
(/events/latest); OB-71679 PR #51 0f4d0d6 (journals flat mode, 16
files); OB-71680 PR #52 d083ff8 plus fix PR #53 50b5884
(get_moments_in_range and search cursor; the live smoke caught that
page/page_size cannot combine with limit/cursor upstream, fixed in
the same run); OB-71681 PR #54 65b41ef (models/findings refresh);
OB-71682 PR #55 97d5718 (probe re-baseline, 38 live requests, 0
failures, mutation checks catch bogus paths); OB-71683 PR #56
46af1cf (get_range_timeline composite).

End state: version 1.2.0, tools 33 -> 35 (get_moments_in_range,
get_range_timeline), deployed git_commit
46af1cf138d8e1fe40891c8d1979183f055acba9, offline gate 29/29
suites. Still open, named in the narrative: the event-present shape
of /events/latest is unverified (no event in any probe window), and
MOMENT_TEXT downstream semantics sit in RP-119 as a separate
decision.

Full story: docs/narrative/2026-12-22-api-parity.md

## 2026-12-22 — Range timeline composite over moments, journals and daily summaries (OB-71683)

New composite get_range_timeline(start_date, end_date, mode) closes
RP-118: one call returns, per day over a range capped at 14 days, the
daily summary (type=daily, in full), the day's moments (range mode,
paginated once for the whole range) and the day's journal entries
(flat mode, paginated once), grouped client-side into labeled sections
in the insight envelope. The envelope meta reports the governed
calls_used count and capped="budget" when a source's 6-page budget
runs out; exhausted sources are labelled partial per section, never
silently truncated, and a failing source carries its own error per
day instead of failing the call. mode='index' (default) returns
id/title/time spines for moments and journals; 'summary' returns the
full shaped records. Tool count 34 -> 35.

Full story: docs/narrative/2026-12-22-range-timeline.md

## 2026-12-22 — Contract probe re-baselined for the Dec 2026 surface (OB-71682)

scripts/api_contract_probe.py catches up with RP-118: the skill
source moves from the dead web.looki.ai URL to the looki-ai/looki-skills
GitHub repo (baseline sha256 prefix 4e7add06a36b8b8a) and the platform
api-reference page hash (c4e2d875d39c8838) is recorded as a second
warn-only drift signal. The known-path matrix probes /events/latest
instead of the deprecated /realtime/latest-event, whose deprecation
detail marker is asserted at warn level (HTTP 400 code 105 counts as
the retired state). New live checks cover /moments range mode and
/journals flat mode page shapes with cursor round-trips, /chat/history
start_time filtering and the limit=101 -> 422 cap, and /moments/search
next_cursor presence plus the page/page_size vs limit/cursor
combination rule (HTTP 400 code 100). MOMENT_TEXT joins
KNOWN_JOURNAL_TYPES. Live probe exits 0 (38 requests); mutation checks
on scratch copies fail loudly as required.

Full story: docs/narrative/2026-12-22-probe-rebaseline.md

## 2026-12-22 — Models and parity findings refresh for Dec 2026 drift (OB-71681)

Documentation-only refresh (no runtime files changed): models.py gains
a 2026-12-22 verification layer naming the new journal type
MOMENT_TEXT (the observed flat-100 type set is 9 types, recorded as
JOURNAL_TYPES_OBSERVED_FLAT_2026_12_22, with the downstream measured
MOMENT_TEXT shape from RP-119), the flat journal key set (content,
created_at, date, description, id, media_items, recorded_at, title,
type, tz; no start_date/bucket fields), the summaries moment-enum
docs-vs-live discrepancy (platform docs list only daily/weekly/chat;
live accepts moment as a fourth value), and the health-reports cap
wording (docs: end_date capped at 29 days after start_date; live:
silent truncation to the first 30 inclusive days), plus the upstream
generation-lag note (latest report 2026-12-15 on 2026-12-22).
official_parity_api_findings.md gains a Dec 2026 section recording
the dual-mode journals/moments surface, /events/latest, chat
start_time, the new doc/skill sha256 prefixes (api-reference
c4e2d875d39c8838, cli 48e8955f9cb54e8c, skill 4e7add06a36b8b8a), and
upstream versions CLI 0.7.0, plugin 1.0.6, skills 1.1.0.

Full story: docs/narrative/2026-12-22-models-findings-refresh.md

## 2026-12-22 — Moments range mode and search cursor paging (OB-71680)

GET /moments has a documented paginated range mode
(start_date / end_date / limit / cursor / sort -> {items, has_more,
next_cursor}, cursor round-trip verified live Dec 22, 2026) that no
tool exposed: get_moments_by_date uses the legacy on_date bare-list
mode, so multi-day reads spent one governed call per day. The new
get_moments_in_range tool wraps the range mode (limit validated
1-100, sort asc|desc, cursor passed through when provided) and
returns the upstream page shape through the usual moment
normalization. search_moments gains an optional cursor argument:
GET /moments/search also returns next_cursor now (cursor page 2
matches page=2 ids, verified live), and when cursor is provided it
is sent upstream and wins over page, with page/page_size unchanged
otherwise. The two upstream styles are mutually exclusive (a first
deploy sent page_size alongside cursor and upstream returned HTTP
400 "page/page_size cannot be combined with limit/cursor"), so
cursor mode sends the page_size value as `limit`. models.py documents both live /moments modes
(MomentsRangeResponse) and the search next_cursor. Tool count
33 -> 34; covered by the new scripts/test_moments_range.py.

Full story: docs/narrative/2026-12-22-moments-range.md

## 2026-12-22 — Journal tools migrate to the documented flat mode of GET /journals (OB-71679)

Every journal consumer (get_journals, get_journals_by_date,
get_todays_journal, get_recent_journals, search_journals,
backfill_journals, capture/backfill media sweeps, get_highlights, and
the insight walk_journals used by commitment_harvester and
the_unwritten) read the feed through the undocumented legacy bucket
mode (max_days / cursor_date / sort_order -> day buckets +
next_cursor_id). They now use the documented flat mode
(start_date / end_date / limit / cursor / sort -> flat entries +
opaque next_cursor, verified live Dec 22, 2026). Public tool
arguments and output shapes are preserved: day-grouping is regrouped
client-side without splitting a day, and the date cursors
(next_cursor_id / next_cursor_date / highlights cursor_id) are
derived from the flat pages as the first not-yet-returned date.
_journals_for_date queries its exact date instead of scanning 186
feed days. models.py documents both modes with the flat mode
canonical. Covered by the migrated fixtures in test_journals_by_date,
test_journals_helpers, test_journals_sort_order, test_highlights,
test_scan, test_commitment_harvester, and test_the_unwritten.

Full story: docs/narrative/2026-12-22-journals-flat-mode.md

## 2026-12-22 — Realtime tools migrate to GET /events/latest (OB-71678)

The deprecated `GET /realtime/latest-event` (still 200 on 2026-12-22,
but its detail now says deprecated) is replaced by the canonical
`GET /events/latest` documented in the platform API reference and CLI
(`looki event latest`), verified live 200 code 0 on 2026-12-22. The
deprecation message's suggested `GET /agents/events/latest` returns
404 on every probed base and is not used. Both `get_realtime_event`
and `describe_realtime_event` now call `/events/latest` with no
fallback to the old path. The probe window had no event (data null),
so the event-present shape is unverified: tools still return the raw
payload unmodified, `_extract_image_url` tolerates the legacy keys
plus any new nesting via recursive search for the same keys, and
`describe_realtime_event` still renders its envelope when no event
exists. Covered by `scripts/test_realtime_describe.py` (wire path for
both tools, raw passthrough, data-null envelope, legacy and nested
image extraction).

Full story: docs/narrative/2026-12-22-realtime-events-latest.md

## 2026-12-22 — get_chat_history sends start_time and caps limit at 100 (OB-71677)

Upstream renamed the chat-history filter from `since` to `start_time`:
sending `since` was silently ignored (a 2026-12-21 filter returned
messages back to 2026-11-21), while `start_time` returned only the 5
messages on/after that date in the Dec 22, 2026 live probe. The tool's
public argument stays `since` for backward compatibility and is now sent
upstream as `start_time`, documented in the tool docstring and in
`ChatHistoryResponse`. Upstream also caps `limit` at 100 (101 and 200
returned HTTP 422, envelope code 100), so `_MAX_LIMIT` drops from 200 to
100 and limit 101 now fails with the tool's own validation error instead
of an upstream 422. Cursor passthrough and the response shape are
unchanged. Covered by `scripts/test_chat_history.py` (wire param name,
no `since` on the wire, limit 100 accepted, 101 rejected locally).

Full story: docs/narrative/2026-12-22-chat-history-start-time.md

## 2026-11-16 — commitment_harvester reads current journal headings (OB-70149)

`commitment_harvester` now finds the follow-up sections Looki writes
today: `### Suggestions for Today` in YESTERDAY_RECAP and `### Action
items` / `### Follow-ups` in audio summaries, where a markdown section
runs to the next heading even when its bullets are blank-line separated
(the old rule stopped at the first blank and dropped later items). An
entry with no follow-up section now contributes only explicit `TODO:`
lines (a `TODO` line needs a colon, bare or as a bullet); its other
bullets are narration, counted in `unsectioned_line_count` (entries with no
recognised section only) and listed by entry in `unparsed_entry_ids`, never
returned as commitments. The scan is single-pass and never takes a list
item for a heading, so no line is counted twice. `commitment_count` and `total` are both
the number of items returned; the old `total` (every journal entry the
feed returned) is now `entries_scanned`. Each item carries `source`
(`section` or `todo_line`). Item text is still never truncated. The
four Insight suites (`test_commitment_harvester`, `test_journal_mine`,
`test_places_of_my_life`, `test_the_unwritten`) were never in the offline
gate; they are now, so a harvester regression blocks a deploy.

Full story: docs/narrative/2026-11-16-commitment-harvester-current-headings.md

## 2026-11-16 — /health reports commit and deploy time (OB-69923)

`/health` returned only `{status, server, version, tools}` and the version
`1.1.0` was hardcoded in three places. The version now has one source:
`pyproject.toml`, read at startup (installed package metadata is only a
fallback when the file is absent; there is no version literal in code). It is
bumped to 1.2.0 for the journals, composite, parity and Insight work merged
since 1.1.0. `tools` is the live registered count (33). `/health` also returns
`git_commit` (`LOOKI_MCP_COMMIT`, else `.deployed-sha` written by
`scripts/deploy.sh`, else `unknown`) and `deployed_at` (UTC mtime of
`.deployed-sha`, reported only when the commit came from that file, else
`unknown`), matching looki-mcp-worker. The stamp is read per request, so a
redeploy shows without a restart, and `scripts/deploy.sh` now writes it
atomically. The Dockerfile copies `pyproject.toml` so containers report the
same version. Covered by `scripts/test_health_endpoint.py`.

## 2026-11-15 — Insight tools live-verified; harvester fallback flagged (OB-69927)

Closeout for RP-117. The three resurrected Insight tools are live at
`4c62eca` (`/health` reports `tools=33`) and each was smoke-called
against the operator's account on 2026-11-15: `places_of_my_life`
(3 of 4 distinct places), `the_unwritten` (empty: every moment in a
two-day window falls on a date with an event-level entry) and
`commitment_harvester` (18 items from 2 entries). Every harvester item
came through the unparsed fallback, so on current journal formats it
returns whole entries rather than commitments; filed as a follow-up.
The local-looki Muse skill still describes 24 tools and needs its own
refresh. README and the tool table were already updated in #43.

Full story: docs/narrative/2026-11-15-insight-tools-resurrection.md

## 2026-11-12 — Dependency discipline: lockfile, upper bounds, checkout venv repaired (OB-69924)

Deploys no longer float on the day's pip resolve. `requirements.txt` and
`pyproject.toml` now carry upper bounds on every direct dependency —
`fastmcp>=4.1.6,<5`, `httpx>=0.27.0,<1`, `python-dotenv>=1.0.0,<2`,
`langfuse>=4.0.0,<5`, `boto3>=1.34.0,<2` — with the `langfuse` floor raised
to the major production actually runs (4.x) and the `fastmcp` floor bumped
past the 4.1.0 patch pile-up. `requirements.lock` pins the full resolution
(`uv pip compile requirements.txt --python-version 3.12 -o requirements.lock`;
fastmcp 4.1.8, currently the latest stable 4.1.x, langfuse 4.18.0), and
`scripts/deploy.sh` installs from the lock when present, falling back to
`requirements.txt` otherwise; the OB-65573 import-check gate is untouched.
`scripts/test_deploy.sh` now covers the lock-install path. The repo checkout
venv (`~/projects/looki-mcp/.venv`), which had drifted to fastmcp 3.2.4 /
mcp 1.27.0 against the declared `fastmcp>=4.1.0,<5`, was rebuilt from the
lock; tests run under the lock-resolved venv (offline suites:
`scripts/test_*.py` excluding live `test_all_tools.py`). Regenerate the lock
in the same commit as any bound change.

## 2026-11-12 — Insight composite tools resurrected (OB-69926, RP-117)

The three Insight composites built in RP-57 and archived unmerged
(`archive/feat-insight-tools-pr2`, tip `f2f6b8e`) are ported file by file
onto current main: `commitment_harvester`, `the_unwritten`,
`places_of_my_life`, plus the `insight/journal_mine.py` extractor. They
return the `{data, narrative, meta}` envelope; `narrative` is filled only
when an LLM provider is configured and is null otherwise.

Reconciled with what changed since July: `the_unwritten` reads journals
from the paged `GET /journals` feed via `insight.scan.walk_journals`
instead of the retired `GET /journals/by_date`; `places_of_my_life` uses
main's `insight.geo` (JSON address strings collapse to a locality label)
and drops the archived no-op `deep` flag; moment `audio_summary` goes
through the shared `audio_summary` normalizer. No content is truncated:
mined commitment text, moment descriptions, and audio summaries are
returned in full. The harvester mines `YESTERDAY_RECAP`, `AUDIO_SUMMARY`
and `MANUAL_AUDIO_SUMMARY` (text types per the 2026-11-09 contract);
`the_unwritten` counts a day as written only for event-level entries
(`DIARY`, audio summaries, `STORYBOARD`), not media-only types. The
archived memory registrar is renamed `register_insight_memory_tools` to
avoid colliding with `tools/memory.py`. Tool count 30 → 33.

## 2026-11-12 — Docker healthchecks follow LOOKI_PORT (OB-69929)

The Docker route's healthchecks hardcoded `localhost:3456` while the
server listens on `LOOKI_PORT` (default 3456), so a custom-port deploy
(e.g. `LOOKI_PORT=7861`, the production port) could never report
healthy. The Dockerfile healthcheck now reads `LOOKI_PORT` from the
container environment at runtime (default 3456) and the compose
healthcheck interpolates `${LOOKI_PORT:-3456}`. `EXPOSE 3456` stays as
documentation of the default. The Dockerfile install step is unchanged
pending OB-69924's dependency lock (TODO comment added). Production's
systemd path is untouched.

## 2026-11-11 — Ship: the Platform-docs narrative (docs-only)

Narrative-only, written as the ship step of the 2026-11-11
platform-docs arc. The code-side change of that arc (the media URL
expiry correction) landed the same evening under the entry below
(PR #34, squash-merged `b00eb05`, deployed and live-verified); what
it did not leave behind was the long-form record, and this entry's
companion doc supplies it:
[platform docs and the ten-minute URL](docs/narrative/2026-11-11-platform-docs-and-the-ten-minute-url.md).

The narrative covers the parts the correction's entry could not:
the inventory of the vendor's new platform.looki.ai site (Agents,
CLI Reference with its 21 commands, and an OpenAPI 3.1.0 API
Reference listing the same 14 endpoints this server already
serves), the parity verdict (no new surface, two detail
discrepancies), and both discrepancy settlements in full — summary
type `moment` still live against the docs' omission (200/code 0 in
two windows; the API's 422 enum quoted verbatim), and the media
URL expiry probed per surface by decoding fresh `x-looki-token`
JWTs (exp-iat = 600s on moment covers, moment files, and journal
media alike), against a recorded history in which that number had
already moved once (10 minutes in June/July 2026, ~1 hour observed
2026-11-09). It records the rejected dispositions (a backlog
filing instead of the direct fix; a contract-probe re-baseline
against the published spec, deferred until the spec and the live
API diverge again, with a JWT-ttl assertion named as the addition
that re-baseline should carry) and the standing lesson: observed
constants get verification dates, because an undated expiry claim
is a small lie on a timer.

No runtime code changes, nothing redeploys, and the running
service is untouched; it already carries the arc's code at
`b00eb05`, verified by tool list (30) and the corrected
`get_moment_files` description read live after deploy.

## 2026-11-11 — Media URL expiry corrected: 10 minutes, not 1 hour (docs)

Live re-probe on 2026-11-11 (prompted by the new platform.looki.ai API
Reference, which states 10 minutes) decoded the `x-looki-token` JWTs on
fresh URLs from three surfaces — moment covers, moment files, and journal
media, all on `user-file.looki.ai`: exp-iat = 600s in every case. The
~1 hour expiry observed on 2026-11-09 and recorded in the
`get_moment_files` tool description, `models.py` (FileModel and
JournalMediaFile), and `journals_api_findings.md` is superseded; all four
live claims now state ~10 minutes with the verification date. No code
behavior changes; the correction matters because consumers handed a
moment file URL have 10 minutes, not an hour, to fetch or capture it.
The same probe confirmed summary type `moment` is still live (the
Platform docs omit it; the API's 422 enum still lists
'daily', 'weekly', 'chat' or 'moment').

## 2026-11-10 — RP-116 narrative: the official-parity record (docs-only)

Narrative-only, written as the ship step of track RP-116. The six
parity tools themselves landed on 2026-11-09 under the entries below
(OB-69894 through OB-69900, PRs #26-#32, deployed at `1e0d4dc`); what
they did not leave behind at close was the long-form record, and this
entry's companion doc supplies it:
[official parity RP-116](docs/narrative/2026-11-10-official-parity-rp116.md).

The narrative covers the parts the per-tool entries could not: the
official stack inventory (two public repos under `looki-ai`, the
hosted OAuth MCP, the npm CLI), the OAuth wall in front of the
hosted server's unpublished tool list, and why the enumeration is
an open item rather than a blocker. It records the discovery rule
the pack bought with a miss (the 2026-11-09 morning probe's
speculative path list skipped four endpoints whose names it did not
guess; the official CLI command table is now the probe's candidate
generator of record, ahead of speculation), the four verified
endpoint contracts including the 7-day summaries rejection and the
silent 30-day health truncation, and the three rejected options
(hosted-OAuth migration, CLI as a runtime dependency, waiting on
the enumeration) with their reasons.

It also corrects the pack brief's arithmetic in the record: six
tools were added to a 24-tool server, and the deployed count is 30.
The upstream watch enrollment (nightly digest: the `looki-ai` org
plus both repos; the npm-only CLI named as the known watch gap)
closes the doc. No runtime code changes, nothing redeploys, and the
running service is untouched; it already carries the pack's code at
`1e0d4dc`, verified by tool list (30) and a live weekly-summaries
call. The downstream half of RP-116, the Nexus ingest and medallion
walk over these same four record types, is recorded in the nexus
repo at `docs/narrative/2026-11-10-looki-ingest-medallion-rp116.md`.

## 2026-11-09 — Contract probe re-baselined to the official-parity contract (OB-69900, RP-116)

scripts/api_contract_probe.py gains live checks for the four RP-116
endpoints (/memory/overview, /summaries, /health-reports, /chat/history)
asserting envelope code 0 and the verified key sets (field names only),
negative assertions for the false routes (/moments/dates and
/journals/dates as 422 path-param captures; /summary, /health, /chat,
/memory as 404), and the /summaries param-trap assertions (missing type
422; date= -> 400 code 100). The header records the candidate-generation
rule: future probe candidates come from the official CLI command table
first, speculative names second. Probe exits 0 against the live API.

## 2026-11-09 — Contract docs refreshed to the official-parity state (OB-69899, RP-116)

Docs-only. models.py re-stamped with the 2026-11-09 evening
official-parity pass and an endpoint summary for the four RP-116
endpoints plus the false routes. New official_parity_api_findings.md
records the full discovery: the four endpoints with their traps and
range contracts (summaries 7-day rejection, health-reports silent
30-day truncation), the false routes (/moments/dates, /journals/dates
422 path-param captures; singular variants 404), the official stack
inventory (looki-ai/looki-plugin + looki-ai/looki-skills, hosted OAuth
MCP at open.looki.ai/mcp, @looki-ai/cli v0.6.1) marked as upstream
context rather than dependencies, and the probe candidate-generation
rule (official CLI command table first). No service restart.

## 2026-11-09 — Composite context tools (OB-69898, RP-116)

New module looki_mcp/tools/composites.py with two composites over the
RP-116 record tools. `get_day_context(date)` returns one date as labeled
sections (moments index-level, daily summary, health report, journals in
summary mode via the bounded feed scan). `get_personal_context()` returns
the memory overview plus the most recent daily summary (7-day window)
and weekly summary (28-day window). Every section is labeled with its
source record type, a failing ingredient surfaces as that section's
`error` without failing the call, and section content is in full.
Tool count 28 → 30.

## 2026-11-09 — Chat history tool (OB-69897, RP-116)

New tool `get_chat_history(limit, since, cursor)` over `GET /chat/history`.
Returns one page of the user's conversations with the Looki assistant —
items {role, text, created_at} in full — with `has_more` and the opaque
`next_cursor` passed through for the next call; pagination is never
fabricated and history is never auto-dumped. Default limit 50 (matches
the official CLI examples). models.py documents the shape as
ChatHistoryResponse. Tool count 27 → 28.

## 2026-11-09 — Health reports tool (OB-69896, RP-116)

New tool `get_health_reports(start_date, end_date)` over
`GET /health-reports`. Items are {date, tz, report_data} with report_data
(summary, calorie, daily_metrics, dietary_review, events, time_range)
returned in full. Verified live: wide ranges are silently truncated
upstream to the first 30 days of the range, so longer ranges are paged
as adjacent non-overlapping 30-day windows and merged. models.py
documents the shape as HealthReportsResponse. Tool count 26 → 27.

## 2026-11-09 — Life summaries tool (OB-69895, RP-116)

New tool `get_summaries(start_date, end_date, type)` over `GET /summaries`,
with type in daily | weekly | chat | moment (lowercase, validated
client-side). Summaries are a distinct record type from journals. Verified
live range contract: spans over 7 days are rejected for the daily-type
records (HTTP 400, code 100), so longer ranges are paged as adjacent
non-overlapping 7-day windows and merged; the required params are exactly
`start_date`/`end_date`. Items return in full. models.py documents the
shape as SummariesResponse. Tool count 25 → 26.

## 2026-11-09 — Memory overview tool (OB-69894, RP-116)

New tool `get_memory_overview` over `GET /memory/overview`, an endpoint on
the API-key surface that the official Looki stack (looki-ai/looki-plugin,
looki-personal-memory skill) documents but this server never wrapped. It
returns the consolidated personal-context record — `summaries` sections
identity, lifestyle, traits, interests, relationships,
current_experiences, looki_preferences, plus `updated_at` — in full.
models.py documents the shape as MemoryOverviewResponse. Tool count 24 → 25.

## 2026-11-09 — By-date journal lookup canonicalizes unpadded dates (OB-69852)

`get_journals_by_date` now canonicalizes its `date` argument via the new
`normalize_date` helper: `strptime` accepts unpadded month/day ("2026-11-9"),
and the feed scan compares canonical 10-character ISO strings, so the raw
value silently matched nothing and returned a false-empty result. Unpadded
input now returns the same entries as the canonical form; invalid dates keep
the explicit format error. The bounded feed scan also stops when upstream
repeats a non-advancing cursor instead of refetching the same page until the
page cap. Tests cover advancing `cursor_date` pages, the stuck cursor, date
normalization, and the tool-level by-date/today behavior offline.

## 2026-11-09 — Moment file pagination follows the live cursor contract (OB-69849)

`walk_files` now sends the upstream `cursor` request parameter and reads the
`next_cursor` response key. Synthetic pagination tests prove page advancement,
the no-more-pages stop, and the call budget; the journals date cursor remains
unchanged. See [the implementation narrative](docs/narrative/2026-11-09-ob-69849-moment-file-pagination.md).

## 2026-11-09 — Keep bounded journal scans honest on a stuck date cursor (OB-69858)

Arbitrary-date journal scans now report `scan_capped=true` when Looki repeats
the same cursor, or returns no cursor while `has_more` is still true, before
the requested date is reached. Such a stalled scan is no longer reported as an
authoritative empty day. `normalize_date` is unchanged.

## 2026-11-09 — Send moment-file pagination cursor under the live API key (OB-69857)

`get_moment_files` continues accepting its existing `cursor_id` input for
backward compatibility, while forwarding that value to Looki as the `cursor`
query parameter. An offline regression script checks the request path and
ensures `cursor_id` is never sent on the wire.

## 2026-11-09 — Looki content is never truncated (operator rule)

Per Nic's direct order, every content truncation in the moment and journal
tools is removed. `audio_summary` normalization no longer bounds text (was
600 chars), topics (was 20), or topic strings (was 200) in summary mode;
journal `summary` shaping returns entry content in full instead of capping
at 600 chars; highlights return full journal content. The `truncated` /
`content_truncated` flags remain in the output shapes, always False, for
consumer compatibility. `index` mode (spine, no content) is unchanged, and
search still returns a labeled `snippet` excerpt alongside the full entry.

## 2026-11-09 — Surface Looki moment audio summaries (OB-69845)

Moment tools now normalize Looki's prose and JSON-string `audio_summary` values
to `{text, topics, truncated}`. List, search, calendar, and today responses use
a bounded summary (600 text characters, at most 20 topics and 200 characters
per topic string); full detail tools keep complete values. The Nexus ingest
assessment found the field in 193 of 3,947 raw moment payloads and absent from
all 3,947 silver payloads; the linked follow-up tracks that projection gap.

## 2026-11-09 — Journal date tools use the paged feed (OB-69844)

Looki retired `GET /journals/by_date` and now returns the standard deprecation
envelope. `get_journals_by_date` and `get_todays_journal` now scan the governed
`GET /journals` date cursor, select the requested calendar date, and stop after
six pages (186 feed days). The responses report scan pages and whether the
window was capped; the existing tool names, arguments, timezone behavior, and
entry shaping remain intact. Recorded-payload tests cover a present date, an
absent date, a match on the second page, and the scan cap.

## 2026-11-09 — Contract docs refreshed to the November contract (OB-69846)

`looki_mcp/models.py` and the findings record now state the contract as
verified on 2026-11-09 (RP-115): `GET /journals/by_date` recorded as retired
(HTTP 400, code 105) rather than removed, `audio_summary` documented in the
normalized `{text, topics, truncated}` shape OB-69845 landed, the moment-files
pagination key renamed to `next_cursor`, the presigned host renamed to
`user-file.looki.ai`, `search_context` characterised as a comma-separated
keyword string, the `/moments/{id}` non-UUID 422 trap recorded, and the
upstream agent skill document recorded as dead (404). A stale findings note
that still called OB-69844 pending was corrected. PR #15, squash merge
`d1b6f5ac09bb71876500ca1b513ef6443d78769c`. Docs-only, no deploy.

Full story: `docs/narrative/2026-11-09-api-contract-parity-rp115.md`

## 2026-11-09 — Probe harness re-baselined to the November contract (OB-69847)

`scripts/api_contract_probe.py` now asserts the 2026-11-09 contract:
`/journals/by_date` removed from the success paths and asserted retired
(HTTP 400, code 105) alongside `/for_you/items`, `audio_summary` and
`search_context` shape checks added on a recent-day sample, and the
moment-files pagination expectation updated to `next_cursor`. The upstream
skill document now 404s and previously hard-failed the probe before any live
check ran, so a failed skill fetch now warns and lets the live contract
decide. Validated both ways: exit 0 against the live API on the branch and
on merged main (16 serial paced requests, all sections OK), and a
deliberately flipped expectation exited 1 on both retired paths before
being reverted. PR #18, squash merge
`42ca23fbfce3a2d5588ca7d6a2f70d612b93fa40`. Script-only, no deploy. With
this entry and the OB-69846 entry above, the RP-115 arc is now fully
documented.

Full story: `docs/narrative/2026-11-09-api-contract-parity-rp115.md`

## 2026-11-08 — Startup verification via /me (OB-69561)

Looki retired the `open.looki.ai/api/v1/verify` helper endpoint: it now
returns 404 for every caller, so `load_and_validate_config` treated a
healthy base URL and key as rejected and the server crash-looped on
startup (466 restarts on the Furnace deployment). The verifier now checks
the real API instead: `GET {LOOKI_BASE_URL}/me` with the `X-API-Key`
header, the same call the client makes, accepting the standard success
envelope (`code` 0). Verified live: `/me` returns 200 with the account
profile while `/verify` 404s.

## 2026-10-31 — OB-68522 Phase 6: root-path alias for the MCP endpoint

New `RootMcpAliasMiddleware` (looki_mcp/middleware.py), registered
first in the ASGI stack in main.py: it rewrites the exact root path
"/" to "/mcp" before routing. The consolidated AS declares two
resources for looki-mcp (root and /mcp alias) and the gateway's RS
migration dispatches each audience to its own path; FastMCP serves
the protocol only at /mcp, so root-audience requests previously
passed the origin-secret guard and then 404'd. The /mcp path itself
is untouched, the alias is not guard-exempt (aliased requests still
need the origin secret), and /health and /logo.ico keep their
existing routes and exemptions.

## 2026-10-24 — OB-68283 restart-policy drop-in matches the canonical template

`systemd/looki-mcp.service.d/restart-policy.conf` still carried the 2026-08
policy: `StartLimitBurst=20`, `StartLimitIntervalSec=900`, `RestartSec=15`. The
fleet now uses the homelab canonical MCP policy
(`services/systemd/mcp-restart-policy.conf`, OB-65593): no start limit, and an
exponential backoff from 5s up to 300s. Furnace already runs that policy, so
re-running `scripts/install-systemd.sh` would have silently rolled it back to
the finite window. The unit file's own `StartLimitIntervalSec=0` already matches
and is unchanged. No live change and no restart. Sibling of twilio-mcp's
OB-65595 slice.

## 2026-10-16 — Looki API parity (RP-80): the `/for_you` retirement

The October parity audit found the inverse of July's RP-57 drift: the
endpoints did not move, one of them **ceased to exist**. Looki retired
`GET /for_you/items`, breaking `get_highlights`, its only consumer, while
Looki's own agent skill doc stayed byte-identical to the July baseline and
still documents the endpoint as live. Filed as ProjectManager track
**RP-80** (`looki-mcp-api-parity-2026-10`), run-pack
`rp-2026-10-16-looki-api-parity`, three OBs **65516–65518**, all closed.

**Discovery.** All 24 tools audited against the live API
(`https://open.looki.ai/api/v1`, ~50 serial probes from furnace, inside the
60 req/min budget). Skill doc sha256
`4c5c991cb1165b910c6cd4d95ff20d4dc1f717678233a6a27a9d30421387f939` —
unchanged since 2026-07-18; no OpenAPI surface (probed paths 404).
`/for_you/items` returns HTTP 400, envelope code 105: "This endpoint is
deprecated. Please use GET /journals instead." Also found: moment payloads
gained `search_context`; journal types expanded (`DAILY_HEALTH_REPORT`,
`DAILY_VLOG`, `MANUAL_AUDIO_SUMMARY`, `PLOG`; `DAILY_VLOG` migrated from a
for_you type to a journal type); new error codes 105 (deprecated endpoint)
and 106 (missing auth token); journal `content` key present on text types,
omitted on media types; `/journals` `type`/`group` params silently ignored
upstream.

**P0 fix (OB-65516).** `get_highlights` re-implemented as a client-side
composite over `GET /journals` (detail in the entry below). PR #5, squash
merge `cf79a8cd1864178c6553d6997dbd7097c3e9e7b0`; deployed via
`scripts/deploy.sh` (`.deployed-sha` = `cf79a8c`, health ok). Live smoke:
limit 5 returned 5 items (`COMIC_PAGE` ×3, `DAILY_VLOG` ×2, 2026-10-15/14/13),
source `"journals"`, `scanned_entries` 250, `has_more` true, no deprecation
error. Offline suite 14 of 15 PASS (`test_all_tools.py` skipped, live
harness).

**P1 docs (OB-65517).** `looki_mcp/models.py` + `journals_api_findings.md`
refreshed to the October 2026 contract, re-stamped "verified 2026-10-16":
retirement recorded (400/code 105), `search_context`, four new journal
types, error codes 100/105/106, content/thumbnail omission nuances,
observed `/me` key set. PR #6, squash merge
`b2b3d51796eeb0bc3e0d95a0fddeab22dc8419c1`. Docs-only, no deploy.

**P1 harness (OB-65518).** `scripts/api_contract_probe.py` re-baselined:
`/for_you/items` out of `KNOWN_PATHS` success expectations and now asserted
retired (400/code 105), so a revival trips the harness; error-code
vocabulary pinned (100/105/106); `search_context` shape check added;
journal vocabulary refreshed, unknown future types warn rather than fail.
Validated both ways: green run exit 0 (15 requests in 18.1s, serial paced;
all 8 known paths envelope 0; no-key `/me` code 106; `sort_order=ASC` code
100), flipped-expectation run exit 1 naming the mismatch. PR #7, squash
merge `43f0a003475fe043a959805bc7825b528ea39bba`. Script-only, no deploy.

**State at close.** All 24 tools healthy against the live contract; the one
user-visible break fixed and deployed; deployed service remains at
`cf79a8c` (the arc's only code change — the docs and probe merges do not
redeploy). **Pending:** upstream's skill doc still documents the retired
endpoint; that lag is Looki's, recorded here and in the contract docs, and
the probe's skill-hash baseline will show when upstream next revises it.

Full story: `docs/narrative/2026-10-16-api-contract-parity-rp80.md`

## 2026-10-16 — get_highlights re-implemented as a journals composite (OB-65516)

Looki retired `GET /for_you/items` (HTTP 400, envelope code 105), so
`get_highlights` now derives highlights client-side from `GET /journals`:
it scans journal pages through `client.governed_get` (bounded at 6 pages /
93 days), filters to the journal types `DAILY_VLOG`, `COMIC_PAGE`, and
`PLOG` (a module-level constant; the mapping is inferred from the observed
October 2026 journal vocabulary, not upstream docs), and returns them
newest first in the previous envelope shape. The retired endpoint's
group/order validators and the `scripts/test_highlights_group.py` coverage
were removed; `scripts/test_highlights.py` covers the type filter, limit,
ordering, date windows, dedupe, and envelope shape with recorded-shape
journal fixtures.

## 2026-08-27 — Git-in-place production deploy path (OB-57276)

Added `scripts/deploy.sh` for the Python service checkout: fetch and detach at
an explicit ref, refuse local changes, install requirements through the
existing venv, persist mode `750`, restart `looki-mcp.service`, and require the
real `/health` JSON contract before stamping `.deployed-sha`. A hermetic shell
test exercises the complete deployment sequence with fake systemd and HTTP.

## 2026-08-09 — systemd unit adoption, repo:=deployed (OB-53769)

Adopted the deployed `/etc/systemd/system/looki-mcp.service` and
`looki-mcp.service.d/restart-policy.conf` (OB-53766 widened restart envelope:
`Restart=always`, `RestartSec=15`, `StartLimitBurst=20` over 15min) into git,
byte-for-byte from the live files (empty diffs at adoption time — provable
no-op, no service touched). This OVERWRITES the stale repo unit: the deployed
reality (`User=niclydon`, `/services/looki-mcp`) wins; the old `/opt/looki-mcp`
+ `looki` service-user hardening intent is retired until deliberately revived
(it also carried `StartLimitIntervalSec=0`, which predates the restart-policy
evolution). Added `scripts/install-systemd.sh` (install unit + drop-in,
daemon-reload, diff-check; no restart).

## 2026-07-18 — Open API contract parity (RP-57)

Discovered and shipped Looki Open API **contract drift** (not new endpoints).
Endpoint inventory still 12 authenticated routes; MCP already mirrored them.
Filed as ProjectManager track **RP-57** (`looki-mcp-api-contract-parity`) with
six OBs **52625–52630**, all closed `done`.

**Discovery.** Skill `web.looki.ai/agent/looki-memory/SKILL.md` (sha256 prefix
`4c5c991cb1165b91`) + live probe of ~100 paths. No OpenAPI JSON. SPA routes
(`/loom`, `/albums`, `/moments/by-cursor`, …) are private app API — 404 on Open
platform. False 422s were path-param UUID validation, not hidden routes.

**P0 fixes.** `looki_mcp/file_helpers.py` (`file_duration_ms` prefers
`metadata.duration_ms`); `extract_video_frames` wired to it; highlights
`group` ∈ `{all,vlog,other}` only; journals `sort_order` accepts ASC/DESC
aliases but wires lowercase `asc`/`desc`.

**P1–P3.** `models.py` + `journals_api_findings.md` refreshed for 2026-07 shapes
(FileModel.metadata, realtime `latest_file`, expanded journal/for_you types);
geo parses location JSON strings; `scripts/api_contract_probe.py` for skill
hash + live enum matrix.

**Ship.** Projects pack on branch then `main` merge `4f4bd2a`; prod
`/services/looki-mcp` restarted; health `tools:24`; unit + live probe green.
OBs closed via `nexus_ob_close_verified`.

**Topology cleanup.** GitHub default → **main**; deleted `master` (local +
remote); prod checkout on `main @ 4f4bd2a`; only remote branch is `main`.
Unmerged PR2 tip preserved as tags `archive/feat-insight-tools-pr2` and
`archive/fix-rp57-api-contract-parity` (not deployed — still 24 tools).

**Unblocked.** Contract-faithful tools + re-probe harness + main-only git.
**Pending.** Land PR2 insight tools from archive tag when ready; optional
RP-57 track close in Nexus.

Full story: `docs/narrative/2026-07-18-api-contract-parity-rp57.md`

## 2026-06-21 — Journals API tools + MinIO media capture (14 → 24 tools)

Added full support for the new Looki `/journals` endpoint family and durable
capture of journal media to MinIO. Tool count `14 → 22 → 24`. Not yet committed
or deployed — production (`/services/looki-mcp`, port 7861) still runs the old
14-tool code.

**Mapping.** Live-probed the endpoint, then reconciled against the official agent
skill (`web.looki.ai/agent/looki-memory/SKILL.md`). Findings: 4 endpoints
(`/journals`, `/journals/calendar`, `/journals/by_date`, `/journals/{id}`); real
params are `cursor_date` / `max_days`≤31 / `sort_order` (the moments-style
`limit`/`on_date`/`type` are silently ignored); `next_cursor_id` is a **date**;
`items` are per-day **buckets**, and one date can yield multiple buckets; **6**
entry types (not 2): `DIARY`, `YESTERDAY_RECAP`, `DIETARY`, `AUDIO_SUMMARY`,
`STORYBOARD`, `DAILY_ROUTINE`. Data is text-first + AI-generated `IMAGE` only (no
video/audio). Long-form bodies ~2–2.5k chars, ~7 entries/day → token cost is real.
Rewrote `journals_api_findings.md` from a 32-line stub into a validated mapping.

**8 journals tools** (`looki_mcp/tools/journals.py`): required mirrors
`get_journals`, `get_journals_calendar`, `get_journals_by_date`,
`get_journal_entry`; recommended composites `get_recent_journals`,
`get_todays_journal`, `backfill_journals`, `search_journals`. Shared `mode` knob
(`index`/`summary`/`full`, summary default) is the token-discipline answer;
`get_journal_entry` is always full, `backfill_journals` defaults to `index`.
Day-bucket→entry reshaping helpers TDD'd in `scripts/test_journals_helpers.py`.

**Adversarial review #1** (public surface): caught a thumbnail `temporary_url`
JWT leak in summary mode (the unit fixture's `thumbnail: None` made the leak-check
pass vacuously). Fixed `_shape_media` to be fully URL-free, strengthened the
fixture, and restricted `backfill_journals` to `index`/`summary` (no `full`).

**MinIO media capture** (operator requirement — journal image URLs are ~10-min
JWTs): new `looki_mcp/storage.py` (boto3 S3 client, optional-feature pattern,
async-safe via `asyncio.to_thread`, idempotent deterministic keys). Tools
`capture_journal_media` + `backfill_journal_media`; `get_journal_entry`
auto-captures on read (returns `{entry, media_capture}`); listing tools surface a
deterministic `minio_key`. Target: crucible MinIO (`crucible.niclydon.io:9000`),
bucket `looki-journal-media`, key `journals/<date>/<journal_id>/<idx>_source.jpg`.
`boto3>=1.34.0` added to `pyproject.toml` + `requirements.txt`; `MINIO_*` in
gitignored `.env` and documented in `.env.example`. Verified live: a 1.75 MB image
stored + `mc stat`-confirmed; backfill captured 12 images/3 days, 0 failures,
idempotent re-runs.

**Adversarial review #2** (capture layer): fixed unbounded `resp.content`
buffering → streamed download with a 50 MB cap (OOM risk on the long-lived server,
reachable on a normal read); corrected two docstring/return-shape contradictions;
capped the `backfill_journal_media` objects manifest at 250. Kept
`follow_redirects=True` (trusted URL source). Triage rejected 4 misreads (the
"ensure_bucket permanently caches failure" and "permanent capture blackout"
claims were wrong — boto3 client construction is offline and the bucket flag isn't
set on failure).

**Verification.** 3 unit-test scripts (35+ assertions) + smoke + integration +
full 24-tool live suite: 22 PASS, 2 pre-existing moments SKIP, 0 FAIL. Diff: 13
files, ~1,604 insertions.

**Unblocked / pending.** Tools are built and verified on dev (port 3456). Pending:
commit + redeploy the production 7861 service to expose the new tools in the
connected Looki MCP. Optional: `/code-review ultra` before shipping.

Full story: `docs/narrative/2026-06-21-journals-api-and-media-capture.md`

## 2026-06-21 — Shipped to production (commit/merge/push + drifted-checkout deploy)

Committed the journals work, merged to mainline, pushed, and redeployed the
production systemd service (port 7861) to the 24-tool code. Two latent repo
conditions made a routine ship a careful one.

**Commit + merge + push.** Feature branch `feat/journals-api-and-media-capture`
→ commit `87dfeb7` → `git merge --no-ff` into `main` → merge `45f963c`; local
branch deleted. Pre-commit secret grep confirmed no JWT/API-key/MinIO values in
tracked files (`.env` gitignored).

**Branch-topology surprise.** The remote's default branch is `master`
(`git ls-remote --symref origin HEAD`), but the local branch is named `main` and
tracks `origin/master`. The first `git push origin HEAD` updated a stale
`origin/main` and left the real default behind. Fixed with `git push origin
main:master` (clean fast-forward `e608fbb..45f963c`); both `origin/main` and
`origin/master` now at `45f963c`. Naming quirk left in place, flagged.

**Drifted production checkout.** `/services/looki-mcp` was on `master` at
`e051150` with a dirty tree (uncommitted edits to `server.py`, `realtime.py`,
`main.py`, `README.md`, the systemd template; untracked `video.py`/`LICENSE`) —
deployed by editing-in-place, behind the mainline. A `git pull` would have
conflicted/clobbered. Reconciled safely: full backup
(`/tmp/looki_prod_backup_predeploy.tar.gz`) + `.env` copy; `git stash -u`
(`stash@{0}: prod-drift-pre-journals-deploy-e051150`, retained); confirmed the
drift was superseded code, not prod-unique; `git merge --ff-only origin/master`
→ `45f963c`. `.env` (gitignored) preserved untouched.

**Config + deps + restart.** Appended `MINIO_*` (crucible, bucket
`looki-journal-media`) to the prod `.env`, preserving the six existing
`LOOKI_*`/`ORIGIN_*` keys; installed `boto3 1.43.34` into the prod venv;
`sudo systemctl restart looki-mcp`.

**Verified live.** `/health` → `tools:24`, `active`, `NRestarts 0`. Through the
production MCP (origin-secret header required): 24 tools listed, `get_journals`
returns data (22 entries with media), `capture_journal_media` not `disabled`
(prod loaded `MINIO_*`), captures to `looki-journal-media`, 0 failures
(`already_captured=1` — idempotent against the dev-test object). 13 objects in
bucket.

**Unblocked / pending.** The 24 tools (journals + durable media capture) are live
in the connected Looki MCP. Pending hygiene: switch prod off edit-in-place
deploys (pull commits, keep the deploy checkout clean); optionally tidy the
`origin/main` vs `origin/master` default-branch split. Recorded in project memory.

Full story: `docs/narrative/2026-06-21-shipping-and-the-drifted-checkout.md`
