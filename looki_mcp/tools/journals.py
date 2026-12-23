"""Journals tools: the written layer of Looki memory.

The Looki `/journals` family exposes AI-generated long-form text recaps (diary
summaries, dietary/meeting analysis) plus a new class of AI-generated images.
Unlike `/moments` (raw captured media), journal entries are consumed from the
documented FLAT paginated mode of GET /journals
(`start_date` / `end_date` / `limit` / `cursor` / `sort`), which returns flat
entries plus an opaque `next_cursor` (OB-71679, Dec 2026). The legacy bucket
mode (per-day buckets paged by a date cursor) is undocumented and no
production code path calls it anymore;
day-grouping and date-based resumability are re-expressed client-side over
flat pages (see `_collect_journal_days`). See journals_api_findings.md for the
validated mapping.

This module holds the four raw endpoint mirrors AND four timezone-aware /
client-side composites (recent, today, backfill, search). The reshaping helpers
(`_flatten_buckets`, `_shape_entry`, `_by_type_counts`) are module-level so they
can be unit-tested without a server (see scripts/test_journals_helpers.py).
`_flatten_buckets` is kept as a compatibility shim: it flattens legacy bucket
fixtures AND passes flat entries through, annotating each with `bucket_date`.

Looki content is never truncated in this server (operator rule, 2026-11-09):
`summary` mode returns entry content in full. Pass `mode="full"` for the
verbatim payload or `mode="index"` for an id/title spine with no content.
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from fastmcp import FastMCP

from looki_mcp import storage
from looki_mcp.client import format_error, get_client, governed_get, unwrap
from looki_mcp.config import get_config
from looki_mcp.tools.convenience import _days_ago_local, _today_local, _today_utc

# Valid values for the `mode` knob shared by every listing/composite tool.
_MODES = {"index", "summary", "full"}
# backfill is the highest-volume call, so it forbids 'full' (the verbatim
# day-bucket shape) — summary mode already carries full entry content, and
# individual entries can be read verbatim with get_journal_entry.
_BACKFILL_MODES = {"index", "summary"}
# Cap the per-object manifest in backfill_journal_media's response so a large
# sweep returns counts + a sample rather than thousands of report dicts.
_BACKFILL_OBJECTS_CAP = 250
# Arbitrary-date lookups use the flat mode's exact date range and page the
# opaque cursor only within that one date, bounded so a pathological feed
# cannot walk unbounded history.
_DATE_SCAN_MAX_PAGES = 6
# Flat-mode page size: GET /journals?limit=100 verified live 2026-12-22
# (returns 100 flat entries). This is the page size for every flat fetch.
_FLAT_LIMIT = 100

# Media temporary_url paths look like /processed/<category>/<file>.jpg — the
# category encodes provenance (dietary_image, user_event_diary_image, etc.).
_PROCESSED_RE = re.compile(r"/processed/([^/]+)/")


def _media_category(url: Any) -> str | None:
    """Extracts the AI-image provenance category from a media temporary_url."""
    if not isinstance(url, str):
        return None
    match = _PROCESSED_RE.search(url)
    return match.group(1) if match else None


def _flatten_buckets(data: Any) -> list[dict]:
    """Normalizes a journals payload into a flat list of entries.

    Compatibility shim covering both feed shapes:

    - Legacy bucket shape: items are per-day buckets
      (`{date, start_date, journals: [...]}`); entries are unwrapped. A single
      calendar date could yield MULTIPLE buckets (e.g. a multi-day STORYBOARD
      plus the single-day bucket).
    - Flat shape (canonical since OB-71679): items ARE the entries; each is
      passed through unchanged apart from the annotations below.

    Each emitted entry is annotated with `bucket_date` / `bucket_start_date`
    (from the bucket, or from the entry's own `date` / `start_date` in flat
    mode) so downstream grouping logic survives either shape. Tolerates the
    feed dict shape (`{items: [...]}`), a bare list, or junk (returns []).
    """
    if isinstance(data, dict):
        items = data.get("items") or []
    elif isinstance(data, list):
        items = data
    else:
        return []

    entries: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("journals"), list):
            bucket_date = item.get("date")
            bucket_start = item.get("start_date")
            for entry in item.get("journals") or []:
                if not isinstance(entry, dict):
                    continue
                annotated = dict(entry)
                annotated["bucket_date"] = bucket_date
                annotated["bucket_start_date"] = bucket_start
                entries.append(annotated)
        else:
            annotated = dict(item)
            annotated.setdefault("bucket_date", item.get("date"))
            annotated.setdefault("bucket_start_date", item.get("start_date"))
            entries.append(annotated)
    return entries


def _flat_params(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = _FLAT_LIMIT,
    cursor: str | None = None,
    sort: str = "desc",
) -> dict[str, str | int]:
    """Builds the documented flat-mode query params for GET /journals."""
    params: dict[str, str | int] = {"limit": limit, "sort": sort}
    if start_date is not None:
        params["start_date"] = start_date
    if end_date is not None:
        params["end_date"] = end_date
    if cursor is not None:
        params["cursor"] = cursor
    return params


async def _fetch_flat_page(
    client: Any,
    params: dict[str, str | int],
    *,
    governed: bool = False,
) -> Any:
    """Fetches one flat-mode page of GET /journals and unwraps the envelope."""
    if governed:
        response = await governed_get(client, "/journals", params=params)
    else:
        response = await client.get("/journals", params=params)
    return unwrap(response)


async def _fetch_flat_range(
    client: Any,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    sort: str = "desc",
    governed: bool = False,
    max_pages: int = 12,
) -> tuple[list[dict], bool, int]:
    """Fetches every flat entry in a date range, following the opaque cursor.

    Returns (entries, reached_end, pages_fetched). `reached_end` is False
    when pagination stopped on the page cap or a stalled/missing cursor
    while upstream still reported more.
    """
    entries: list[dict] = []
    cursor: str | None = None
    pages = 0
    reached_end = False
    while pages < max_pages:
        data = await _fetch_flat_page(
            client,
            _flat_params(start_date=start_date, end_date=end_date, cursor=cursor, sort=sort),
            governed=governed,
        )
        pages += 1
        entries.extend(_flatten_buckets(data))
        has_more = data.get("has_more") if isinstance(data, dict) else False
        next_cursor = data.get("next_cursor") if isinstance(data, dict) else None
        if not has_more:
            reached_end = True
            break
        if not next_cursor or next_cursor == cursor:
            break
        cursor = next_cursor
    return entries, reached_end, pages


async def _collect_journal_days(
    client: Any,
    *,
    max_days: int,
    resume_date: str | None = None,
    sort: str = "desc",
    governed: bool = False,
    max_pages: int = 12,
) -> dict:
    """Collects entries for up to `max_days` distinct days via flat mode.

    Day-grouping is re-expressed client-side: pages are followed until the
    collected entries span more than `max_days` distinct dates, at which
    point the overflow day is dropped whole (never split a day) and its
    date becomes the resume date. `resume_date` (inclusive) seeds the
    window: for desc it is sent as `end_date`, for asc as `start_date`.

    Returns {entries, days_covered, next_cursor_date, has_more,
    pages_fetched, reached_end}. `next_cursor_date` is the first
    not-yet-returned date (or, when the page cap stopped the walk mid-day,
    the last partially-returned date, so a resume re-reads that day rather
    than skipping the rest of it); None when the feed is exhausted.
    """
    entries: list[dict] = []
    seen_dates: list[str] = []
    cursor: str | None = None
    pages = 0
    reached_end = False
    next_cursor_date: str | None = None
    while pages < max_pages:
        params = _flat_params(
            start_date=resume_date if sort == "asc" else None,
            end_date=resume_date if sort != "asc" else None,
            cursor=cursor,
            sort=sort,
        )
        data = await _fetch_flat_page(client, params, governed=governed)
        pages += 1
        page_entries = _flatten_buckets(data)
        overflow_date: str | None = None
        for entry in page_entries:
            day = _date_prefix(entry.get("date")) or _date_prefix(entry.get("bucket_date"))
            if day and day not in seen_dates:
                if len(seen_dates) >= max_days:
                    overflow_date = day
                    break
                seen_dates.append(day)
            entries.append(entry)
        has_more = data.get("has_more") if isinstance(data, dict) else False
        next_cursor = data.get("next_cursor") if isinstance(data, dict) else None
        if overflow_date is not None:
            next_cursor_date = overflow_date
            break
        if not has_more:
            reached_end = True
            break
        if not next_cursor or next_cursor == cursor:
            # Upstream stalled mid-window: resume from the last seen date.
            next_cursor_date = seen_dates[-1] if seen_dates else resume_date
            break
        cursor = next_cursor
    else:
        # Page cap hit while more may remain: resume from the last
        # (possibly partial) day seen.
        if seen_dates:
            next_cursor_date = seen_dates[-1]
    if reached_end:
        next_cursor_date = None
    return {
        "entries": entries,
        "days_covered": len(seen_dates),
        "next_cursor_date": next_cursor_date,
        "has_more": not reached_end,
        "pages_fetched": pages,
        "reached_end": reached_end,
    }


def _shape_media(item: dict, journal_id: str | None = None, date: str | None = None, idx: int = 0) -> dict:
    """Reshapes one media_item to URL-free metadata.

    Drops BOTH temporary_urls — source and thumbnail alike carry the same
    short-lived (~10 min) JWT, so either would be a dead link by the time an agent
    acts on a listing. Keeps only the media type, provenance category, and a flag
    for whether a thumbnail exists. To get a live image URL, read the entry with
    get_journal_entry (or use mode='full').

    When MinIO is configured, also includes `minio_key` — the deterministic object
    key where the durable copy lives once captured (via capture_journal_media /
    backfill_journal_media / a get_journal_entry read).
    """
    source = item.get("source") if isinstance(item.get("source"), dict) else {}
    thumb = item.get("thumbnail") if isinstance(item.get("thumbnail"), dict) else None
    src_url = source.get("temporary_url")
    shaped = {
        "media_type": source.get("media_type"),
        "category": _media_category(src_url),
        "has_thumbnail": thumb is not None,
    }
    if journal_id and isinstance(src_url, str) and src_url and storage.minio_configured():
        shaped["minio_bucket"] = storage.get_bucket()
        shaped["minio_key"] = storage.media_key(journal_id, date, idx, "source", src_url)
    return shaped


def _shape_entry(entry: dict, mode: str) -> dict:
    """Reshapes a journal entry for display.

    - `full`    -> the entry unchanged (verbatim content + media).
    - `index`   -> id/type/title/date/has_media spine, NO content or description.
    - `summary` -> the spine plus description and the FULL content
                   (`content_truncated` is always False; Looki content is
                   never truncated here), and URL-free media metadata.
    """
    if mode == "full":
        return entry

    media = entry.get("media_items") or []
    shaped = {
        "id": entry.get("id"),
        "type": entry.get("type"),
        "title": entry.get("title"),
        "date": entry.get("date") or entry.get("bucket_date"),
        "start_date": entry.get("start_date"),
        "has_media": len(media) > 0,
        "media_count": len(media),
    }
    if mode == "index":
        return shaped

    content = entry.get("content")
    if isinstance(content, str):
        shaped["content"] = content
        shaped["content_truncated"] = False
    else:
        shaped["content"] = None
        shaped["content_truncated"] = False
    shaped["description"] = entry.get("description")
    shaped["recorded_at"] = entry.get("recorded_at")
    jid = entry.get("id")
    edate = entry.get("date") or entry.get("bucket_date")
    shaped["media"] = [
        _shape_media(m, journal_id=jid, date=edate, idx=i)
        for i, m in enumerate(media)
        if isinstance(m, dict)
    ]
    return shaped


def _by_type_counts(entries: list[dict]) -> dict:
    """Counts entries by `type` — a cheap composition rollup for the agent."""
    counts: dict[str, int] = {}
    for entry in entries:
        etype = entry.get("type")
        if etype:
            counts[etype] = counts.get(etype, 0) + 1
    return counts


def _snippet(text: str, query: str, radius: int = 80) -> str:
    """Returns a ~160-char window of `text` centered on the first `query` hit."""
    low = text.lower()
    idx = low.find(query.lower())
    if idx < 0:
        return text[: radius * 2]
    start = max(0, idx - radius)
    end = min(len(text), idx + len(query) + radius)
    snippet = text[start:end]
    if start > 0:
        snippet = "…" + snippet
    if end < len(text):
        snippet = snippet + "…"
    return snippet


def _search_terms(query: str) -> list[str]:
    """Splits a search query into lowercase terms (any-order AND semantics).

    A whitespace-only query falls back to the raw lowercased needle so the
    degenerate case keeps its old exact-substring meaning instead of matching
    every entry via ``all([])``.
    """
    terms = query.lower().split()
    return terms if terms else [query.lower()]


def _entry_search_match(entry: dict, terms: list[str]) -> tuple[bool, str | None, str]:
    """Checks whether an entry contains ALL terms in any order across
    title/description/content.

    Returns ``(matched, matched_field, snippet_term)`` where ``matched_field``
    is the field with the most distinct term hits (ties keep the older
    title -> description -> content order, so a single-term query picks the
    same field the old exact-phrase scan picked) and ``snippet_term`` is the
    first term in query order present in that field. ``(False, None, "")``
    when any term is missing from all three fields. Content is never
    truncated: this only decides the locator match, the full entry is still
    returned via _shape_entry.
    """
    field_values: dict[str, str] = {}
    field_lowers: dict[str, str] = {}
    for field in ("title", "description", "content"):
        value = entry.get(field)
        if isinstance(value, str):
            field_values[field] = value
            field_lowers[field] = value.lower()
    if not field_lowers:
        return False, None, ""
    haystack = " ".join(field_lowers[f] for f in ("title", "description", "content") if f in field_lowers)
    if not all(term in haystack for term in terms):
        return False, None, ""
    best_field: str | None = None
    best_hits = -1
    for field in ("title", "description", "content"):
        lowered = field_lowers.get(field)
        if lowered is None:
            continue
        hits = sum(1 for term in terms if term in lowered)
        if hits > best_hits:
            best_hits = hits
            best_field = field
    assert best_field is not None
    snippet_term = next(t for t in terms if t in field_lowers[best_field])
    return True, best_field, snippet_term


def _bucket_count(data: Any) -> int:
    """Counts day-groups in a journals payload.

    Flat mode has no buckets; entries are regrouped client-side by
    (date, start_date), so a single date with one multi-day entry and
    regular entries counts as the groups the legacy feed would have
    produced. A bare entry list counts its distinct groups; a feed dict
    counts the groups across its items.
    """
    entries = _flatten_buckets(data)
    groups = {
        (
            _date_prefix(e.get("date")) or _date_prefix(e.get("bucket_date")),
            _date_prefix(e.get("start_date")) or _date_prefix(e.get("bucket_start_date")),
        )
        for e in entries
    }
    return len(groups) if entries else 0


def _date_prefix(value: Any) -> str | None:
    return value[:10] if isinstance(value, str) and len(value) >= 10 else None


async def _journals_for_date(client: Any, target_date: str) -> tuple[list[dict], int, bool]:
    """Returns the flat entries for one calendar date.

    The documented flat mode takes an exact date range, so this queries
    start_date=end_date=target_date directly instead of scanning the feed
    (retirement note: Looki retired GET /journals/by_date on 2026-11-09,
    and the legacy bucket scan this replaces paged up to 186 feed days).
    Pages within the date are followed via the opaque cursor, bounded by
    _DATE_SCAN_MAX_PAGES. Returns (entries, pages_fetched, capped) where
    `capped` means upstream reported more but pagination stopped early
    (page cap or a stalled/missing cursor), so an empty result is not
    authoritative.
    """
    cursor: str | None = None
    matching: list[dict] = []
    pages = 0
    capped = False

    while pages < _DATE_SCAN_MAX_PAGES:
        data = await _fetch_flat_page(
            client,
            _flat_params(start_date=target_date, end_date=target_date, cursor=cursor),
            governed=True,
        )
        pages += 1
        for entry in _flatten_buckets(data):
            day = _date_prefix(entry.get("date")) or _date_prefix(entry.get("bucket_date"))
            if day == target_date:
                matching.append(entry)
        has_more = data.get("has_more") if isinstance(data, dict) else False
        next_cursor = data.get("next_cursor") if isinstance(data, dict) else None
        if not has_more:
            break
        if not next_cursor or next_cursor == cursor:
            # Upstream stalled before finishing the date. This is not an
            # authoritative complete result; expose it as a capped scan.
            capped = True
            break
        cursor = next_cursor
    else:
        capped = True

    return matching, pages, capped


async def _capture_entry_media(entry: dict, *, overwrite: bool = False) -> list[dict]:
    """Downloads every media item (source + thumbnail) of one entry into MinIO.

    Returns a per-object report list. Returns [] when the entry is not a dict or
    has no media; a single [{"status": "skipped", "reason": "minio_not_configured"}]
    when MinIO is unconfigured; otherwise one report per captured/skipped/failed
    object. Never raises — capture failures are reported per object so an
    auto-capture on read can't break the read itself. The temporary_urls must
    still be live (callers pass freshly-fetched entries).
    """
    if not isinstance(entry, dict):
        return []
    media = entry.get("media_items") or []
    if not media:
        return []
    client = storage.get_client()
    if client is None:
        return [{"status": "skipped", "reason": "minio_not_configured"}]
    try:
        await storage.ensure_bucket(client)
    except Exception as exc:
        return [{"status": "failed", "error": f"ensure_bucket: {exc}"[:200]}]

    jid = entry.get("id") or "unknown"
    date = entry.get("date") or entry.get("bucket_date")
    reports: list[dict] = []
    for idx, item in enumerate(media):
        if not isinstance(item, dict):
            continue
        for kind in ("source", "thumbnail"):
            sub = item.get(kind)
            if not isinstance(sub, dict):
                continue
            url = sub.get("temporary_url")
            if not isinstance(url, str) or not url:
                continue
            short_kind = "source" if kind == "source" else "thumb"
            key = storage.media_key(jid, date, idx, short_kind, url)
            report = await storage.capture_url(
                client,
                url,
                key,
                metadata={
                    "journal_id": jid,
                    "type": entry.get("type"),
                    "kind": short_kind,
                    "category": _media_category(url) or "",
                    "recorded_at": entry.get("recorded_at"),
                },
                overwrite=overwrite,
            )
            report["media_index"] = idx
            report["kind"] = short_kind
            reports.append(report)
    return reports


def _capture_summary(reports: list[dict]) -> dict:
    """Roll up a list of capture reports into counts by status."""
    return {
        "captured": sum(1 for r in reports if r.get("status") == "captured"),
        "already_captured": sum(1 for r in reports if r.get("status") == "already_captured"),
        "failed": sum(1 for r in reports if r.get("status") == "failed"),
        "skipped": sum(1 for r in reports if r.get("status") == "skipped"),
    }


def normalize_date(value: Any) -> str | None:
    """Canonicalize an agent-supplied date to YYYY-MM-DD, or None if invalid.

    `datetime.strptime(..., "%Y-%m-%d")` accepts unpadded month/day
    ("2026-11-9"), and the feed scan compares canonical 10-character ISO
    strings, so an unnormalized value silently matches nothing. Returning
    the strftime form makes padded and unpadded inputs behave identically.
    """
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return None
    # strftime("%Y") does not zero-pad years below 1000 on glibc; format
    # explicitly so the result is always the 10-character canonical form.
    return f"{parsed.year:04d}-{parsed.month:02d}-{parsed.day:02d}"


def normalize_sort_order(sort_order: str) -> str | None:
    """Map agent-facing sort_order to the flat-mode `sort` wire value.

    The documented flat mode accepts only lowercase ``asc`` | ``desc``.
    Agents may still pass ASC/DESC aliases; those are normalized here.
    Returns None when the value is not a recognized order.
    """
    if not isinstance(sort_order, str):
        return None
    key = sort_order.strip().lower()
    if key in {"asc", "desc"}:
        return key
    return None


def register_journals_tools(mcp: FastMCP) -> None:
    @mcp.tool
    async def get_journals(
        cursor_date: str | None = None,
        max_days: int = 7,
        sort_order: str = "DESC",
        mode: str = "summary",
    ) -> str:
        """
        Returns the user's AI-generated journal entries (diary recaps, dietary and
        meeting analysis, storyboards) grouped by day. This is the main journal feed
        and the only tool exposing the date cursor for paging into history. Use for
        "what has my journal said lately?" or to walk backwards through entries.

        Defaults to summary mode; entry content is returned in full (Looki
        content is never truncated in this server). The
        response's `next_cursor_id` is a DATE — pass it back as `cursor_date` to fetch
        the next page (or use backfill_journals to do that automatically).
        Internally the feed is read in the documented flat mode and regrouped
        by date client-side; the date cursor is derived from the first
        not-yet-returned entry's date.

        Args:
            cursor_date: Page cursor (YYYY-MM-DD) from a previous response's next_cursor_id. Omit for the most recent entries.
            max_days: Number of distinct days to return. Between 1 and 31, default 7.
            sort_order: Day ordering. Accepts asc/desc or ASC/DESC (case-insensitive).
                Sent upstream as the flat-mode `sort` param (lowercase).
            mode: Detail level — 'index' (id/title spine), 'summary' (full content, default), or 'full' (verbatim API payload: one flat-mode page).
        """
        if not (1 <= max_days <= 31):
            return "Error: max_days must be between 1 and 31."
        wire_order = normalize_sort_order(sort_order)
        if wire_order is None:
            return "Error: sort_order must be 'asc' or 'desc' (ASC/DESC aliases accepted)."
        if mode not in _MODES:
            return f"Error: mode must be one of {sorted(_MODES)}."
        try:
            async with get_client() as client:
                if mode == "full":
                    data = await _fetch_flat_page(
                        client,
                        _flat_params(
                            start_date=cursor_date if wire_order == "asc" else None,
                            end_date=cursor_date if wire_order != "asc" else None,
                            sort=wire_order,
                        ),
                    )
                    return json.dumps(data, indent=2)
                collected = await _collect_journal_days(
                    client,
                    max_days=max_days,
                    resume_date=cursor_date,
                    sort=wire_order,
                )
            entries = collected["entries"]
            out = {
                "max_days": max_days,
                "entry_count": len(entries),
                "by_type": _by_type_counts(entries),
                "next_cursor_id": collected["next_cursor_date"],
                "has_more": collected["has_more"],
                "entries": [_shape_entry(e, mode) for e in entries],
            }
            return json.dumps(out, indent=2)
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def get_journals_calendar(start_date: str, end_date: str) -> str:
        """
        Returns which days within a date range have journal entries. The cheapest
        journal call (one date string per active day, no content) — use it to scope a
        window before pulling entries, or to answer "which days did I journal?".

        Args:
            start_date: Start date in YYYY-MM-DD format.
            end_date: End date in YYYY-MM-DD format.
        """
        try:
            async with get_client() as client:
                response = await client.get(
                    "/journals/calendar",
                    params={"start_date": start_date, "end_date": end_date},
                )
                return json.dumps(unwrap(response), indent=2)
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def get_journals_by_date(date: str, mode: str = "summary") -> str:
        """
        Returns all journal entries for one specific date. The documented
        flat mode of GET /journals takes an exact date range, so the tool
        queries that date directly (at most six flat pages within the date).
        A date may carry several entries and occasionally multiple day-groups
        (e.g. a multi-day storyboard, counted in bucket_count); a result
        cut short by the page cap returns scan_capped=true.

        Args:
            date: The date to retrieve, in YYYY-MM-DD format (unpadded month/day accepted and canonicalized).
            mode: Detail level — 'index', 'summary' (default), or 'full' (verbatim payload: the flat entry list).
        """
        if mode not in _MODES:
            return f"Error: mode must be one of {sorted(_MODES)}."
        normalized = normalize_date(date)
        if normalized is None:
            return "Error: date must be in YYYY-MM-DD format."
        date = normalized
        try:
            async with get_client() as client:
                data, pages, capped = await _journals_for_date(client, date)
            if mode == "full":
                return json.dumps(data, indent=2)
            entries = data
            out = {
                "date": date,
                "bucket_count": _bucket_count(data),
                "entry_count": len(entries),
                "by_type": _by_type_counts(entries),
                "entries": [_shape_entry(e, mode) for e in entries],
                "scan_pages": pages,
                "scan_capped": capped,
            }
            return json.dumps(out, indent=2)
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def get_journal_entry(journal_id: str) -> str:
        """
        Returns the full, untruncated details of a single journal entry by its UUID,
        including the complete content body and all media items with live (short-lived,
        ~10 min) image URLs. Use after a listing/search tool hands back an entry id to
        read the entire entry. Re-fetch this entry if a media URL has expired.

        Side effect: when MinIO is configured, this also captures the entry's media to
        durable object storage on read (idempotent — already-stored media is skipped).
        On success the response is {entry, media_capture}, where media_capture reports
        what was stored; on failure it returns an `Error: ...` string instead.

        Args:
            journal_id: UUID of the journal entry to retrieve.
        """
        try:
            async with get_client() as client:
                response = await client.get(f"/journals/{journal_id}")
                entry = unwrap(response)
            # Auto-capture media while its temporary_urls are still fresh. Failures
            # are reported, never raised, so the read always succeeds.
            capture = await _capture_entry_media(entry) if isinstance(entry, dict) else []
            return json.dumps(
                {"entry": entry, "media_capture": {**_capture_summary(capture), "objects": capture}},
                indent=2,
            )
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def get_recent_journals(days: int = 7, mode: str = "summary") -> str:
        """
        Returns journal entries from the last N days ending today — the journal twin of
        get_recent_activity. Timezone-aware ("today" uses LOOKI_USER_TIMEZONE, else
        UTC) and needs no cursor. Use for "recap my week" or "what have my journals said
        lately?". The `by_type` rollup shows the day mix so you can expand selectively.

        Args:
            days: Number of days to look back. Between 1 and 31, default 7.
            mode: Detail level — 'index', 'summary' (default), or 'full'.
        """
        if not (1 <= days <= 31):
            return "Error: days must be between 1 and 31."
        if mode not in _MODES:
            return f"Error: mode must be one of {sorted(_MODES)}."
        tz = get_config().user_timezone or "UTC"
        end_local = _today_local()
        start_local = _days_ago_local(days)
        end_utc = _today_utc()
        start_utc = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%d")
        try:
            # Flat mode takes an explicit range: cover the union of the
            # local and UTC windows so neither timezone's "today" is missed.
            async with get_client() as client:
                entries, reached_end, _pages = await _fetch_flat_range(
                    client,
                    start_date=min(start_local, start_utc),
                    end_date=max(end_local, end_utc),
                )
            out = {
                "period": {
                    "days": days,
                    "timezone": tz,
                    "start_date_local": start_local,
                    "end_date_local": end_local,
                    "start_date_utc": start_utc,
                    "end_date_utc": end_utc,
                },
                "entry_count": len(entries),
                "by_type": _by_type_counts(entries),
                "next_cursor_id": (
                    None
                    if reached_end or not entries
                    else _date_prefix(entries[-1].get("date"))
                ),
                "has_more": not reached_end,
                "entries": [_shape_entry(e, mode) for e in entries],
            }
            return json.dumps(out, indent=2)
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def get_todays_journal(mode: str = "summary") -> str:
        """
        Returns today's journal entries, with the daily recap (YESTERDAY_RECAP) surfaced
        first when present. "Today" is computed in the configured timezone
        (LOOKI_USER_TIMEZONE), or UTC if unset. Queries that date directly in
        the flat mode of GET /journals (at most six pages within the date).
        Use for "what does my journal say about today?" or "give me
        today's recap".

        Args:
            mode: Detail level — 'index', 'summary' (default), or 'full'.
        """
        if mode not in _MODES:
            return f"Error: mode must be one of {sorted(_MODES)}."
        tz = get_config().user_timezone or "UTC"
        date_local = _today_local()
        date_utc = _today_utc()
        try:
            async with get_client() as client:
                data, pages, capped = await _journals_for_date(client, date_local)
            entries = list(data)
            # Lead with the flagship daily narrative; stable sort keeps the rest in order.
            entries.sort(key=lambda e: 0 if e.get("type") == "YESTERDAY_RECAP" else 1)
            out = {
                "date_local": date_local,
                "date_utc": date_utc,
                "timezone": tz,
                "entry_count": len(entries),
                "by_type": _by_type_counts(entries),
                "entries": [_shape_entry(e, mode) for e in entries],
                "scan_pages": pages,
                "scan_capped": capped,
            }
            return json.dumps(out, indent=2)
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def backfill_journals(
        cursor_date: str | None = None,
        max_total_days: int = 31,
        mode: str = "index",
        max_pages: int = 6,
    ) -> str:
        """
        Walks the journal feed backwards through history in one call, following the
        flat-mode pages until it runs out or hits a cap. Use to load deep history
        ("everything from the last two months"). Defaults to 'index' mode (id/title spine,
        no content) because this is the highest-volume call. To bound output, 'full' is
        not offered here — read individual entries in full with get_journal_entry. Returns
        `next_cursor_date` so you can resume deeper: it is derived from the flat
        pages as the first not-yet-returned date (or the last partially-returned
        date when the page cap stopped the walk mid-day).

        Args:
            cursor_date: Resume date (YYYY-MM-DD) from a previous response's next_cursor_date. Omit to start at the most recent entries.
            max_total_days: Hard cap on distinct days to fetch. Between 1 and 93, default 31.
            mode: Detail level — 'index' (default) or 'summary' (full content). 'full' is intentionally disallowed for this high-volume tool.
            max_pages: Hard cap on API requests (each up to 100 flat entries). Between 1 and 12, default 6.
        """
        if not (1 <= max_total_days <= 93):
            return "Error: max_total_days must be between 1 and 93."
        if not (1 <= max_pages <= 12):
            return "Error: max_pages must be between 1 and 12."
        if mode not in _BACKFILL_MODES:
            return f"Error: mode must be one of {sorted(_BACKFILL_MODES)} (use get_journal_entry for full content)."
        try:
            async with get_client() as client:
                collected = await _collect_journal_days(
                    client,
                    max_days=max_total_days,
                    resume_date=cursor_date,
                    max_pages=max_pages,
                )
            # Dedupe by id: a resume that re-reads a partial day (or an entry
            # repeated across pages) must not double-count.
            all_entries: list[dict] = []
            seen_ids: set[str] = set()
            seen_dates: set[str] = set()
            for entry in collected["entries"]:
                eid = entry.get("id")
                if eid is not None:
                    if eid in seen_ids:
                        continue
                    seen_ids.add(eid)
                day = _date_prefix(entry.get("date"))
                if day:
                    seen_dates.add(day)
                all_entries.append(entry)
            dates = sorted(seen_dates)
            out = {
                "entry_count": len(all_entries),
                "days_covered": len(seen_dates),
                "oldest_date": dates[0] if dates else None,
                "newest_date": dates[-1] if dates else None,
                "pages_fetched": collected["pages_fetched"],
                "reached_end": collected["reached_end"],
                "next_cursor_date": collected["next_cursor_date"],
                "by_type": _by_type_counts(all_entries),
                "entries": [_shape_entry(e, mode) for e in all_entries],
            }
            return json.dumps(out, indent=2)
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def search_journals(query: str, days: int = 31, max_results: int = 10) -> str:
        """
        Finds journal entries whose title, description, or content contain ALL of the
        query terms in any order (case-insensitive substring match per term) within
        the recent `days` window. Looki has no server-side journal search, so this is
        a local locator: it returns matched entries with a snippet and id — use
        get_journal_entry to read a full match. Only searches the recent window;
        widen `days` (max 31) or use backfill_journals for deep history.

        Args:
            query: Text to find, split into terms on whitespace. Between 1 and 100 characters.
            days: How many recent days to search. Between 1 and 31, default 31.
            max_results: Maximum matches to return. Between 1 and 25, default 10.
        """
        if not query or len(query) > 100:
            return "Error: query must be between 1 and 100 characters."
        if not (1 <= days <= 31):
            return "Error: days must be between 1 and 31."
        if not (1 <= max_results <= 25):
            return "Error: max_results must be between 1 and 25."
        terms = _search_terms(query)
        try:
            # Flat mode with an explicit recent window: [today-days, today]
            # in the configured timezone (the old distinct-days window and
            # this calendar window differ only on days with no entries).
            end_date = _today_local()
            start_date = _days_ago_local(days)
            async with get_client() as client:
                entries, _reached_end, _pages = await _fetch_flat_range(
                    client,
                    start_date=start_date,
                    end_date=end_date,
                )
            matches: list[dict] = []
            for entry in entries:
                matched, field, snippet_term = _entry_search_match(entry, terms)
                if matched:
                    assert field is not None
                    shaped = _shape_entry(entry, "summary")
                    shaped["matched_field"] = field
                    shaped["snippet"] = _snippet(entry[field], snippet_term)
                    matches.append(shaped)
            out = {
                "query": query,
                "window_days": days,
                "scanned_entries": len(entries),
                "match_count": len(matches),
                "returned": min(len(matches), max_results),
                "matches": matches[:max_results],
            }
            return json.dumps(out, indent=2)
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def capture_journal_media(journal_id: str, overwrite: bool = False) -> str:
        """
        Downloads one journal entry's AI-generated media (images) into durable MinIO
        object storage. Journal media URLs are short-lived (~10 min) JWTs, so this makes
        a permanent copy. Idempotent: media already stored is reported as
        already_captured and not re-downloaded unless overwrite=True. Use this to
        deliberately preserve a specific entry's images.

        Returns the object keys and a per-status rollup. Requires MinIO to be configured
        (MINIO_* env vars); otherwise returns a disabled status.

        Args:
            journal_id: UUID of the journal entry whose media to capture.
            overwrite: Re-download and overwrite even if the object already exists. Default False.
        """
        if not storage.minio_configured():
            return json.dumps(
                {"status": "disabled", "reason": "MINIO_* env vars not configured", "journal_id": journal_id},
                indent=2,
            )
        try:
            async with get_client() as client:
                response = await client.get(f"/journals/{journal_id}")
                entry = unwrap(response)
            reports = await _capture_entry_media(entry, overwrite=overwrite)
            media_total = (
                len([m for m in (entry.get("media_items") or []) if isinstance(m, dict)])
                if isinstance(entry, dict)
                else 0
            )
            return json.dumps(
                {
                    "journal_id": journal_id,
                    "bucket": storage.get_bucket(),
                    "media_items": media_total,
                    **_capture_summary(reports),
                    "objects": reports,
                },
                indent=2,
            )
        except Exception as exc:
            return f"Error: {format_error(exc)}"

    @mcp.tool
    async def backfill_journal_media(
        cursor_date: str | None = None,
        max_total_days: int = 31,
        max_pages: int = 6,
        overwrite: bool = False,
    ) -> str:
        """
        Sweeps journal history and captures ALL media into durable MinIO storage before
        the short-lived (~10 min) URLs expire. Walks the flat-mode feed backwards
        (bounded by the same caps as backfill_journals) and stores every image it finds.
        Idempotent: already-stored media is skipped, so re-running is cheap. This is the
        tool to run to guarantee durable copies of historical journal media.

        Requires MinIO to be configured (MINIO_* env vars); otherwise returns disabled.

        Args:
            cursor_date: Resume date (YYYY-MM-DD) from a previous response's next_cursor_date. Omit to start at the most recent entries.
            max_total_days: Hard cap on distinct days to sweep. Between 1 and 93, default 31.
            max_pages: Hard cap on API requests (each up to 100 flat entries). Between 1 and 12, default 6.
            overwrite: Re-download and overwrite existing objects. Default False.
        """
        if not storage.minio_configured():
            return json.dumps(
                {"status": "disabled", "reason": "MINIO_* env vars not configured"}, indent=2
            )
        if not (1 <= max_total_days <= 93):
            return "Error: max_total_days must be between 1 and 93."
        if not (1 <= max_pages <= 12):
            return "Error: max_pages must be between 1 and 12."
        try:
            seen_dates: set[str] = set()
            entries_with_media = 0
            all_reports: list[dict] = []
            async with get_client() as client:
                collected = await _collect_journal_days(
                    client,
                    max_days=max_total_days,
                    resume_date=cursor_date,
                    max_pages=max_pages,
                )
                for entry in collected["entries"]:
                    day = _date_prefix(entry.get("date"))
                    if day:
                        seen_dates.add(day)
                    if entry.get("media_items"):
                        entries_with_media += 1
                        all_reports.extend(await _capture_entry_media(entry, overwrite=overwrite))
            return json.dumps(
                {
                    "bucket": storage.get_bucket(),
                    "days_covered": len(seen_dates),
                    "pages_fetched": collected["pages_fetched"],
                    "reached_end": collected["reached_end"],
                    "next_cursor_date": collected["next_cursor_date"],
                    "entries_with_media": entries_with_media,
                    **_capture_summary(all_reports),
                    "objects_total": len(all_reports),
                    "objects_truncated": len(all_reports) > _BACKFILL_OBJECTS_CAP,
                    "objects": all_reports[:_BACKFILL_OBJECTS_CAP],
                },
                indent=2,
            )
        except Exception as exc:
            return f"Error: {format_error(exc)}"
