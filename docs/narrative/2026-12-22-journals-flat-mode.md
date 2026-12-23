# Journal tools migrate to the documented flat mode (OB-71679)

Discovery: the Dec 22, 2026 looki-mcp API parity probe (RP-118) found
GET /journals is dual-mode. The parameter set every journal tool used
(max_days / cursor_date / sort_order) returns day buckets
{items: [{date, journals: [...]}], has_more, next_cursor_id} and is the
undocumented path. The documented parameter set from the platform API
reference (start_date / end_date / limit / cursor / sort) returns FLAT
entries {items: [{id, type, title, content, description, date,
recorded_at, created_at, media_items, tz}], has_more, next_cursor};
the probe verified the cursor round-trip live (page 2 returns the next
entries) and that sort=asc works. Upstream had already retired two
endpoints this codebase used (/for_you/items, /journals/by_date), so
the whole journal surface sitting on an undocumented mode was a
standing breakage risk.

Pre-change baseline (live, 2026-12-22 evening, server 1.2.0 @ f48c496):
get_journals max_days=7 index returned 69 entries across 2026-12-16..
2026-12-22 with next_cursor_id 2026-12-16; get_journals_by_date
2026-12-22 returned 5 entries (3 AUDIO_SUMMARY, 2 DIARY), bucket_count
1; get_highlights limit=5 returned 5 items (COMIC_PAGE, DAILY_VLOG,
PLOG, COMIC_PAGE, DAILY_VLOG) after scanning 369 entries;
search_journals "the" over 7 days scanned 69 entries with 52 matches.

Fix: all journal feed consumption now goes through the flat mode.

- looki_mcp/tools/journals.py gains _flat_params / _fetch_flat_page /
  _fetch_flat_range / _collect_journal_days. _collect_journal_days
  re-expresses day-grouping client-side: pages are followed until the
  collected entries span more than the requested distinct days, the
  overflow day is dropped whole (a day is never split), and its date
  becomes the resume date. Public tool arguments and output shapes are
  preserved: get_journals still takes cursor_date / max_days /
  sort_order and returns next_cursor_id (now the first not-yet-returned
  date); backfill_journals and backfill_journal_media still return
  next_cursor_date with the same resumability semantics, derived from
  the flat pages instead of the legacy date cursor.
- _journals_for_date no longer scans up to 186 feed days: the flat mode
  takes an exact range, so it queries start_date=end_date=<date> and
  pages only within that date. It returns the flat entry list;
  get_journals_by_date's bucket_count is regrouped client-side by
  (date, start_date).
- get_recent_journals fetches the union of the local/UTC windows as an
  explicit range; search_journals fetches the recent calendar window
  [today-days, today] in the configured timezone (the old distinct-days
  window differs only on entry-less days).
- get_highlights (tools/highlights.py) scans flat pages via the
  governed client; its public cursor_id is now a resume date and the
  response's next_cursor_id is the last scanned entry's date.
- insight/scan.py walk_journals now walks a start_date/end_date window
  with the opaque cursor at limit=100 and returns flat entries (its
  callers in insight_memory / insight_productivity pass explicit local
  windows). _flatten_buckets remains as a compatibility shim that
  flattens legacy bucket fixtures and passes flat entries through,
  annotating bucket_date, so downstream consumers (composites,
  the_unwritten coverage, commitment_harvester) keep working.
- models.py documents both modes: JournalsFeedResponse is now the flat
  response (items are JournalEntryModel, next_cursor), and the legacy
  bucket response is kept as LegacyJournalsBucketFeedResponse, marked
  historical. Flat entries carry no start_date/bucket fields; that is
  noted on JournalEntryModel (multi-day range data the bucket mode
  surfaced via the bucket is not present per-entry in flat mode).

No fallback dual path was shipped: the brief allowed a capability
fallback only if actually needed, and the flat mode was verified live
before the migration, so production code calls flat mode only. The
grep invariant is that no production code builds a /journals request
with the legacy parameter names (the remaining "max_days" key at
journals.py is the get_journals OUTPUT field echoing its public
argument, part of the preserved output contract).

Tests: fixtures migrated to flat shape in test_journals_by_date,
test_journals_helpers (plus _flat_params / _collect_journal_days
day-boundary and resume coverage), test_journals_sort_order,
test_highlights, test_scan (opaque-cursor round-trip + wire-param
assertions), test_commitment_harvester and test_the_unwritten (flat
items + wire-param assertions). The full offline gate passes.
