# Moments range mode and search cursor paging (OB-71680)

Discovery: the Dec 22, 2026 looki-mcp API parity probe (RP-118) found
GET /moments is dual-mode. The parameter set every moment listing used
(`on_date`) returns a bare list for one day, so anything spanning
several days (composites, reviews) spent one governed call per day.
The documented parameter set from the platform API reference
(start_date / end_date / limit / cursor / sort) returns a paginated
page {items, has_more, next_cursor}; the probe verified the cursor
round-trip live (page 2 returns the next moments). The same probe
found GET /moments/search now returns next_cursor and accepts the
limit/cursor style as well as page/page_size, with cursor page 2
matching the page=2 ids, while search_moments exposed only the
page-number parameters.

Fix: the range mode is exposed additively; nothing existing changes.

- looki_mcp/tools/moments.py gains get_moments_in_range(start_date,
  end_date, limit=20, cursor=None, sort='desc'). It validates limit
  1-100 and sort asc|desc before the wire, sends cursor only when
  provided, and returns the upstream page shape through
  normalize_moment_payload like its sibling tools, so each item's
  audio_summary is normalized and has_more / next_cursor pass through
  untouched. get_moments_by_date keeps the legacy on_date bare-list
  mode, which is still live upstream.
- search_moments gains an optional cursor argument. When provided it
  is sent as `cursor` and wins over `page`; page/page_size behavior is
  otherwise unchanged, and the response's next_cursor now surfaces to
  callers through the existing payload passthrough. The first live
  smoke of the merged change caught that the two upstream styles are
  mutually exclusive: page_size sent alongside cursor returns HTTP 400
  ("page/page_size cannot be combined with limit/cursor"), so cursor
  mode sends the tool's page_size value under the cursor-style name
  `limit` and omits both page parameters.
- models.py documents both live /moments modes: MomentsRangeResponse
  is the paginated range response, and SearchMomentsResponse gains
  next_cursor with the 2026-12-22 verification note.
- Tool count 33 -> 34 (server TOOL_COUNT, test_tool_count, README).

Tests: scripts/test_moments_range.py (new, added to the offline gate)
covers the range tool's wire params with and without a cursor, the
page-shape passthrough with audio_summary normalization, limit/sort
validation staying off the wire, search's unchanged page mode, and
cursor-wins-over-page. The full offline gate passes.
