"""Realtime tools for current activity inspection."""

from __future__ import annotations

import json
from typing import Any

from fastmcp import FastMCP

from looki_mcp.client import format_error, get_client, unwrap
from looki_mcp.insight import llm as insight_llm
from looki_mcp.insight.envelope import render

# Canonical realtime endpoint (OB-71678, verified live 2026-12-22).
# The legacy GET /realtime/latest-event still returns 200 but its detail
# says it is deprecated. Its suggested replacement /agents/events/latest
# returns 404 on every probed base, so do NOT use that path. The platform
# API reference and CLI (`looki event latest`) document GET /events/latest,
# verified live 200 code 0 on the API-key base on 2026-12-22.
REALTIME_LATEST_PATH = "/events/latest"

_DIRECT_IMAGE_KEYS = ("temporary_image_url", "image_url", "snapshot_url", "temporary_url")
_FILE_IMAGE_KEYS = ("temporary_url", "url", "temporary_image_url", "image_url", "snapshot_url")


def _extract_image_url(payload: Any) -> str | None:
    """Best-effort snapshot URL extraction, tolerant of nesting changes.

    The event-present payload shape for /events/latest was not observed
    during the 2026-12-22 probe (the window had no event, so data was
    null). Keep this tolerant of both the legacy keys and any new nesting:
    check the documented legacy locations first, then walk nested
    dicts/lists recursively for the same keys. The raw payload itself is
    always returned unmodified by the tools; this only finds an image.
    """
    if not isinstance(payload, dict):
        return None
    for key in _DIRECT_IMAGE_KEYS:
        value = payload.get(key)
        if isinstance(value, str) and value:
            return value
    for container_key in ("file", "latest_file"):
        file_obj = payload.get(container_key)
        if isinstance(file_obj, dict):
            for key in _FILE_IMAGE_KEYS:
                value = file_obj.get(key)
                if isinstance(value, str) and value:
                    return value
    for value in payload.values():
        if isinstance(value, dict):
            found = _extract_image_url(value)
            if found:
                return found
        elif isinstance(value, list):
            for item in value:
                found = _extract_image_url(item)
                if found:
                    return found
    return None


async def _get_realtime_event_impl() -> str:
    try:
        async with get_client() as client:
            response = await client.get(REALTIME_LATEST_PATH)
            return json.dumps(unwrap(response), indent=2)
    except Exception as exc:
        return f"Error: {format_error(exc)}"


async def _describe_realtime_event_impl() -> str:
    try:
        async with get_client() as client:
            response = await client.get(REALTIME_LATEST_PATH)
            payload = unwrap(response)
        image_url = _extract_image_url(payload)
        narrative = await insight_llm.describe_image(
            image_url, "Describe the most important real-world event or activity in this image in one concise sentence.",
        ) if image_url else None
        return render(
            {"event": payload, "image_url": image_url},
            narrative=narrative,
            meta={"vlm_used": narrative is not None},
        )
    except Exception as exc:
        return f"Error: {format_error(exc)}"


def register_realtime_tools(mcp: FastMCP) -> None:
    @mcp.tool
    async def get_realtime_event() -> str:
        """
        Returns the most recent real-time event detected by the Looki device — what the
        user is currently doing or most recently did. Requires Proactive Mode to be
        enabled in the Looki app. Currently in beta. Use when the user asks "what am I
        doing right now?" or "what just happened?".
        """
        return await _get_realtime_event_impl()

    @mcp.tool
    async def describe_realtime_event() -> str:
        """
        Returns the latest realtime event plus an optional one-sentence visual
        description when a snapshot is available and a VLM provider is configured
        (set `LOOKI_LLM_PROVIDER`, or `FORGE_*` for back-compat).
        """
        return await _describe_realtime_event_impl()
