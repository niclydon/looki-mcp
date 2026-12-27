"""Composite context tools: get_day_context, get_personal_context,
get_range_timeline.

These composites assemble the per-record tools into the two grains agents
actually ask for: one day, and the standing personal context. Every
section is labeled with its source record type, and a failing ingredient
surfaces as that section's `error` — it never fails the whole call.
All ingredient calls go through the governed client on one connection;
section content is returned in full (Looki content is never truncated).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable

from fastmcp import FastMCP

from looki_mcp.audio_summary import normalize_moment_payload
from looki_mcp.client import format_error, get_client, governed_get, unwrap
from looki_mcp.tools.convenience import _today_local
from looki_mcp.insight.envelope import render
from looki_mcp.tools.health import _fetch_health_reports
from looki_mcp.tools.journals import (
    _date_prefix,
    _flat_params,
    _flatten_buckets,
    _journals_for_date,
    _shape_entry,
    normalize_date,
)
from looki_mcp.tools.summaries import _fetch_summaries
from looki_mcp.tools.summaries import _windows as _summary_windows


async def _section(source: str, make: Callable[[], Awaitable[Any]]) -> dict:
    """Runs one ingredient, isolating its failure to its own section."""
    try:
        return {"source": source, "data": await make()}
    except Exception as exc:
        return {"source": source, "error": format_error(exc)}


def _latest_item(items: list, key: str = "on_date") -> Any:
    """Picks the item with the greatest key value (ISO dates sort as text)."""
    dated = [i for i in items if isinstance(i, dict) and i.get(key)]
    if not dated:
        return None
    return max(dated, key=lambda i: str(i[key]))


# Health freshness (OB-71716): Looki can stop generating health reports for
# days at a time, and an empty day looks the same as a day with nothing to
# report. get_day_context therefore looks back this many days in one governed
# call (inside the endpoint's 30-day window) and labels the section STALE when
# the latest report is more than _HEALTH_STALE_AFTER_DAYS older than the date.
_HEALTH_LOOKBACK_DAYS = 14
_HEALTH_STALE_AFTER_DAYS = 3


def _days_before(date: str, days: int) -> str:
    return (datetime.strptime(date, "%Y-%m-%d") - timedelta(days=days)).strftime("%Y-%m-%d")


def _health_freshness(date: str, latest: str | None) -> dict:
    """Says how old the latest health report is, relative to the asked date."""
    if latest is None:
        return {
            "latest_report_date": None,
            "age_days": None,
            "stale": True,
            "label": (
                "STALE: no Looki health report from "
                f"{_days_before(date, _HEALTH_LOOKBACK_DAYS)} through {date}; "
                "not observed for this day"
            ),
        }
    age = (datetime.strptime(date, "%Y-%m-%d") - datetime.strptime(latest, "%Y-%m-%d")).days
    stale = age > _HEALTH_STALE_AFTER_DAYS
    return {
        "latest_report_date": latest,
        "age_days": age,
        "stale": stale,
        "label": (
            f"STALE: latest Looki health report is {latest}, {age} days before "
            f"{date}; not observed for this day"
            if stale
            else "current"
        ),
    }


async def _health_section(client: Any, date: str) -> dict:
    """The asked day's health reports, plus the freshness of the latest one."""

    async def fetch() -> Any:
        payload = await _fetch_health_reports(
            client, _days_before(date, _HEALTH_LOOKBACK_DAYS), date
        )
        return payload["items"]

    section = await _section("health_reports", fetch)
    if "error" in section:
        section["freshness"] = {
            "latest_report_date": None,
            "age_days": None,
            "stale": True,
            "label": (
                "STALE: Looki health reports could not be fetched; "
                "not observed for this day"
            ),
        }
        return section
    # normalize_date drops a malformed upstream date instead of raising on it.
    by_day = [
        (normalize_date(_date_prefix(i.get("date"))), i)
        for i in section["data"]
        if isinstance(i, dict)
    ]
    latest = max((day for day, _ in by_day if day and day <= date), default=None)
    section["data"] = [item for day, item in by_day if day == date]
    section["freshness"] = _health_freshness(date, latest)
    return section


