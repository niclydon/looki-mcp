"""Tests for the realtime tools (OB-71678). No network/credentials needed.

Covers: both tools call GET /events/latest (never the deprecated
/realtime/latest-event, never the 404 /agents/events/latest), the
describe envelope with and without a VLM caption, the no-event case
(data null, as verified live 2026-12-22 for /events/latest), raw-payload
passthrough for get_realtime_event, and defensive image-URL extraction
for legacy keys plus new nesting (event-present shape unverified).
Run: .venv/bin/python scripts/test_realtime_describe.py"""
from __future__ import annotations
import asyncio, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import looki_mcp.insight.llm as llm  # noqa: E402
import looki_mcp.tools.realtime as rt  # noqa: E402

CALLS = []

class _FakeResp:
    def __init__(self, payload): self._p = payload
    def raise_for_status(self): return None
    def json(self): return {"code": 0, "detail": "ok", "data": self._p}

def _install(payload, caption):
    CALLS.clear()
    class _Client:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def get(self, url):
            CALLS.append(url)
            return _FakeResp(payload)
    rt.get_client = lambda: _Client()  # type: ignore
    async def fake_desc(url, prompt, **k): return caption
    llm.describe_image = fake_desc  # type: ignore
    # realtime module imported insight llm as insight_llm alias
    rt.insight_llm.describe_image = fake_desc  # type: ignore

async def _describe(payload, caption):
    _install(payload, caption)
    return await rt._describe_realtime_event_impl()

async def _get(payload):
    _install(payload, None)
    return await rt._get_realtime_event_impl()

def test_envelope_with_caption():
    out = json.loads(asyncio.run(_describe({"description":"walking","file":{"temporary_url":"http://x/s.jpg"}}, "a person walking")))
    assert CALLS == ["/events/latest"], CALLS
    assert out["data"]["event"]["description"] == "walking"
    assert out["data"]["image_url"] == "http://x/s.jpg"
    assert out["narrative"] == "a person walking"
    assert out["meta"]["vlm_used"] is True

def test_envelope_without_caption():
    out = json.loads(asyncio.run(_describe({"description":"walking","file":{"temporary_url":"http://x/s.jpg"}}, None)))
    assert CALLS == ["/events/latest"], CALLS
    assert out["narrative"] is None and out["meta"]["vlm_used"] is False

def test_describe_no_event_data_null():
    # Live 2026-12-22 /events/latest shape when no event exists: data null.
    out = json.loads(asyncio.run(_describe(None, "unused")))
    assert CALLS == ["/events/latest"], CALLS
    assert out["data"]["event"] is None
    assert out["data"]["image_url"] is None
    assert out["narrative"] is None and out["meta"]["vlm_used"] is False

def test_get_realtime_event_path_and_passthrough():
    payload = {"description":"walking","latest_file":{"temporary_url":"http://x/s.jpg"}}
    out = asyncio.run(_get(payload))
    assert CALLS == ["/events/latest"], CALLS
    assert json.loads(out) == payload  # raw payload unmodified

def test_get_realtime_event_no_event():
    out = asyncio.run(_get(None))
    assert CALLS == ["/events/latest"], CALLS
    assert json.loads(out) is None

def test_extract_image_url_legacy_and_nested():
    assert rt._extract_image_url({"latest_file":{"temporary_url":"http://x/a.jpg"}}) == "http://x/a.jpg"
    assert rt._extract_image_url({"file":{"url":"http://x/b.jpg"}}) == "http://x/b.jpg"
    assert rt._extract_image_url({"temporary_image_url":"http://x/c.jpg"}) == "http://x/c.jpg"
    # New nesting tolerance: known keys under an unknown wrapper.
    assert rt._extract_image_url({"event":{"snapshot":{"temporary_url":"http://x/d.jpg"}}}) == "http://x/d.jpg"
    assert rt._extract_image_url({"items":[{"image_url":"http://x/e.jpg"}]}) == "http://x/e.jpg"
    assert rt._extract_image_url(None) is None
    assert rt._extract_image_url({"description":"no image"}) is None

def test_no_deprecated_path_in_source():
    src = Path(rt.__file__).read_text()
    # The constant and call sites must use the new path; the deprecated
    # string may appear only in comments/docs explaining the migration.
    code_lines = [ln for ln in src.splitlines() if not ln.lstrip().startswith("#")]
    assert "/realtime/latest-event" not in "\n".join(code_lines)
    assert "/agents/events/latest" not in "\n".join(code_lines)
    assert rt.REALTIME_LATEST_PATH == "/events/latest"

def main():
    test_envelope_with_caption(); test_envelope_without_caption()
    test_describe_no_event_data_null()
    test_get_realtime_event_path_and_passthrough(); test_get_realtime_event_no_event()
    test_extract_image_url_legacy_and_nested(); test_no_deprecated_path_in_source()
    print("\033[32mPASS\033[0m realtime.describe refactor + /events/latest migration (OB-71678)")

if __name__ == "__main__":
    main()
