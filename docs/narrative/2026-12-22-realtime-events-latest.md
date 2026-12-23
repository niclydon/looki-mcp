# Realtime endpoint migrates to /events/latest (OB-71678)

Discovery: the Dec 22, 2026 looki-mcp API parity probe (RP-118) found
GET /realtime/latest-event still returns HTTP 200 code 0, but its
detail now reads "No recent events found. This endpoint is deprecated.
Please use GET /agents/events/latest instead." The suggested
replacement does not work: GET /agents/events/latest returned 404 on
the API-key base, at the open.looki.ai root, and under /api/, all
probed 2026-12-22. The platform API reference (Realtime section) and
CLI reference document the realtime endpoint as GET /events/latest
(CLI: `looki event latest`, added to the official
looki-personal-memory skill on 2026-12-11). That path was verified
live on the API-key base on 2026-12-22: HTTP 200, code 0, detail
"No recent events found", data null, because no event existed in the
probe window.

Fix: both realtime tools in looki_mcp/tools/realtime.py now call
GET /events/latest via the shared REALTIME_LATEST_PATH constant.
get_realtime_event was extracted to _get_realtime_event_impl,
mirroring _describe_realtime_event_impl, so its wire path is tested
directly. Neither tool falls back to the deprecated path, and neither
uses the 404 suggestion.

Defensive shape handling: the event-present payload shape for the new
path is unverified (the probe window was empty), so no new shape was
invented. Tools still return the raw unwrapped payload unmodified.
_extract_image_url keeps recognising the legacy keys
(temporary_image_url, image_url, snapshot_url, temporary_url, and
file/latest_file temporary_url/url) and now also walks nested
dicts/lists recursively for those same keys, so a renamed wrapper or
extra nesting on the new path does not lose the snapshot. The
data-null case renders the describe envelope with event null,
image_url null, narrative null, and vlm_used false.

Docs: RealtimeEventResponse in looki_mcp/models.py now names
GET /events/latest, records the 2026-12-22 deprecation evidence and
the /agents/events/latest 404 finding, and notes that its fields are
the legacy live shape pending an event-present observation.

Tests: scripts/test_realtime_describe.py now asserts both tools call
exactly /events/latest, that get_realtime_event passes the raw payload
through unmodified and returns null for no-event, that describe still
renders its envelope for data null, and that image extraction covers
legacy keys and new nesting.
