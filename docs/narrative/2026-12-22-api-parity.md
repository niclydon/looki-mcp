# The API Had Moved in Six Places, and Two of Them Were Silent

*2026-12-22, looki-mcp, API parity pass RP-118*

looki-mcp had been running against a contract last verified in
November 2026 while the vendor quietly renamed a chat filter,
deprecated the realtime endpoint behind a pointer that resolves
nowhere, documented second modes for the two busiest list endpoints,
and added a journal type no tool had a name for, so the parity pass
re-probed the live surface end to end and shipped the corrections
before the silent failures became wrong answers in the record: seven
backlog items, seven pull requests plus one fix, tools 33 to 35,
version 1.2.0, all closed verified in a single evening run.

That work ran as ProjectManager track **RP-118**
(`looki-mcp-api-parity-2026-12`), backlog items OB-71677 through
OB-71683. Each item wrote its own per-item narrative beside this one,
and this document is the umbrella record: the discovery, the six
findings, the decisions that turned them into seven items rather than
one rewrite, the live smoke that caught what the offline tests could
not, and the end state. The per-item detail lives in:

- `docs/narrative/2026-12-22-chat-history-start-time.md` (OB-71677)
- `docs/narrative/2026-12-22-realtime-events-latest.md` (OB-71678)
- `docs/narrative/2026-12-22-journals-flat-mode.md` (OB-71679)
- `docs/narrative/2026-12-22-moments-range.md` (OB-71680)
- `docs/narrative/2026-12-22-models-findings-refresh.md` (OB-71681)
- `docs/narrative/2026-12-22-probe-rebaseline.md` (OB-71682)
- `docs/narrative/2026-12-22-range-timeline.md` (OB-71683)

## Where the server stood

The baseline was the RP-116 end state, one month old and already
stale. The November pass (the narrative beside this one,
`2026-11-10-official-parity-rp116.md`) had read the vendor's official
stack file by file, added six tools for the record types it
described, and left the server at 24 tools on the way to 33 after the
Insight work of RP-117. The written contract in `looki_mcp/models.py`
had been verified against the live API on 2026-10-16 and again, for
the journal family, on 2026-11-09. Version 1.2.0 was already cut.
`/health` reported the live commit and tool count, the offline gate
ran the suites that guard a deploy, and nothing in the server's own
telemetry said anything was wrong.

That is the specific hazard this pass exists for. The failures found
on December 22 were not outages. The chat endpoint answered 200
while ignoring its filter. The realtime endpoint answered 200 while
calling itself deprecated. The journal feed answered every request
through a mode the vendor has never documented, which meant its
continued existence was a courtesy, not a contract, and the vendor
had already retired two endpoints this codebase once used
(`/for_you/items` and `/journals/by_date`). A server can be green on
every internal check and wrong on every one of those, because the
checks were written against the same assumptions as the code. Only a
fresh probe of the live surface, compared against the vendor's
current documentation, separates "still working" from "working by
accident."

The auth shape is unchanged from the November record and still
decides what parity means here. The server is self-hosted FastMCP on
Furnace, loopback port 7861, deployed at `/services/looki-mcp` under
the systemd unit `looki-mcp`, authenticating to
`https://open.looki.ai/api/v1` with a static API key in the
`X-API-Key` header, resolved in process on Furnace and never
printed, moved, or committed. Parity is therefore a question about
the API-key surface: what has the vendor changed, added, or retired
on the endpoints this key can reach.

## The trigger and the discovery method

On December 22, 2026 the operator asked for a fresh look at the
Looki API to see what could update the MCP. Not a named defect, not
a broken tool: a standing instruction to go and look, on the theory
that a vendor surface this young moves faster than any single
integration's assumptions. RP-118 was filed as the discovery track,
and the downstream measured work on the new journal type was split
off as RP-119 rather than folded into this pass.

Discovery probed roughly 110 live requests from Furnace against the
operator's own account, serial and paced, and read the vendor's
redesigned platform documentation against the responses. Three
artifacts anchor the documentation side, each identified by sha256
prefix so a future reader can tell whether the page being read is
the page this pass read:

| Artifact | sha256 prefix, 2026-12-22 | November 2026 baseline |
|---|---|---|
| Platform API reference (platform.looki.ai/en/api-reference) | `c4e2d875d39c8838` | redesigned since the November pass |
| CLI documentation / package surface | `48e8955f9cb54e8c` | CLI v0.6.1, 2026-11-09 |
| `looki-personal-memory` skill | `4e7add06a36b8b8a` | `76718777b5d9` |

