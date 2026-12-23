# Range timeline composite (OB-71683)

Discovery: the Dec 22, 2026 looki-mcp API parity brainstorm (RP-118)
found agents assembling multi-day pictures by hand: one governed
/moments call per day, journal scans, and summary windows through
separate tools. The two range ingredients this composite depends on
landed first in the same track: journals flat mode (OB-71679) and the
moments range mode (OB-71680), each returning a paginated page with an
opaque cursor over a start/end window. With both live, a single range
timeline is one composite call instead of N days of assembly.

Fix: the composite is additive; nothing existing changes.

- looki_mcp/tools/composites.py gains get_range_timeline(start_date,
  end_date, mode='index'|'summary'), built on the existing composite
  pattern (_section failure isolation, governed client, one
  connection). It returns the insight envelope ({data, narrative,
  meta}) used by the insight tools: data.days holds one entry per date
  with daily_summary (summaries type=daily, in full), moments, and
  journals sections, each labeled with its source record type.
- Each source is fetched once for the whole range and grouped by day
  client-side: summaries via the existing 7-day-window helper, moments
  via the range mode at limit=100 sort=asc, journals via the flat mode
  at limit=100 sort=asc. mode shapes moments and journals: index is an
  id/title/time spine (journals reuse _shape_entry; moments use a new
  spine shaper), summary returns the full shaped records.
- Budget: the range is hard-capped at 14 days (an over-cap call is an
  explicit error naming the cap, never a silent truncation). Moments
  and journals pagination each stop after 6 pages; a source that stops
  early — page budget or a stalled cursor — labels every per-day
  section for that source partial (moments capped="budget", journals
  scan_capped=true, mirroring get_day_context) and the envelope meta
  reports capped="budget" alongside the governed calls_used count and
  days_scanned. Worst case is 2 summary windows + 6 + 6 pages = 14
  governed calls. A source that fails upstream carries its own error
  in every day's section for that source instead of failing the call.
- Tool count 34 -> 35 (server TOOL_COUNT, test_tool_count, README).

Tests: scripts/test_range_timeline.py (new, added to the offline gate)
covers per-day grouping over two moments pages and one flat journals
page, index spine vs summary content with audio_summary normalization,
exact calls_used accounting, budget exhaustion labelled partial with
meta capped="budget", journals failure isolation, and validation
(14-day cap, mode, dates, reversed range) staying off the wire.
scripts/test_composites.py gains range coverage in its existing mocked
style for both modes. The full offline gate passes.
