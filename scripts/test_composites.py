"""Tests for the composite context tools (OB-69898). No credentials/network needed.

Covers section labeling, per-section failure isolation (the health
ingredient is made to fail), health freshness labels (OB-71716), and
latest-item selection for get_personal_context.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from looki_mcp.tools import composites, health, journals, summaries  # noqa: E402

LONG_TEXT = "c" * 2000


class _FakeMCP:
    def __init__(self):
        self.tools = {}

    def tool(self, fn):
        self.tools[fn.__name__] = fn
        return fn


# Dates the health endpoint has reports for; None makes it return a 500.
_health_dates: list[str] | None = None
_health_calls: list[dict] = []


def _report(day):
    return {"date": day, "tz": "-05:00", "report_data": {"summary": LONG_TEXT}}


def _handler(request):
    path = request.url.path
    params = dict(request.url.params)
    if path == "/moments":
        if "start_date" in params:
            day = params["start_date"]
            return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
                "items": [{"id": "m-range", "title": "Range", "date": day,
                           "start_time": f"{day}T08:00:00-05:00",
                           "end_time": f"{day}T08:30:00-05:00",
                           "audio_summary": LONG_TEXT}],
                "has_more": False, "next_cursor": None,
            }})
        return httpx.Response(200, json={"code": 0, "detail": "ok", "data": [
            {"id": "m1", "title": "Morning", "audio_summary": LONG_TEXT},
        ]})
    if path == "/summaries":
        if params["type"] == "daily":
            items = [{"on_date": params["end_date"], "summary": LONG_TEXT}]
        elif params["type"] == "weekly":
            items = [
                {"on_date": params["start_date"], "summary": "older"},
                {"on_date": params["end_date"], "summary": LONG_TEXT},
            ]
        else:
            items = []
        return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {"type": params["type"], "items": items}})
    if path == "/health-reports":
        _health_calls.append(params)
        if _health_dates is not None:
            items = [_report(d) for d in _health_dates
                     if params["start_date"] <= d <= params["end_date"]]
            return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {"items": items}})
        return httpx.Response(500, json={"code": 100, "detail": "boom", "data": None})
    if path == "/journals":
        if "start_date" in params:
            day = params["start_date"]
            return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
                "items": [{"id": "j-range", "date": day, "type": "DIARY",
                           "title": "Range entry", "content": LONG_TEXT,
                           "media_items": []}],
                "has_more": False, "next_cursor": None,
            }})
        return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
            "items": [{"date": "2026-11-08", "journals": [
                {"id": "j1", "date": "2026-11-08", "type": "DIARY", "content": LONG_TEXT, "media_items": []},
            ]}],
            "next_cursor_id": None, "has_more": False,
        }})
    if path == "/memory/overview":
        return httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
            "summaries": {"identity": LONG_TEXT}, "updated_at": "2026-11-09T00:00:00Z",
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

    modules = (composites, summaries, health, journals)
    saved = [(m, m.governed_get) for m in modules]
    for m in modules:
        m.governed_get = governed_get
    saved_client = composites.get_client
    saved_today = composites._today_local
    composites.get_client = fake_client
    composites._today_local = lambda: "2026-11-09"
    try:
        mcp = _FakeMCP()
        composites.register_composite_tools(mcp)
        return asyncio.run(invoke(mcp.tools))
    finally:
        for m, fn in saved:
            m.governed_get = fn
        composites.get_client = saved_client
        composites._today_local = saved_today


def _health_section(health_dates, date="2026-11-08"):
    """Runs get_day_context with the given report dates; returns its health section."""
    global _health_dates

    async def day(tools):
        return await tools["get_day_context"](date)

    _health_calls.clear()
    _health_dates = health_dates
    try:
        return json.loads(_run_tool(day))["sections"]["health_report"]
    finally:
        _health_dates = None


def check_health_freshness() -> None:
    """OB-71716: the health section says how old the latest report is."""
    # Fresh: the asked day has a report. One upstream call covers the whole
    # look-back window, and data holds only the asked day, in its old shape.
    sec = _health_section(["2026-10-25", "2026-11-06", "2026-11-07", "2026-11-08"])
    assert _health_calls == [{"start_date": "2026-10-25", "end_date": "2026-11-08"}], _health_calls
    assert sec["source"] == "health_reports"
    assert sec["data"] == [_report("2026-11-08")], sec["data"]
    assert sec["freshness"] == {
        "latest_report_date": "2026-11-08", "age_days": 0, "stale": False, "label": "current",
    }, sec["freshness"]

    # Exactly 3 days old is still current; the asked day itself has no data.
    sec = _health_section(["2026-11-04", "2026-11-05"])
    assert sec["data"] == []
    assert sec["freshness"] == {
        "latest_report_date": "2026-11-05", "age_days": 3, "stale": False, "label": "current",
    }, sec["freshness"]

    # 4 days old is stale, whatever order upstream returns the reports in.
    sec = _health_section(["2026-11-04", "2026-11-03"])
    assert sec["data"] == []
    assert sec["freshness"] == {
        "latest_report_date": "2026-11-04", "age_days": 4, "stale": True,
        "label": "STALE: latest Looki health report is 2026-11-04, 4 days before "
                 "2026-11-08; not observed for this day",
    }, sec["freshness"]

    # No report in the window (one exists just before it).
    sec = _health_section(["2026-10-24"])
    assert sec["data"] == []
    assert sec["freshness"] == {
        "latest_report_date": None, "age_days": None, "stale": True,
        "label": "STALE: no Looki health report from 2026-10-25 through "
                 "2026-11-08; not observed for this day",
    }, sec["freshness"]

    # A malformed upstream date is ignored; it never fails the call.
    sec = _health_section(["2026-11-00", "2026-10-30"])
    assert sec["freshness"]["latest_report_date"] == "2026-10-30", sec["freshness"]

    # An unpadded date is normalized before it is matched against reports.
    sec = _health_section(["2026-11-08"], date="2026-11-8")
    assert sec["data"] == [_report("2026-11-08")]

    # Upstream 500: the error path is unchanged and the section is stale.
    sec = _health_section(None)
    assert "error" in sec and "data" not in sec, sec
    assert sec["freshness"] == {
        "latest_report_date": None, "age_days": None, "stale": True,
        "label": "STALE: Looki health reports could not be fetched; "
                 "not observed for this day",
    }, sec["freshness"]


def main() -> int:
    async def day(tools):
        return await tools["get_day_context"]("2026-11-08")

    out = json.loads(_run_tool(day))
    assert out["date"] == "2026-11-08"
    secs = out["sections"]
    assert secs["moments"]["source"] == "moments"
    assert secs["moments"]["data"][0]["audio_summary"]["text"] == LONG_TEXT
    assert secs["daily_summary"]["source"] == "summaries:daily"
    assert secs["daily_summary"]["data"][0]["summary"] == LONG_TEXT
    # Failure isolation: health ingredient 500s, its section carries the
    # error and the rest of the call still succeeds.
    assert secs["health_report"]["source"] == "health_reports"
    assert "error" in secs["health_report"], secs["health_report"]
    assert secs["journals"]["source"] == "journals"
    assert secs["journals"]["data"]["entry_count"] == 1
    assert secs["journals"]["data"]["entries"][0]["content"] == LONG_TEXT

    check_health_freshness()

    async def personal(tools):
        return await tools["get_personal_context"]()

    out2 = json.loads(_run_tool(personal))
    secs2 = out2["sections"]
    assert secs2["memory_overview"]["data"]["summaries"]["identity"] == LONG_TEXT
    assert secs2["latest_daily_summary"]["data"]["summary"] == LONG_TEXT
    # Latest weekly = the item with the greatest on_date (the window end).
    assert secs2["latest_weekly_summary"]["data"]["summary"] == LONG_TEXT
    assert secs2["latest_weekly_summary"]["data"]["on_date"] == out2["as_of"]

    async def bad_date(tools):
        return await tools["get_day_context"]("not-a-date")

    assert _run_tool(bad_date).startswith("Error:")

    # get_range_timeline (OB-71683): per-day sections in an insight
    # envelope with budget meta; index spine vs summary content.
    async def range_index(tools):
        return await tools["get_range_timeline"]("2026-11-07", "2026-11-08")

    out3 = json.loads(_run_tool(range_index))
    assert out3["meta"]["days_scanned"] == 2
    assert out3["meta"]["calls_used"] == 3, out3["meta"]
    assert out3["meta"]["capped"] is None
    rdays = {d["date"]: d["sections"] for d in out3["data"]["days"]}
    assert rdays["2026-11-08"]["daily_summary"]["data"][0]["summary"] == LONG_TEXT
    assert rdays["2026-11-07"]["moments"]["data"]["count"] == 1
    assert rdays["2026-11-08"]["moments"]["data"]["count"] == 0
    assert rdays["2026-11-07"]["moments"]["data"]["partial"] is False
    assert rdays["2026-11-07"]["journals"]["data"]["entry_count"] == 1
    assert "content" not in rdays["2026-11-07"]["journals"]["data"]["entries"][0]

    async def range_summary(tools):
        return await tools["get_range_timeline"]("2026-11-07", "2026-11-08", mode="summary")

    out4 = json.loads(_run_tool(range_summary))
    rdays4 = {d["date"]: d["sections"] for d in out4["data"]["days"]}
    assert rdays4["2026-11-07"]["journals"]["data"]["entries"][0]["content"] == LONG_TEXT

    async def range_over_cap(tools):
        return await tools["get_range_timeline"]("2026-11-01", "2026-11-15")

    assert "capped at 14 days" in _run_tool(range_over_cap)

    print("PASS composites (labeled sections, failure isolation, health freshness, latest-item selection, date validation)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
