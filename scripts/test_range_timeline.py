"""Tests for get_range_timeline (OB-71683). No credentials/network needed.

Covers per-day grouping over the moments range mode and journals flat
mode, index vs summary shaping, the governed call budget in the insight
envelope meta (calls_used / capped), budget exhaustion labelled partial
per section, per-source failure isolation, and validation (14-day hard
cap, mode, dates, reversed range) staying off the wire.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from looki_mcp.tools import composites, journals, summaries  # noqa: E402

LONG_TEXT = "c" * 2000
REQUESTS: list = []
MOMENTS_MODE = {"endless": False}
FAIL_JOURNALS = {"on": False}


def _handler(request):
    path = request.url.path
    params = dict(request.url.params)
    REQUESTS.append((path, params))
    if path == "/summaries":
        # One daily item per day in the requested window.
        from datetime import datetime, timedelta

        start = datetime.strptime(params["start_date"], "%Y-%m-%d")
        end = datetime.strptime(params["end_date"], "%Y-%m-%d")
        items = []
        cur = start
        while cur <= end:
            items.append({"on_date": cur.strftime("%Y-%m-%d"), "summary": LONG_TEXT})
            cur += timedelta(days=1)
        return httpx.Response(
            200, json={"code": 0, "detail": "ok", "data": {"type": "daily", "items": items}}
        )
    if path == "/moments":
        if MOMENTS_MODE["endless"]:
            n = int(params.get("cursor") or 0) + 1
            return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
                "items": [{"id": f"mx{n}", "title": "Loop", "date": "2026-12-20",
                           "start_time": "2026-12-20T08:00:00-05:00",
                           "end_time": "2026-12-20T08:30:00-05:00",
                           "audio_summary": "loop"}],
                "has_more": True, "next_cursor": str(n),
            }})
        if params.get("cursor") == "c2":
            return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
                "items": [{"id": "m3", "title": "Third", "date": "2026-12-22",
                           "start_time": "2026-12-22T09:00:00-05:00",
                           "end_time": "2026-12-22T09:30:00-05:00",
                           "description": "third day", "audio_summary": "third"}],
                "has_more": False, "next_cursor": None,
            }})
        return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
            "items": [
                {"id": "m1", "title": "First", "date": "2026-12-20",
                 "start_time": "2026-12-20T08:00:00-05:00",
                 "end_time": "2026-12-20T08:30:00-05:00",
                 "description": "first day", "audio_summary": "first"},
                {"id": "m2", "title": "Second", "date": "2026-12-21",
                 "start_time": "2026-12-21T08:00:00-05:00",
                 "end_time": "2026-12-21T08:30:00-05:00",
                 "description": "second day", "audio_summary": "second"},
            ],
            "has_more": True, "next_cursor": "c2",
        }})
    if path == "/journals":
        if FAIL_JOURNALS["on"]:
            return httpx.Response(500, json={"code": 100, "detail": "boom", "data": None})
        return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
            "items": [
                {"id": "j1", "date": "2026-12-21", "type": "DIARY", "title": "Day two",
                 "content": LONG_TEXT, "media_items": []},
                {"id": "j2", "date": "2026-12-22", "type": "DIARY", "title": "Day three",
                 "content": LONG_TEXT, "media_items": []},
            ],
            "has_more": False, "next_cursor": None,
        }})
    return httpx.Response(404, json={"code": 100, "detail": "not found", "data": None})


def _run_tool(invoke):
    async def governed_get(client, url, *, params=None, max_retries=2):
        return await client.get(url, params=params)

    @contextlib.asynccontextmanager
    async def fake_client():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(_handler), base_url="https://looki.test"
        ) as client:
            yield client

    modules = (composites, summaries, journals)
    saved = [(m, m.governed_get) for m in modules]
    for m in modules:
        m.governed_get = governed_get
    saved_client = composites.get_client
    composites.get_client = fake_client
    try:
        mcp = _FakeMCP()
        composites.register_composite_tools(mcp)
        return asyncio.run(invoke(mcp.tools))
    finally:
        for m, fn in saved:
            m.governed_get = fn
        composites.get_client = saved_client


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, fn):
        self.tools[fn.__name__] = fn
        return fn


def main() -> int:
    # --- index mode: grouping, spine shaping, budget meta ---
    REQUESTS.clear()

    async def index_call(tools):
        return await tools["get_range_timeline"]("2026-12-20", "2026-12-22")

    out = json.loads(_run_tool(index_call))
    assert set(out) == {"data", "narrative", "meta"}, out.keys()
    assert out["meta"]["calls_used"] == 4, out["meta"]  # 1 summary window + 2 moment pages + 1 journal page
    assert out["meta"]["days_scanned"] == 3
    assert out["meta"]["capped"] is None
    days = out["data"]["days"]
    assert [d["date"] for d in days] == ["2026-12-20", "2026-12-21", "2026-12-22"]
    by_date = {d["date"]: d["sections"] for d in days}
    assert by_date["2026-12-20"]["daily_summary"]["data"][0]["summary"] == LONG_TEXT
    assert by_date["2026-12-22"]["daily_summary"]["source"] == "summaries:daily"
    assert by_date["2026-12-20"]["moments"]["data"]["count"] == 1
    assert by_date["2026-12-21"]["moments"]["data"]["count"] == 1
    assert by_date["2026-12-22"]["moments"]["data"]["count"] == 1
    m_item = by_date["2026-12-20"]["moments"]["data"]["items"][0]
    assert set(m_item) == {"id", "title", "date", "start_time", "end_time"}, m_item
    assert by_date["2026-12-20"]["moments"]["data"]["partial"] is False
    assert by_date["2026-12-20"]["journals"]["data"]["entry_count"] == 0
    assert by_date["2026-12-21"]["journals"]["data"]["entry_count"] == 1
    j_item = by_date["2026-12-21"]["journals"]["data"]["entries"][0]
    assert "content" not in j_item and j_item["id"] == "j1", j_item
    assert by_date["2026-12-21"]["journals"]["data"]["scan_capped"] is False
    print("PASS range_timeline index mode (grouping, spine, budget meta)")

    # --- summary mode: full shaped records ---
    async def summary_call(tools):
        return await tools["get_range_timeline"]("2026-12-20", "2026-12-22", mode="summary")

    out = json.loads(_run_tool(summary_call))
    by_date = {d["date"]: d["sections"] for d in out["data"]["days"]}
    j_item = by_date["2026-12-22"]["journals"]["data"]["entries"][0]
    assert j_item["content"] == LONG_TEXT, j_item
    m_item = by_date["2026-12-22"]["moments"]["data"]["items"][0]
    assert m_item["description"] == "third day"
    assert m_item["audio_summary"]["text"] == "third"
    print("PASS range_timeline summary mode (full records, audio normalized)")

    # --- budget exhaustion: moments pages never end ---
    MOMENTS_MODE["endless"] = True
    try:
        out = json.loads(_run_tool(index_call))
    finally:
        MOMENTS_MODE["endless"] = False
    assert out["meta"]["capped"] == "budget", out["meta"]
    assert out["meta"]["calls_used"] == 8, out["meta"]  # 1 + 6 (page budget) + 1
    secs = {d["date"]: d["sections"] for d in out["data"]["days"]}
    assert secs["2026-12-20"]["moments"]["data"]["partial"] is True
    assert secs["2026-12-20"]["moments"]["data"]["capped"] == "budget"
    assert secs["2026-12-20"]["journals"]["data"]["partial"] is False
    print("PASS range_timeline budget exhaustion labelled partial, meta capped=budget")

    # --- failure isolation: journals 500s, other sections survive ---
    FAIL_JOURNALS["on"] = True
    try:
        out = json.loads(_run_tool(index_call))
    finally:
        FAIL_JOURNALS["on"] = False
    secs = {d["date"]: d["sections"] for d in out["data"]["days"]}
    assert "error" in secs["2026-12-21"]["journals"]
    assert secs["2026-12-21"]["moments"]["data"]["count"] == 1
    assert secs["2026-12-21"]["daily_summary"]["data"][0]["summary"] == LONG_TEXT
    print("PASS range_timeline per-source failure isolation")

    # --- validation stays off the wire ---
    REQUESTS.clear()

    async def over_cap(tools):
        return await tools["get_range_timeline"]("2026-12-01", "2026-12-15")

    assert "capped at 14 days" in _run_tool(over_cap)

    async def bad_mode(tools):
        return await tools["get_range_timeline"]("2026-12-20", "2026-12-22", mode="full")

    assert _run_tool(bad_mode).startswith("Error: mode")

    async def bad_date(tools):
        return await tools["get_range_timeline"]("nope", "2026-12-22")

    assert _run_tool(bad_date).startswith("Error:")

    async def reversed_range(tools):
        return await tools["get_range_timeline"]("2026-12-22", "2026-12-20")

    assert _run_tool(reversed_range).startswith("Error:")
    assert REQUESTS == [], REQUESTS
    print("PASS range_timeline validation (14-day cap, mode, dates, reversed) off the wire")

    print("PASS test_range_timeline")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