The upstream versions behind those hashes had also moved: the CLI
reached 0.7.0 on December 9, 2026, with config and auth refresh
commands the November record does not carry, and the plugin reached
1.0.6 with skills 1.1.0 on December 11, 2026. The skill update is
load-bearing for one finding below: the Events record type arrived
as a first-class citizen of the official surface in that release,
which is part of how the canonical realtime replacement was
identified.

The method was the one the November pass established and the probe
harness now encodes: candidate paths come first from documentation
and only second from speculative names, and a documented path is not
believed until a live request returns the documented shape. That
discipline matters in both directions. It is why the deprecation
message's own suggested replacement was probed rather than adopted,
and why the rejected-candidates list (below) is part of the record
rather than an embarrassment to omit.

## Finding one: the chat filter that silently stopped filtering

`GET /chat/history` had renamed its time filter from `since` to
`start_time`. Nothing upstream errors on the old name; the parameter
is simply ignored, which is the worst failure mode a rename can
have, because every caller keeps getting plausible data.

The probe numbers, December 22, 2026:

- With `since=2026-12-21T00:00:00-05:00`, the endpoint returned the
  same 100 messages as no filter at all, with `created_at` values
  reaching back to 2026-11-21.
- With `start_time` at the same value, it returned only the 5
  messages on or after 2026-12-21.
- The tool accepted `limit` up to 200. Upstream caps `limit` at
  100: both 101 and 200 returned HTTP 422, envelope code 100, with
  the validation location `[query, limit]` and the message "less
  than or equal to 100".

So any caller who asked for "chat since yesterday" through this
server had, for an unknown span before December 22, received up to
a month of history instead, and any caller who asked for more than
100 messages received an upstream validation error the tool could
have caught locally. Neither failure raised an alarm anywhere,
because both responses were well-formed.

## Finding two: a deprecation pointer that resolves nowhere

`GET /realtime/latest-event` still returns HTTP 200, code 0. Its
detail now reads, verbatim: "No recent events found. This endpoint
is deprecated. Please use GET /agents/events/latest instead."

The suggested replacement does not exist. `GET
/agents/events/latest` returned 404 on every probed base: the
API-key base, the `open.looki.ai` root, and under `/api/`. A
migration performed by following the vendor's own deprecation text
would have taken the realtime tools from deprecated-but-working to
simply broken, in one confident step.

The canonical replacement came from the two sources that agreed
with each other and with the live surface. The platform API
reference's Realtime section documents `GET /events/latest`, and
the CLI exposes the same path as `looki event latest`. That command
surface is recent: CLI 0.7.0 shipped December 9, 2026, and plugin
1.0.6 / skills 1.1.0 shipped December 11, 2026, with Events treated
as a first-class record type rather than a property of the realtime
endpoint. Probed live on the API-key base on December 22, `GET
/events/latest` returned HTTP 200, code 0, detail "No recent events
found", `data` null, because no event existed in the probe window.

That last fact bounds what this pass can claim. The new path is
verified to exist, to authenticate, and to answer in the documented
envelope. The event-present payload shape on the new path is
unverified, because there was no event to observe. The shipped
tools therefore invent no new shape: they return the raw payload
unmodified, and image extraction tolerates the legacy keys plus
deeper nesting of those same keys, as the OB-71678 narrative
records. When a real event lands, its shape gets verified then;
until then the record says plainly that it has not been seen.

## Finding three: the documented second modes nobody was using

The two busiest list endpoints are both dual-mode, and in both
cases this server was using the undocumented mode.

`GET /journals` answers two parameter sets. The set every journal
tool used (`max_days` / `cursor_date` / `sort_order`) returns day
buckets, `{items: [{date, journals: [...]}], has_more,
next_cursor_id}`, and appears in no vendor documentation. The
documented set (`start_date` / `end_date` / `limit` / `cursor` /
`sort`) returns flat entries, `{items, has_more, next_cursor}`,
with an opaque cursor. The probe verified the flat mode's cursor
round-trip live: page 2 returns the next entries, disjoint from
page 1, and `sort=asc` works. Flat entries carry exactly the key
set `{content, created_at, date, description, id, media_items,
recorded_at, title, type, tz}`: no `start_date`, no bucket fields.

`GET /moments` has the same shape of split. The `on_date` parameter
returns a bare list for one day, which is what every moment listing
used, so a multi-day read cost one governed call per day. The
documented range mode (`start_date` / `end_date` / `limit` /
`cursor` / `sort`) returns `{items, has_more, next_cursor}`, cursor
round-trip verified live the same way.

