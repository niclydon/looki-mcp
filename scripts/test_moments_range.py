"""Verify get_moments_in_range and the search_moments cursor argument (OB-71680).

Offline, in the style of scripts/test_moment_files_pagination.py: a stub
client records the wire request and returns a canned envelope, so the tests
assert the exact query params each tool sends and that the paginated page
shape ({items, has_more, next_cursor}) passes through with moment
audio_summary normalization applied.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from looki_mcp.tools import moments  # noqa: E402


class _Response:
    def __init__(self, data):
        self._data = data

    def raise_for_status(self):
        pass

    def json(self):
        return {"code": 0, "detail": "ok", "data": self._data}


class _Client:
    def __init__(self, data):
        self.data = data
        self.requests = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def get(self, path, params=None):
        self.requests.append((path, params))
        return _Response(self.data)


class _Mcp:
    def __init__(self):
        self.tools = {}

    def tool(self, fn):
        self.tools[fn.__name__] = fn
        return fn


def _setup(data):
    client = _Client(data)
    moments.get_client = lambda: client
    mcp = _Mcp()
    moments.register_moments_tools(mcp)
    return client, mcp.tools


def main() -> int:
    page = {
        "items": [
            {
                "id": "m1",
                "title": "Coffee run",
                "start_time": "2026-12-22T08:00:00-05:00",
                "end_time": "2026-12-22T08:30:00-05:00",
                "audio_summary": "walked to the cafe",
            }
        ],
        "has_more": True,
        "next_cursor": "nc-1",
    }

    # --- get_moments_in_range: defaults, no cursor key sent ---
    client, tools = _setup(page)
    result = json.loads(asyncio.run(tools["get_moments_in_range"]("2026-12-20", "2026-12-22")))
    assert client.requests == [
        ("/moments", {"start_date": "2026-12-20", "end_date": "2026-12-22", "limit": 20, "sort": "desc"})
    ], client.requests
    assert result["has_more"] is True and result["next_cursor"] == "nc-1"
    assert result["items"][0]["id"] == "m1"
    assert result["items"][0]["audio_summary"] == {
        "text": "walked to the cafe",
        "topics": [],
        "truncated": False,
    }, result["items"][0]["audio_summary"]
    print("PASS get_moments_in_range defaults + page shape passthrough")

    # --- get_moments_in_range: cursor round-trip params ---
    client, tools = _setup(page)
    asyncio.run(tools["get_moments_in_range"]("2026-12-01", "2026-12-22", limit=5, cursor="nc-1", sort="asc"))
    assert client.requests == [
        (
            "/moments",
            {
                "start_date": "2026-12-01",
                "end_date": "2026-12-22",
                "limit": 5,
                "sort": "asc",
                "cursor": "nc-1",
            },
        )
    ], client.requests
    print("PASS get_moments_in_range sends cursor/limit/sort")

    # --- get_moments_in_range: validation never reaches the wire ---
    client, tools = _setup(page)
    for bad in (0, 101):
        out = asyncio.run(tools["get_moments_in_range"]("2026-12-20", "2026-12-22", limit=bad))
        assert out == "Error: limit must be between 1 and 100.", out
    out = asyncio.run(tools["get_moments_in_range"]("2026-12-20", "2026-12-22", sort="sideways"))
    assert out == "Error: sort must be 'asc' or 'desc'.", out
    assert client.requests == [], client.requests
    print("PASS get_moments_in_range validates limit and sort")

    # --- search_moments: legacy page mode unchanged ---
    client, tools = _setup(page)
    asyncio.run(tools["search_moments"]("coffee"))
    assert client.requests == [
        ("/moments/search", {"query": "coffee", "page_size": 10, "page": 1})
    ], client.requests
    print("PASS search_moments page mode unchanged")

    # --- search_moments: cursor wins over page ---
    client, tools = _setup(page)
    result = json.loads(
        asyncio.run(
            tools["search_moments"](
                "coffee",
                start_date="2026-12-01",
                end_date="2026-12-22",
                page=5,
                page_size=1,
                cursor="sc-2",
            )
        )
    )
    assert client.requests == [
        (
            "/moments/search",
            {
                "query": "coffee",
                "limit": 1,
                "cursor": "sc-2",
                "start_date": "2026-12-01",
                "end_date": "2026-12-22",
            },
        )
    ], client.requests
    assert "page" not in client.requests[0][1]
    assert "page_size" not in client.requests[0][1]
    assert result["next_cursor"] == "nc-1"
    print("PASS search_moments cursor wins over page, next_cursor surfaces")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