# get_range_timeline budget (OB-71683): a hard 14-day range cap, and each
# paginated source is fetched once for the whole range with a page budget,
# so the worst case is 2 summary windows + 6 moments pages + 6 journals
# pages = 14 governed calls. A source that stops on its page budget is
# labelled partial per section and capped="budget" in the envelope meta.
_RANGE_MAX_DAYS = 14
_RANGE_MAX_PAGES = 6
_RANGE_PAGE_LIMIT = 100


def _moment_day(item: dict) -> str | None:
    """Derives a moment's calendar day from its date or start_time prefix."""
    return _date_prefix(item.get("date")) or _date_prefix(item.get("start_time"))


def _shape_moment(item: dict, mode: str) -> dict:
    """Shapes a normalized moment for get_range_timeline.

    `summary` keeps the normalized record in full; `index` keeps only the
    id/title/time spine, mirroring the journals _shape_entry index mode.
    """
    if mode == "summary":
        return item
    return {
        "id": item.get("id"),
        "title": item.get("title"),
        "date": item.get("date"),
        "start_time": item.get("start_time"),
        "end_time": item.get("end_time"),
    }


def register_composite_tools(mcp: FastMCP) -> None:
    @mcp.tool
    async def get_day_context(date: str) -> str:
        """
        Returns everything Looki recorded about one date in a single call,
        as labeled sections by source record type:

        - moments: the day's moments at index level (id/title/time spine
          with normalized audio_summary), as in get_moments_by_date.
        - daily_summary: the day's life summary (summaries, type=daily).
        - health_report: the day's health report items (health-reports),
          plus `freshness` = {latest_report_date, age_days, stale, label}
          for the latest report in the 14 days up to the date. `stale` is
          true when that report is more than 3 days older than the date,
          when there is none, or when the fetch failed. Show the label
          when stale; never present a stale section as observed fact.
        - journals: the day's journal entries in summary mode, as in
          get_journals_by_date (flat-mode date query: at most 6 pages
          within the date; `scan_capped` flags a truncated result).

        A section that fails upstream carries its own `error` instead of
        failing the whole call. Section content is in full.

        Args:
            date: The date, YYYY-MM-DD (unpadded month/day accepted).
        """
        normalized = normalize_date(date)
        if normalized is None:
            return "Error: date must be in YYYY-MM-DD format."
        date = normalized
        async with get_client() as client:

            async def moments_section() -> Any:
                response = await governed_get(client, "/moments", params={"on_date": date})
                data = unwrap(response)
                return normalize_moment_payload(data, summary=True)

            async def summary_section() -> Any:
                payload = await _fetch_summaries(client, date, date, "daily")
                return payload["items"]

            async def journals_section() -> Any:
                entries, _pages, capped = await _journals_for_date(client, date)
                return {
                    "entry_count": len(entries),
                    "entries": [_shape_entry(e, "summary") for e in entries],
                    "scan_capped": capped,
                }

            sections = {
                "moments": await _section("moments", moments_section),
                "daily_summary": await _section("summaries:daily", summary_section),
                "health_report": await _health_section(client, date),
                "journals": await _section("journals", journals_section),
            }
        return json.dumps({"date": date, "sections": sections}, indent=2)

    @mcp.tool
    async def get_range_timeline(
        start_date: str, end_date: str, mode: str = "index"
    ) -> str:
        """
        Returns a per-day timeline over a date range in a single call, as
        an insight envelope ({data, narrative, meta}): data.days holds one
        entry per date in the range, each with labeled sections by source
        record type:

        - daily_summary: the day's life summary (summaries, type=daily),
          in full.
        - moments: the day's moments from the range mode of GET /moments,
          paginated once for the whole range and grouped by day.
        - journals: the day's journal entries from the flat mode of
          GET /journals, paginated once for the whole range and grouped
          by day.

        `mode` shapes the moments and journals sections: "index" (default)
        returns an id/title/time spine with no content; "summary" returns
        the full shaped records, as in get_day_context. The daily summary
        is a single prose record per day and is always returned in full.

        Budget: the range is hard-capped at 14 days. Moments pagination
        stops after 6 pages and journals pagination after 6 pages; when a
        source stops early its per-day sections carry partial=true /
        scan_capped=true and the envelope meta reports capped="budget"
        with the governed calls_used count — partial coverage is always
        labelled, never silently truncated. A source that fails upstream
        carries its own `error` in every day's section for that source
        instead of failing the whole call.

        Args:
            start_date: Range start, YYYY-MM-DD (unpadded accepted).
            end_date: Range end, YYYY-MM-DD (inclusive, unpadded accepted).
            mode: "index" (default) or "summary".
        """
        if mode not in ("index", "summary"):
            return "Error: mode must be 'index' or 'summary'."
        start_norm = normalize_date(start_date)
        end_norm = normalize_date(end_date)
        if start_norm is None or end_norm is None:
            return "Error: start_date and end_date must be in YYYY-MM-DD format."
        start_dt = datetime.strptime(start_norm, "%Y-%m-%d")
        end_dt = datetime.strptime(end_norm, "%Y-%m-%d")
        if start_dt > end_dt:
            return "Error: start_date must be on or before end_date."
        day_count = (end_dt - start_dt).days + 1
        if day_count > _RANGE_MAX_DAYS:
            return (
                f"Error: range spans {day_count} days; get_range_timeline is "
                f"capped at {_RANGE_MAX_DAYS} days per call. Split the range "
                "into smaller calls."
            )
        dates = [
            (start_dt + timedelta(days=i)).strftime("%Y-%m-%d")
            for i in range(day_count)
        ]
        calls_used = 0
        budget_capped = False
        async with get_client() as client:

            async def summaries_fetch() -> dict[str, list]:
                nonlocal calls_used
                payload = await _fetch_summaries(
                    client, start_norm, end_norm, "daily"
                )
                calls_used += len(_summary_windows(start_dt, end_dt))
                grouped: dict[str, list] = {d: [] for d in dates}
                for item in payload["items"]:
                    if isinstance(item, dict) and item.get("on_date") in grouped:
                        grouped[item["on_date"]].append(item)
                return grouped

            async def moments_fetch() -> tuple[dict[str, list], bool]:
                nonlocal calls_used, budget_capped
                grouped_m: dict[str, list] = {d: [] for d in dates}
                cursor: str | None = None
                pages = 0
                capped = False
                while pages < _RANGE_MAX_PAGES:
                    params: dict[str, Any] = {
                        "start_date": start_norm,
                        "end_date": end_norm,
                        "limit": _RANGE_PAGE_LIMIT,
                        "sort": "asc",
                    }
                    if cursor is not None:
                        params["cursor"] = cursor
                    response = await governed_get(client, "/moments", params=params)
                    calls_used += 1
                    pages += 1
                    data = unwrap(response)
                    if isinstance(data, list):
                        page_items, has_more, next_cursor = data, False, None
                    elif isinstance(data, dict):
                        page_items = data.get("items") or []
                        has_more = bool(data.get("has_more"))
                        next_cursor = data.get("next_cursor")
                    else:
                        page_items, has_more, next_cursor = [], False, None
                    for item in normalize_moment_payload(page_items, summary=True):
                        if not isinstance(item, dict):
                            continue
                        day = _moment_day(item)
                        if day in grouped_m:
                            grouped_m[day].append(_shape_moment(item, mode))
                    if not has_more:
                        break
                    if not next_cursor or next_cursor == cursor:
                        capped = True
                        break
                    cursor = next_cursor
                else:
                    capped = True
                if capped:
                    budget_capped = True
                return grouped_m, capped

            async def journals_fetch() -> tuple[dict[str, list], bool]:
                nonlocal calls_used, budget_capped
                grouped_j: dict[str, list] = {d: [] for d in dates}
                cursor_j: str | None = None
                pages_j = 0
                capped_j = False
                while pages_j < _RANGE_MAX_PAGES:
                    params_j = _flat_params(
                        start_date=start_norm,
                        end_date=end_norm,
                        cursor=cursor_j,
                        sort="asc",
                    )
                    response = await governed_get(
                        client, "/journals", params=params_j
                    )
                    calls_used += 1
                    pages_j += 1
                    data = unwrap(response)
                    for entry in _flatten_buckets(data):
                        day = _date_prefix(entry.get("date")) or _date_prefix(
                            entry.get("bucket_date")
                        )
                        if day in grouped_j:
                            grouped_j[day].append(_shape_entry(entry, mode))
                    has_more = data.get("has_more") if isinstance(data, dict) else False
                    next_cursor = (
                        data.get("next_cursor") if isinstance(data, dict) else None
                    )
                    if not has_more:
                        break
                    if not next_cursor or next_cursor == cursor_j:
                        capped_j = True
                        break
                    cursor_j = next_cursor
                else:
                    capped_j = True
                if capped_j:
                    budget_capped = True
                return grouped_j, capped_j

            summaries_grouped = await _section("summaries:daily", summaries_fetch)
            moments_grouped = await _section("moments", moments_fetch)
            journals_grouped = await _section("journals", journals_fetch)

        days_out = []
        for day in dates:
            sections: dict[str, Any] = {}
            if "error" in summaries_grouped:
                sections["daily_summary"] = {
                    "source": "summaries:daily",
                    "error": summaries_grouped["error"],
                }
            else:
                sections["daily_summary"] = {
                    "source": "summaries:daily",
                    "data": summaries_grouped["data"][day],
                }
            if "error" in moments_grouped:
                sections["moments"] = {
                    "source": "moments",
                    "error": moments_grouped["error"],
                }
            else:
                m_items, m_capped = moments_grouped["data"]
                sections["moments"] = {
                    "source": "moments",
                    "data": {
                        "items": m_items[day],
                        "count": len(m_items[day]),
                        "partial": m_capped,
                        "capped": "budget" if m_capped else None,
                    },
                }
            if "error" in journals_grouped:
                sections["journals"] = {
                    "source": "journals",
                    "error": journals_grouped["error"],
                }
            else:
                j_items, j_capped = journals_grouped["data"]
                sections["journals"] = {
                    "source": "journals",
                    "data": {
                        "entry_count": len(j_items[day]),
                        "entries": j_items[day],
                        "scan_capped": j_capped,
                        "partial": j_capped,
                    },
                }
            days_out.append({"date": day, "sections": sections})
        data_out = {
            "start_date": start_norm,
            "end_date": end_norm,
            "mode": mode,
            "days": days_out,
        }
        meta = {
            "calls_used": calls_used,
            "days_scanned": day_count,
            "capped": "budget" if budget_capped else None,
        }
        return render(data_out, narrative=None, meta=meta)


    @mcp.tool
    async def get_personal_context() -> str:
        """
        Returns the user's standing Looki context in a single call, as
        labeled sections by source record type:

        - memory_overview: the consolidated context summary (identity,
          lifestyle, traits, interests, relationships, current
          experiences, Looki preferences) plus its updated_at.
        - latest_daily_summary: the most recent daily life summary in
          the last 7 days (or null when none exists in that window).
        - latest_weekly_summary: the most recent weekly life summary in
          the last 28 days (or null when none exists in that window).

        "Recent" windows end today in the server's configured timezone
        (LOOKI_USER_TIMEZONE, else UTC). A section that fails upstream
        carries its own `error` instead of failing the whole call.
        Section content is in full.
        """
        today = _today_local()
        today_dt = datetime.strptime(today, "%Y-%m-%d")
        daily_start = (today_dt - timedelta(days=6)).strftime("%Y-%m-%d")
        weekly_start = (today_dt - timedelta(days=27)).strftime("%Y-%m-%d")
        async with get_client() as client:

            async def overview_section() -> Any:
                response = await governed_get(client, "/memory/overview")
                return unwrap(response)

            async def daily_section() -> Any:
                payload = await _fetch_summaries(client, daily_start, today, "daily")
                return _latest_item(payload["items"])

            async def weekly_section() -> Any:
                payload = await _fetch_summaries(client, weekly_start, today, "weekly")
                return _latest_item(payload["items"])

            sections = {
                "memory_overview": await _section("memory_overview", overview_section),
                "latest_daily_summary": await _section("summaries:daily", daily_section),
                "latest_weekly_summary": await _section("summaries:weekly", weekly_section),
            }
        return json.dumps({"as_of": today, "sections": sections}, indent=2)
