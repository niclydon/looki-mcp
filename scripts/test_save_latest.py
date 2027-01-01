"""Tests for `main.py save-latest`. No Looki credentials/network needed."""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from looki_mcp import save_latest  # noqa: E402

PICTURE = b"\xff\xd8\xff picture \xff\xd9"
NOW = datetime(2026, 1, 31, 12, tzinfo=timezone.utc)


def entry(ident: str, day: str, kind: str = "COMIC_PAGE", url: str | None = "https://media.test/p.jpg?token=SIGNED") -> dict:
    media = [{"source": {"media_type": "IMAGE", "temporary_url": url}}] if url else []
    return {"id": ident, "type": kind, "date": day, "title": f"T {ident}", "description": "words", "media_items": media}


def run(entries: list[dict], folder: Path, picture=None) -> tuple[dict, list[str]]:
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.host)
        if request.url.host == "media.test":
            return picture or httpx.Response(200, headers={"content-type": "image/jpeg"}, content=PICTURE)
        assert request.url.params["start_date"] == "2026-01-28" and request.url.params["end_date"] == "2026-02-01"
        return httpx.Response(200, json={"code": 0, "data": {"items": entries, "has_more": False}})

    async def go() -> dict:
        transport = httpx.MockTransport(answer)
        async with httpx.AsyncClient(transport=transport, base_url="https://looki.test") as client, httpx.AsyncClient(transport=transport) as http:
            return await save_latest.save_latest("COMIC_PAGE", folder, client, http, NOW)

    return asyncio.run(go()), asked


def test_saves_the_newest_and_cleans_up() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "comic"
        first = [entry("aaaa-1111-x", "2026-01-29"), entry("zz", "2026-01-31", "DIARY"), entry("yy", "2026-01-31", url=None)]
        got, asked = run(first, folder)
        assert got["image"] == "2026-01-29-aaaa1111.jpg" and (folder / got["image"]).read_bytes() == PICTURE
        assert asked == ["looki.test", "media.test"]
        assert "SIGNED" not in (folder / "latest.json").read_text()
        _, asked = run(first, folder)
        assert asked == ["looki.test"], "what is there already is not fetched again"
        (folder / "2026-01-28-holiday.jpg").write_bytes(b"somebody else's")
        run([*first, entry("bbbb", "2026-01-30")], folder)
        assert (folder / "2026-01-29-aaaa1111.jpg").is_file(), "a reader may still be opening the one before"
        got, _ = run([entry("cccc", "2026-01-31")], folder)
        assert sorted(p.name for p in folder.iterdir()) == ["2026-01-28-holiday.jpg", "2026-01-30-bbbb.jpg", "2026-01-31-cccc.jpg", "latest.json"]
        (folder / got["image"]).unlink()
        _, asked = run([entry("cccc", "2026-01-31")], folder)
        assert asked == ["looki.test", "media.test"], "a lost picture is fetched again"


def test_a_failure_leaves_the_folder_alone() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        run([entry("aaaa", "2026-01-29")], folder)
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        page, half = (httpx.Response(200, headers={"content-type": "image/jpeg"}, content=c) for c in (b"<p>", PICTURE[:-2]))
        for entries, picture in (([], None), ([entry("b", "2026-01-30")], httpx.Response(403)), ([entry("b", "2026-01-30")], page), ([entry("b", "2026-01-30")], half)):
            try:
                run(entries, folder, picture)
            except (ValueError, httpx.HTTPStatusError):
                pass
            else:
                raise AssertionError("expected a failure")
            assert {p.name: p.read_bytes() for p in folder.iterdir()} == before


def test_a_name_cannot_leave_the_folder() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "in"
        got, _ = run([entry("../../evil", "../x")], folder)
        assert got["image"] == "undated-evil.jpg" and [p.name for p in Path(tmp).iterdir()] == ["in"]


def test_wrong_words_explain_themselves() -> None:
    for args in ([], ["COMIC_PAGE"], ["comic page", "x"]):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            assert asyncio.run(save_latest.main(args)) == 2
        assert "usage" in err.getvalue()


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print(f"[PASS] {name}")
    print(json.dumps({"ok": True}))
