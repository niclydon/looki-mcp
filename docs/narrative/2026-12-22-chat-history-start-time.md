# Chat history start_time and the limit cap (OB-71677)

Discovery: the Dec 22, 2026 looki-mcp API parity probe (RP-118) found two
drifts on GET /chat/history. First, the `since` query parameter is now
silently ignored upstream; the documented parameter is `start_time`.
With `since=2026-12-21T00:00:00-05:00` the endpoint returned the same
100 messages as no filter (created_at back to 2026-11-21); with
`start_time` at the same value it returned only 5 messages, all on or
after 2026-12-21. Second, the tool accepted limit up to 200 while
upstream caps limit at 100: limit 101 and 200 both returned HTTP 422,
envelope code 100, loc [query, limit] 'less than or equal to 100'.

Fix: `_fetch_chat_history` in looki_mcp/tools/chat.py now sends the
filter as `start_time`. The tool's public argument keeps the name
`since` so existing callers do not break; the rename is documented in
the tool docstring and in models.py (`ChatHistoryResponse` and the
endpoint index now list limit (1-100), start_time, cursor).
`_MAX_LIMIT` is 100, so limit 101 returns the tool's own validation
error rather than an upstream 422. Pagination is untouched: next_cursor
still passes through opaquely.

Tests: scripts/test_chat_history.py now asserts the wire carries
`start_time` and never `since`, that limit 100 is accepted, and that
limit 101 is rejected locally without an upstream call.