The stake was not elegance. Every journal consumer in the server
rested on the undocumented bucket mode: `get_journals`,
`get_journals_by_date`, `get_todays_journal`,
`get_recent_journals`, `search_journals`, `backfill_journals`, the
capture and backfill media sweeps, `get_highlights`, and the
insight layer's `walk_journals`, which feeds
`commitment_harvester` and `the_unwritten`. One upstream cleanup of
an undocumented mode would have taken the entire journal surface,
including the Nexus ingest path that reads through it, in a single
change nobody announced. The moments case was a cost rather than a
cliff: correct results, bought one day at a time.

## Finding four: a journal type with no name in the code

The flat-mode type set has nine live types: `AUDIO_SUMMARY`,
`COMIC_PAGE`, `DAILY_HEALTH_REPORT`, `DAILY_VLOG`, `DIARY`,
`MANUAL_AUDIO_SUMMARY`, `MOMENT_TEXT`, `PLOG`, and
`YESTERDAY_RECAP`. `MOMENT_TEXT` was in neither list this codebase
carried. It appeared in the legacy bucket scan of December 21-22
and in the flat-mode sample, which is how the pass knew it was a
type and not a probe artifact.

The downstream measurement, taken in Nexus raw and silver on
December 22, 2026 and recorded under RP-119, gives the type a
shape: 121 entries between 2026-11-19 and 2026-12-21, roughly 3.7
per day, with no title, no media, and no moment link; description
averaging 63 characters; `content` present on only about 40% of
entries. That last number had a concrete consequence inside this
pass: the first live run of the re-baselined contract probe
(OB-71682) treated `content` as a required flat-entry key and
failed on `MOMENT_TEXT` entries that legitimately lack it, so the
probe's key-set assertion was corrected to the core keys every
entry carries. A new type with a sparser shape is exactly the kind
of fact a probe harness has to learn, or it will cry wolf on good
data and get ignored on bad.

What this pass did not decide is what `MOMENT_TEXT` means
downstream. Its knowledge-graph eligibility is a separate
`requires_decision` item in RP-119, and harvester and coverage
semantics for it are likewise separate. RP-118's job was narrower:
the type exists, it is named in `models.py` and in the probe's
known-type list, and no tool or check in this repo treats it as an
anomaly anymore.

## Finding five: where the documentation and the live API disagree

Three discrepancies were recorded as discrepancies, with both sides
preserved, rather than resolved by picking the side that was easier
to code against.

First, summaries. The platform documentation lists the
`GET /summaries` `type` parameter as only `daily | weekly | chat`.
The live API disagrees in its own error message: an invalid value
such as `type=DAILY` returns a 422 whose enum lists `'daily',
'weekly', 'chat' or 'moment'`, and `type=moment` returns items.
`moment` is a fourth accepted value live and absent from the docs.
`models.py` already carried the live enum; OB-71681 made the
discrepancy explicit in both `models.py` and
`official_parity_api_findings.md`, so the next reader does not
"correct" the code back to the documentation.

Second, health reports. The documentation says `end_date` is
"capped at 29 days after start_date". Live behaviour matches the
cap in effect but not in manner: a 40-day request returned HTTP
200, envelope code 0, no error, and only the first 30 inclusive
days (2026-11-12 through 2026-12-11). That is silent truncation,
not a cap error, and a caller paging a long range on the
documentation's terms would believe it had the whole range. Both
wordings are now recorded: the documented cap, and the observed
silent truncation to the first 30 inclusive days.

Third, health generation lag, which is recorded precisely because
it is not a defect. On December 22, 2026 the latest health report
was dated 2026-12-15. Seven days of missing reports looks like an
ingest failure from this side of the wire; it is upstream
generation lag, observed live, and the record says so, so a future
investigation starts from "upstream had not generated them" rather
than re-diagnosing the local pipeline.

## Finding six: the walls and the dead ends

Two structural facts from November held in December, and the pass
re-verified both rather than assuming them.

The vendor's hosted MCP server is still an OAuth wall for this
estate's purposes: it answers 401 unauthenticated and offers read
scope only. Nothing about the December releases changes the
November decision, which stands on its original reasons: migrating
to the hosted server would lose durable media capture, backfill,
frame extraction, VLM realtime description, and the Nexus ingest
path, and per-client interactive auth does not fit a server. The
hosted surface remains a documentation source and a probe target,
not a migration target.

