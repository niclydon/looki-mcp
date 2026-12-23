"""Per-shape API window walkers. The Looki endpoints do NOT share a pagination
contract (bare lists with no cursor; /files uses cursor_id; /journals uses the
documented flat mode with an opaque cursor over a start_date/end_date window;
/search is page-based). So this exposes one walker PER shape rather than a
single leaky abstraction. Every networked walk routes through
client.governed_get (rate governor + 429 backoff) and reports calls_used
+ capped ("budget" when max_calls is hit).
"""
from __future__ import annotations
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from looki_mcp.client import governed_get, unwrap


def iter_dates(start: str, end: str) -> list[str]:
    d0 = date.fromisoformat(start)
    d1 = date.fromisoformat(end)
    out, d = [], d0
    while d <= d1:
        out.append(d.isoformat())
        d += timedelta(days=1)
    return out


async def walk_files(client: httpx.AsyncClient, moment_id: str, *, max_calls: int) -> dict:
    items: list[Any] = []
    cursor, calls, capped = None, 0, None
    while True:
        if calls >= max_calls:
            capped = "budget"
            break
        params = {"limit": 100}
        if cursor:
            params["cursor"] = cursor
        resp = await governed_get(client, f"/moments/{moment_id}/files", params=params)
        calls += 1
        data = unwrap(resp) or {}
        items.extend(data.get("items", []) if isinstance(data, dict) else [])
        cursor = data.get("next_cursor") if isinstance(data, dict) else None
        if not (isinstance(data, dict) and data.get("has_more") and cursor):
            break
    return {"items": items, "calls_used": calls, "capped": capped}


async def walk_journals(
    client: httpx.AsyncClient,
    *,
    max_days: int,
    max_calls: int,
    start_date: str | None = None,
    end_date: str | None = None,
) -> dict:
    """Walks the journals feed in documented flat mode over a date window.

    The window is [start_date, end_date]; when either bound is omitted it is
    derived from the other bound and `max_days` (a window of `max_days`
    calendar days ending at end_date, defaulting to today UTC). Pages are
    followed via the opaque `next_cursor` at limit=100, newest first, until
    the window is exhausted or `max_calls` is hit (capped="budget").

    Returns {"items": [flat entries], "calls_used": n, "capped": ...}.
    Items are the flat entries themselves (OB-71679); callers no longer
    receive day buckets.
    """
    if end_date is None:
        end_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if start_date is None:
        end = date.fromisoformat(end_date)
        start_date = (end - timedelta(days=max(0, max_days - 1))).isoformat()
    items: list[Any] = []
    cursor, calls, capped = None, 0, None
    while True:
        if calls >= max_calls:
            capped = "budget"
            break
        params: dict[str, Any] = {
            "start_date": start_date,
            "end_date": end_date,
            "limit": 100,
            "sort": "desc",
        }
        if cursor:
            params["cursor"] = cursor
        resp = await governed_get(client, "/journals", params=params)
        calls += 1
        data = unwrap(resp) or {}
        items.extend(data.get("items", []) if isinstance(data, dict) else [])
        cursor = data.get("next_cursor") if isinstance(data, dict) else None
        if not (isinstance(data, dict) and data.get("has_more") and cursor):
            break
    return {"items": items, "calls_used": calls, "capped": capped}


async def page_search(client: httpx.AsyncClient, query: str, *, start_date: str | None = None,
                      end_date: str | None = None, max_pages: int, page_size: int = 20) -> dict:
    items: list[Any] = []
    page, calls, capped = 1, 0, None
    while True:
        if calls >= max_pages:
            capped = "budget"
            break
        params: dict = {"query": query, "page": page, "page_size": page_size}
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        resp = await governed_get(client, "/moments/search", params=params)
        calls += 1
        data = unwrap(resp) or {}
        items.extend(data.get("items", []) if isinstance(data, dict) else [])
        if not (isinstance(data, dict) and data.get("has_more")):
            break
        page += 1
    return {"items": items, "calls_used": calls, "capped": capped}
