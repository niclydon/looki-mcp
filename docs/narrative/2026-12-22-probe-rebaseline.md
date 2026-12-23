# Contract probe re-baselined for the Dec 2026 surface (OB-71682)

Problem: scripts/api_contract_probe.py still encoded the Nov 2026
contract. Its SKILL_URL (web.looki.ai/agent/looki-memory/SKILL.md) has
404'd since Nov 2026, the known-path matrix still expected the
deprecated /realtime/latest-event to be the realtime contract, and
there were no checks for any Dec 2026 change shipped in RP-118:
GET /events/latest, the dual-mode /moments and /journals parameter
sets, the chat start_time rename and limit cap, search next_cursor, or
the MOMENT_TEXT journal type. The probe passed while missing all of it.

Changes (scripts/api_contract_probe.py only):

- Skill source: SKILL_URL now fetches the canonical skill from the
  looki-ai/looki-skills GitHub repo
  (skills/looki-personal-memory/SKILL.md, raw URL); baseline sha256
  prefix updated to 4e7add06a36b8b8a (verified live 2026-12-22). The
  new skill is prose-only, so the {base_url} template extraction now
  reports 0 templates; that is expected, not a failure.
- Second drift signal: the platform api-reference page
  (platform.looki.ai/en/api-reference) is fetched and hashed
  (baseline prefix c4e2d875d39c8838, verified live 2026-12-22).
  Warn-only on fetch failure or hash change, per the script's existing
  philosophy: drift means re-read the spec, the live contract decides
  the exit code.
- Known-path matrix: /events/latest replaces /realtime/latest-event.
- New "Dec 2026 surface" live section:
  - /realtime/latest-event deprecation detail marker, warn-level:
    HTTP 200 with "deprecated" in the detail is the current state;
    HTTP 400 code 105 (retired) is equally accepted; anything else
    warns and never fails.
  - /moments range mode (start_date/end_date over 30 days, limit=2,
    sort=desc): asserts code 0 and the {items, has_more, next_cursor}
    page shape, then a cursor round-trip whose page 2 must be
    non-empty and disjoint from page 1.
  - /journals flat mode (same window/params): asserts the page shape
    and the flat entry core key set (created_at, date, description,
    id, media_items, recorded_at, title, type, tz; no `journals`
    bucket key, no `start_date`), plus the same cursor round-trip.
    `content` is deliberately not required per-entry: MOMENT_TEXT
    entries carry it only ~40% of the time (OB-71681 finding, caught
    by the first live run of this re-baseline).
  - /chat/history start_time filtering: with start_time 7 days ago,
    every page-1 created_at must parse and be >= start_time;
    limit=101 must return HTTP 422 (the 1-100 cap, OB-71677).
  - /moments/search: page mode must carry next_cursor, and the
    combination rule is asserted (page/page_size together with
    limit/cursor -> HTTP 400 code 100, OB-71680).
- MOMENT_TEXT added to KNOWN_JOURNAL_TYPES (deferred here from
  OB-71681); the live journal-type sample now sees exactly the 9
  Dec 2026 types with no unknown-type warnings.

Verification: live probe exits 0 on the 2026-12-22 surface (38
requests, serial and paced, well under the <80 budget); --skill-only
exits 0 with both baselines matching. Mutation checks in scratch
copies (never the committed file): pointing /events/latest at a bogus
path exits 1, and pointing the chat start_time check at a bogus path
exits 1 with the start_time failure named. Offline gate:
scripts/run_offline_tests.sh 28/28 suites passed.