There is still no OpenAPI JSON anywhere on the vendor surface.
Every contract in this repo therefore continues to rest on the
combination that produced this pass: the platform documentation,
the CLI's command table, the skill file, and live probing, in that
order of suspicion, with live responses deciding disagreements.

The rejected candidates are recorded in
`official_parity_api_findings.md` and are summarised here only in
kind: paths that returned 404 on every probed base, including the
deprecation message's own `/agents/events/latest`, and apparent
hits that dissolved into 422 path-parameter false positives when
probed with real values. They are in the findings doc by name so
the next parity pass does not spend its probe budget re-walking
dead ends, and so a 404 in that list that starts answering is
recognisable as a change rather than a discovery.

## From findings to seven items

The findings were not shipped as one parity mega-change. They were
split into seven backlog items along the fault lines the discovery
itself exposed, so each item could be claimed, built, tested,
merged, and smoke-tested on its own evidence:

| Item | Scope | Why it stands alone |
|---|---|---|
| OB-71677 | Chat `start_time` rename and the `limit` cap of 100 | A silent wrong-answer bug; the P0 of the pass |
| OB-71678 | Realtime migration to `GET /events/latest` | A deprecated path with a broken published replacement |
| OB-71679 | Journal tools to the documented flat mode | The widest blast radius: every journal consumer, 16 files |
| OB-71680 | Moments range mode and search cursor paging | Additive capability the flat journals work made composable |
| OB-71681 | `models.py` and findings refresh | Documentation-only drift that deserved its own reviewable diff |
| OB-71682 | Contract probe re-baseline | The harness has to encode the new contract or the next drift is invisible |
| OB-71683 | `get_range_timeline` composite | The payoff item, buildable only once OB-71679 and OB-71680 landed |

Two ordering decisions inside that split are worth recording. The
composite came last by construction, not by priority: a range
timeline over moments, journals, and daily summaries is only one
call instead of N days of assembly once both range ingredients
exist, so OB-71683 names OB-71679 and OB-71680 as its substrate.
And the probe re-baseline was its own item rather than a rider on
each fix, because a harness edited seven times in seven diffs
ends up encoding seven partial contracts; one deliberate
re-baseline, after the runtime items landed, encodes the surface
as a whole.

Alternatives considered and rejected, beyond the per-item records:

- Following the deprecation text to `/agents/events/latest`.
  Rejected on evidence: 404 on every probed base.
- Keeping a fallback to `/realtime/latest-event` in the realtime
  tools. Rejected: a fallback to a deprecated path hides the day
  the new path breaks and guarantees the old path's retirement is
  discovered by users instead of by the probe.
- A dual-path journal migration, bucket mode as fallback behind
  flat mode. Rejected in OB-71679: the flat mode was verified live
  before the migration, so production code calls flat mode only,
  and the grep invariant is that no production code builds a
  `/journals` request with the legacy parameter names.
- Rewriting the November sections of
  `official_parity_api_findings.md` to match December. Rejected
  under augmentation discipline: the December section is appended
  after the November record, which stands as the record of what
  was true and believed then.

## The ship

All seven items closed verified in one evening run, runner
`muse:projectworker:20261223-0305-daeb`, each through the standing
flow: isolated worktree, branch, pull request, squash merge,
deploy, live smoke, verified close.

| Item | PR | Squash merge | What landed |
|---|---|---|---|
| OB-71677 | #49 | `a6f28bb` | Chat filter sent as `start_time`; `limit` capped at 100 locally |
| OB-71678 | #50 | `f48c496` | Both realtime tools on `GET /events/latest`, no fallback |
| OB-71679 | #51 | `0f4d0d6` | Journal tools on the documented flat mode, 16 files, public shapes preserved |
| OB-71680 | #52 | `d083ff8` | `get_moments_in_range`; `search_moments` cursor paging |
| OB-71680 fix | #53 | `50b5884` | Cursor mode sends `limit`, never `page`/`page_size` (below) |
| OB-71681 | #54 | `65b41ef` | `models.py` and findings refresh, documentation only |
| OB-71682 | #55 | `97d5718` | Probe re-baseline against the December surface |
| OB-71683 | #56 | `46af1cf` | `get_range_timeline` composite; track closes |

Public compatibility was a constraint the pass set itself and
kept. `get_chat_history` still takes its public argument under the
name `since`; only the wire name changed. The journal tools kept
their public arguments and output shapes, with day-grouping and
the date cursors re-derived client-side from flat pages, a day
never split across a page boundary. The genuinely new surface is
exactly two tools, both additive: `get_moments_in_range` and
`get_range_timeline`.

