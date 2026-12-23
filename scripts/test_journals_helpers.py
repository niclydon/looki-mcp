"""Unit tests for the pure journals reshaping helpers (no server, no .env).

Covers the entry normalization (legacy day-buckets AND the documented flat
mode, OB-71679) and the index/summary/full shaping that the journals tools
depend on. These are the highest-risk pieces (a single date can yield
multiple day-groups, and flat pages must be regrouped client-side without
splitting a day), so they're tested in isolation.

Run: .venv/bin/python scripts/test_journals_helpers.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from looki_mcp.tools.journals import (  # noqa: E402
    _bucket_count,
    _by_type_counts,
    _collect_journal_days,
    _flat_params,
    _flatten_buckets,
    _media_category,
    _shape_entry,
)


# --- fixtures ---------------------------------------------------------------

def _entry(eid, etype, *, title=None, description="d", content=None, media=0, date="2026-06-18", start_date=None):
    items = []
    for i in range(media):
        # BOTH source and thumbnail carry a short-lived JWT — neither may leak in
        # summary mode (regression guard for the thumbnail-url leak).
        items.append({
            "source": {
                "temporary_url": f"https://user.file.devo.looki.ai/u/processed/user_event_diary_image/{eid}-{i}.jpg?x-looki-token=SRC_SECRET",
                "media_type": "IMAGE",
            },
            "thumbnail": {
                "temporary_url": f"https://user.file.devo.looki.ai/u/processed/user_event_diary_image/{eid}-{i}_thumb.jpg?x-looki-token=THUMB_SECRET",
                "media_type": "IMAGE",
            },
        })
    return {
        "id": eid,
        "type": etype,
        "title": title,
        "description": description,
        "content": content,
        "media_items": items,
        "date": date,
        "start_date": start_date,
        "tz": "-04:00",
        "recorded_at": f"{date}T12:00:00-04:00",
        "created_at": f"{date}T12:05:00-04:00",
    }


# A multi-day STORYBOARD bucket + a regular single-day bucket (5 DIARY + 1 DIETARY + 1 YESTERDAY_RECAP)
LONG = "x" * 2000
FEED = {
    "items": [
        {
            "date": "2026-06-18",
            "start_date": "2026-06-17",
            "journals": [_entry("sb1", "STORYBOARD", title="Big Day", content=None, media=1, date="2026-06-18", start_date="2026-06-17")],
        },
        {
            "date": "2026-06-18",
            "start_date": None,
            "journals": [
                _entry("di1", "DIARY", description="store run", content="store run", media=1),
                _entry("di2", "DIARY", media=0),
                _entry("di3", "DIARY", media=1),
                _entry("di4", "DIARY", media=0),
                _entry("di5", "DIARY", media=1),
                _entry("dt1", "DIETARY", title="Lunch", content=LONG, media=1),
                _entry("yr1", "YESTERDAY_RECAP", content=LONG, media=0),
            ],
        },
    ],
    "next_cursor_id": "2026-06-17",
    "has_more": True,
}

failures: list[str] = []


def check(cond: bool, msg: str) -> None:
    if not cond:
        failures.append(msg)
        print(f"  FAIL: {msg}")
    else:
        print(f"  ok: {msg}")


def main() -> int:
    print("test _flatten_buckets")
    flat = _flatten_buckets(FEED)
    check(len(flat) == 8, f"flattens 1 storyboard + 7 day entries -> 8 (got {len(flat)})")
    check(all("bucket_date" in e for e in flat), "every flattened entry is annotated with bucket_date")
    sb = next(e for e in flat if e["id"] == "sb1")
    check(sb["bucket_date"] == "2026-06-18" and sb["bucket_start_date"] == "2026-06-17",
          "multi-day storyboard keeps bucket date + start_date")

    # tolerate a bare-list DayBucket[] response
    bare = FEED["items"]
    check(len(_flatten_buckets(bare)) == 8, "tolerates a bare DayBucket[] (by_date shape)")
    # tolerate junk
    check(_flatten_buckets(None) == [] and _flatten_buckets("nope") == [], "non-dict/list input -> []")
    check(_flatten_buckets({"items": []}) == [], "empty items -> []")

    print("test _by_type_counts")
    counts = _by_type_counts(flat)
    check(counts.get("DIARY") == 5 and counts.get("DIETARY") == 1
          and counts.get("YESTERDAY_RECAP") == 1 and counts.get("STORYBOARD") == 1,
          f"counts entries by type (got {counts})")

    print("test _shape_entry index")
    idx = _shape_entry(flat[0], "index")
    check(set(idx.keys()) >= {"id", "type", "title", "date", "has_media"}, "index has the spine keys")
    check("content" not in idx and "description" not in idx, "index drops content AND description")
    check(idx["has_media"] is True and idx["media_count"] == 1, "index reports media presence/count without URLs")

    print("test _shape_entry summary")
    dietary = next(e for e in flat if e["id"] == "dt1")
    summ = _shape_entry(dietary, "summary")
    check(summ.get("description") == "d", "summary includes description")
    check(summ.get("content") == LONG and summ.get("content_truncated") is False,
          "summary returns long content in full and never flags truncation")
    blob = repr(summ)
    check("SRC_SECRET" not in blob and "THUMB_SECRET" not in blob and "x-looki-token" not in blob,
          "summary never leaks a short-lived JWT (source OR thumbnail temporary_url)")
    check("thumbnail_url" not in blob, "summary drops the thumbnail_url key entirely")
    check(summ["media"][0].get("has_thumbnail") is True, "summary flags has_thumbnail without exposing the URL")
    check("user_event_diary_image" in blob, "summary surfaces the media category (cheap, URL-free)")

    print("test _shape_entry summary on null-content type")
    sb_summ = _shape_entry(sb, "summary")
    check(sb_summ.get("content") is None and sb_summ.get("content_truncated") is False,
          "STORYBOARD (content=null) -> content None, not truncated")

    print("test _shape_entry full = raw passthrough")
    full = _shape_entry(dietary, "full")
    check(full.get("content") == LONG, "full keeps verbatim untruncated content")

    print("test flat mode (OB-71679)")
    flat_feed = {
        "items": [
            _entry("f1", "DIARY", content="one", date="2026-06-18"),
            _entry("f2", "MOMENT_TEXT", content="two", date="2026-06-18"),
            _entry("f3", "DIARY", content="three", date="2026-06-17"),
        ],
        "next_cursor": "opaque-abc",
        "has_more": True,
    }
    flat = _flatten_buckets(flat_feed)
    check([e["id"] for e in flat] == ["f1", "f2", "f3"], "flat items pass through as entries")
    check(all(e["bucket_date"] == e["date"] for e in flat), "flat entries get bucket_date from their own date")
    check(_bucket_count(flat_feed) == 2, f"flat feed regroups to 2 day-groups (got {_bucket_count(flat_feed)})")
    params = _flat_params(start_date="2026-06-01", end_date="2026-06-18", cursor="opaque-abc", sort="asc")
    check(params == {"limit": 100, "sort": "asc", "start_date": "2026-06-01", "end_date": "2026-06-18", "cursor": "opaque-abc"},
          f"_flat_params builds the documented param set (got {params})")

    print("test _collect_journal_days day-boundary trimming + resume")
    import asyncio as _asyncio

    import httpx as _httpx

    def _flat_page(entries, cursor, has_more):
        return _httpx.Response(200, json={"code": 0, "detail": "ok", "data": {
            "items": entries, "next_cursor": cursor, "has_more": has_more}})

    pages = {
        None: _flat_page([_entry("a", "DIARY", date="2026-06-18"), _entry("b", "DIARY", date="2026-06-17")], "c1", True),
        "c1": _flat_page([_entry("c", "DIARY", date="2026-06-16"), _entry("d", "DIARY", date="2026-06-15")], None, False),
    }

    async def _collect():
        async with _httpx.AsyncClient(transport=_httpx.MockTransport(
                lambda req: pages[req.url.params.get("cursor")]), base_url="https://x") as client:
            return await _collect_journal_days(client, max_days=3)

    collected = _asyncio.run(_collect())
    check([e["id"] for e in collected["entries"]] == ["a", "b", "c"],
          f"overflow day dropped whole (got {[e['id'] for e in collected['entries']]})")
    check(collected["next_cursor_date"] == "2026-06-15" and collected["has_more"] is True,
          f"resume date is the first unreturned date (got {collected['next_cursor_date']})")
    check(collected["days_covered"] == 3 and collected["pages_fetched"] == 2, "days/pages counted")

    async def _collect_all():
        async with _httpx.AsyncClient(transport=_httpx.MockTransport(
                lambda req: pages[req.url.params.get("cursor")]), base_url="https://x") as client:
            return await _collect_journal_days(client, max_days=31)

    collected_all = _asyncio.run(_collect_all())
    check(collected_all["reached_end"] is True and collected_all["next_cursor_date"] is None,
          "exhausted feed -> reached_end, no resume date")
    check(len(collected_all["entries"]) == 4, "all entries collected when days allow")

    print("test _media_category")
    check(_media_category("https://h/u/processed/dietary_image/123.jpg?x=y") == "dietary_image",
          "extracts /processed/<category>/ from a media URL")
    check(_media_category(None) is None and _media_category("nope") is None, "bad URL -> None")

    print()
    if failures:
        print(f"FAILED ({len(failures)})")
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
