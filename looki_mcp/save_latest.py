"""`python main.py save-latest TYPE DIR`: the newest journal entry of one type, as files.

For a program on the same machine that shows an entry (a picture frame, a wall
display). It needs no key of its own: this command uses the server's. It writes

    DIR/latest.json   {"id", "type", "date", "title", "description", "image",
                       "image_before", "saved_at"}
    DIR/<image>       the entry's first picture, e.g. 2026-01-31-1a2b3c4d.jpg

latest.json is replaced last and in one step, so a reader never sees an entry
without its picture. The picture of the entry before stays until the next change,
for a reader that is just opening it. Exit 0 when DIR holds the newest entry
(also when it already did), 1 when it could not be read, in which case DIR stays
as it was. No media URL is ever written or printed.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx

from looki_mcp.client import get_client
from looki_mcp.tools.journals import _fetch_flat_range

DAYS_BACK = 3
MAX_BYTES = 20 * 1024 * 1024
# How each kind begins and ends, so that half a picture, or a page that calls itself one, is not taken for one.
KINDS = {
    "jpg": lambda b: b[:3] == b"\xff\xd8\xff" and b.rstrip(b"\0")[-2:] == b"\xff\xd9",
    "png": lambda b: b[:8] == b"\x89PNG\r\n\x1a\n" and b[-8:-4] == b"IEND",
    "webp": lambda b: b[:4] == b"RIFF" and b[8:12] == b"WEBP" and int.from_bytes(b[4:8], "little") + 8 <= len(b),
}
USAGE = "usage: python main.py save-latest TYPE DIR   (TYPE as in get_recent_journals, e.g. COMIC_PAGE)"


def newest(entries: list[dict], wanted: str) -> dict | None:
    """The latest entry of the type that has a picture with a live address."""
    fit = [e for e in entries if e.get("type") == wanted and isinstance(e.get("id"), str) and picture_url(e)]
    return max(fit, key=lambda e: (str(e.get("date") or ""), str(e.get("recorded_at") or "")), default=None)


def picture_url(entry: dict) -> str | None:
    for item in entry.get("media_items") or []:
        source = item.get("source") if isinstance(item, dict) else None
        if isinstance(source, dict) and source.get("media_type", "IMAGE") == "IMAGE":
            url = source.get("temporary_url")
            if isinstance(url, str) and url.startswith("https://"):
                return url
    return None


async def download(url: str, http: httpx.AsyncClient) -> tuple[bytes, str]:
    """(the picture, its file ending). Raises ValueError for anything that is no picture, or too large."""
    async with http.stream("GET", url) as response:
        response.raise_for_status()
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data.extend(chunk)
            if len(data) > MAX_BYTES:
                raise ValueError("the picture is too large")
    kind = next((k for k, whole in KINDS.items() if whole(bytes(data))), None)
    if not kind:
        raise ValueError("the entry's media is not a whole picture")
    return bytes(data), kind


def write(path: Path, data: bytes) -> None:
    fd, staged = tempfile.mkstemp(dir=path.parent, prefix=".new-")  # a new file of our own, mode 0600
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(staged, path)
    except BaseException:
        os.unlink(staged)
        raise


def saved(folder: Path) -> dict:
    """What is there already, {} when nothing whole is."""
    try:
        got = json.loads((folder / "latest.json").read_text(encoding="utf-8"))
        return got if isinstance(got, dict) and (folder / Path(got["image"]).name).is_file() else {}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


async def save_latest(wanted: str, folder: Path, client: Any, http: httpx.AsyncClient, now: datetime | None = None) -> dict:
    """Brings the folder up to date and returns what it holds. Raises when that is not possible."""
    now = now or datetime.now(timezone.utc)
    entries, _, _ = await _fetch_flat_range(
        client,
        start_date=(now - timedelta(days=DAYS_BACK)).date().isoformat(),
        end_date=(now + timedelta(days=1)).date().isoformat(),
    )
    entry = newest(entries, wanted)
    if entry is None:
        raise ValueError(f"no {wanted} with a picture in the last {DAYS_BACK} days")
    words = {k: entry.get(k) for k in ("id", "type", "date", "title", "description")}
    before = saved(folder)
    if {k: before.get(k) for k in words} == words:
        return before
    data, kind = await download(picture_url(entry) or "", http)
    day = str(entry.get("date") or "")
    day = day if re.fullmatch(r"\d{4}-\d\d-\d\d", day) else "undated"
    name = f"{day}-{re.sub(r'[^0-9A-Za-z]', '', entry['id'])[:8]}.{kind}"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    write(folder / name, data)
    last = before.get("image")
    last = last if last != name else before.get("image_before")
    got = {**words, "image": name, "image_before": last, "saved_at": now.isoformat(timespec="seconds")}
    write(folder / "latest.json", (json.dumps(got, ensure_ascii=False, indent=1) + "\n").encode())
    # Only what an earlier run wrote down as its own: the folder may hold other things.
    old = before.get("image_before")
    if isinstance(old, str) and old not in (name, last):
        (folder / Path(old).name).unlink(missing_ok=True)
    return got


async def main(args: list[str]) -> int:
    if len(args) != 2 or not re.fullmatch(r"[A-Z_]+", args[0]):
        print(USAGE, file=sys.stderr)
        return 2
    from looki_mcp.config import load_and_validate_config

    await load_and_validate_config()
    try:
        async with get_client() as client, httpx.AsyncClient(timeout=30.0, follow_redirects=True) as http:
            got = await save_latest(args[0], Path(args[1]).expanduser(), client, http)
    except Exception as exc:  # noqa: BLE001
        # Only what this module words itself: an httpx error would carry the signed address.
        print(f"looki-mcp: save-latest: {exc if type(exc) is ValueError else type(exc).__name__}", file=sys.stderr)
        return 1
    print(f"{got['date']} {got['image']}")
    return 0