### The smoke that earned its keep

OB-71680's first live smoke, run against the merged change, caught
what its offline tests had not: cursor mode on `GET
/moments/search` initially sent `page_size` alongside the cursor,
and upstream answered HTTP 400, "page/page_size cannot be combined
with limit/cursor". The two paging styles are mutually exclusive
upstream, a rule no document stated and no offline fixture could
have known. The fix shipped in the same run as PR #53, merge
`50b5884`: cursor mode sends the page-size value under the
cursor-style name `limit` and omits both page parameters. Page
mode is unchanged, and the re-baselined probe (OB-71682) now
asserts the combination rule directly, HTTP 400 code 100, so the
rule is a check rather than a memory.

This is the run's clearest evidence for the standing verification
posture: the offline gate proves the code does what the tests say,
and only a live call proves the vendor agrees. Both ran. Each
caught a class the other could not, the probe's `content` key-set
assumption (finding four) being the live side's second catch of
the evening.

### The probe as the pass's memory

OB-71682 re-baselined `scripts/api_contract_probe.py`, which had
still encoded the November contract: a skill URL that has 404'd
since November, a known-path matrix expecting the deprecated
realtime path, and no checks for anything December shipped. A
probe in that state passes while missing everything that matters,
which is worse than no probe.

The re-baseline moves the skill source to the canonical
`looki-ai/looki-skills` GitHub repo at baseline sha256 prefix
`4e7add06a36b8b8a`, records the platform api-reference hash
`c4e2d875d39c8838` as a second, warn-only drift signal, probes
`/events/latest` in place of the deprecated path while asserting
the old path's deprecation marker at warn level, and adds live
checks for the moments range mode, the journals flat mode, chat
`start_time` filtering with the `limit=101` 422 cap, and search
cursor presence with the combination rule. `MOMENT_TEXT` joins its
known journal types. Live, the re-baselined probe runs 38 requests
with 0 failures, and its mutation checks behave as a harness
should: point `/events/latest` or the chat check at a bogus path
in a scratch copy and the probe exits 1, naming the failure. The
next drift on any of these surfaces is now a failing probe run,
not a discovery waiting for someone to ask.

### The composite that closed the track

`get_range_timeline(start_date, end_date, mode)`, OB-71683,
returns one insight envelope per call covering a range hard-capped
at 14 days: for each day, the daily summary in full, the day's
moments, and the day's journal entries, each source fetched once
for the whole range and grouped client-side. `mode='index'`
returns id, title, and time spines; `mode='summary'` returns the
full shaped records. The budget behaviour is explicit rather than
silent, in deliberate contrast to the upstream truncation in
finding five: each source has a 6-page budget, a source that runs
out is labelled partial per section, the envelope meta reports the
governed `calls_used` count and `capped="budget"`, and a source
that fails upstream carries its own error per day instead of
failing the call. Worst case is 14 governed calls. It is the
tool the December 22 question was ultimately for: the multi-day
picture an agent previously assembled by hand, one day and one
tool at a time, is now a single governed call.

## End state

As of the close of the run, verified live:

| Fact | Value |
|---|---|
| Version | 1.2.0 |
| Tools | 35, up from 33 (`get_moments_in_range`, `get_range_timeline` added) |
| Deployed commit | `46af1cf138d8e1fe40891c8d1979183f055acba9` |
| `/health` | `status` ok, `tools` 35, `git_commit` matching the deployed commit |
| Offline gate | 29/29 suites passing |
| Contract probe | 38 live requests, 0 failures, mutation checks catching bogus paths |

What remains open is named rather than tidied away. The
event-present shape of `GET /events/latest` is unverified until a
real event occurs in a probe window. `MOMENT_TEXT`'s downstream
meaning, its knowledge-graph eligibility and its harvester and
coverage semantics, sits in RP-119 as a decision this pass
deliberately did not make. And the vendor surface will move again:
the skill hash, the CLI version, and the api-reference hash
recorded here are the tripwires, and the re-baselined probe is the
instrument that notices. The next parity pass starts from this
document, the December section of
`official_parity_api_findings.md`, and a probe run, in that order.

See `CHANGES.md` for the chronological diff summary.

> Executed by Nova, narrative-docs worker for the RP-118 closeout (model: Muse Wonder), from the verified RP-118 run record and the per-item narratives cited above.
