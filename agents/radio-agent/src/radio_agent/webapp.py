"""HTTP API for the radio dashboard and dynamic UI curator."""

import asyncio
import json
import mimetypes
import sqlite3
from collections.abc import Iterator
from pathlib import Path

from radio_agent.config import Settings
from radio_agent.dashboard import _media_file, payload
from radio_agent.store import Store
from radio_agent.ui_agent import build_ui_curator
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route


def _read_ui_state(db_path: Path) -> tuple[dict | None, dict]:
    default_prefs = {"focus": "", "hidden_kinds": [], "updated_at": None}
    if not db_path.exists():
        return None, default_prefs
    con = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        tables = {
            row["name"]
            for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        screen = None
        prefs = default_prefs
        if "ui_screen" in tables:
            row = con.execute("SELECT screen_json FROM ui_screen WHERE id=1").fetchone()
            if row:
                screen = json.loads(row["screen_json"])
        if "ui_prefs" in tables:
            row = con.execute("SELECT * FROM ui_prefs WHERE id=1").fetchone()
            if row:
                prefs = {
                    "focus": row["focus"] or "",
                    "hidden_kinds": json.loads(row["hidden_kinds"] or "[]"),
                    "updated_at": row["updated_at"],
                }
        return screen, prefs
    finally:
        con.close()


def _read_feed() -> dict:
    settings = Settings.from_env()
    data = payload(settings.db_path)
    screen, prefs = _read_ui_state(settings.db_path)
    return {**data, "ui_screen": screen, "ui_prefs": prefs}


async def radio_feed(_request: Request) -> JSONResponse:
    feed = await asyncio.to_thread(_read_feed)
    return JSONResponse(feed, headers={"Cache-Control": "no-store"})


async def curate_ui_endpoint(request: Request) -> JSONResponse:
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > 4096:
        return JSONResponse({"error": "Request body is too large"}, status_code=413)
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "Expected a JSON request body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Expected a JSON object"}, status_code=400)
    instruction = body.get("instruction", "")
    if not isinstance(instruction, str) or len(instruction) > 1000:
        return JSONResponse(
            {"error": "instruction must be a string of at most 1000 characters"},
            status_code=422,
        )

    settings = Settings.from_env()
    if not settings.ui_curator_enabled:
        return JSONResponse(
            {"error": "Dynamic UI curator is disabled"}, status_code=409
        )
    store = await asyncio.to_thread(Store, settings.db_path)
    curator = await asyncio.to_thread(build_ui_curator, store, settings.interests)
    screen = await curator(instruction)
    return JSONResponse({"ui_screen": screen}, headers={"Cache-Control": "no-store"})


def _parse_range(range_header: str | None, size: int) -> tuple[int, int] | None:
    if not range_header:
        return 0, size - 1
    try:
        unit, value = range_header.split("=", 1)
        if unit != "bytes":
            return None
        first, last = value.split("-", 1)
        if first:
            start = int(first)
            end = int(last) if last else size - 1
        else:
            length = int(last)
            start, end = max(0, size - length), size - 1
        if start > end or start >= size or start < 0:
            return None
        return start, min(end, size - 1)
    except ValueError:
        return None


async def radio_media(request: Request) -> Response:
    settings = Settings.from_env()
    media = _media_file(settings.db_path)
    if media is None:
        return JSONResponse(
            {"error": "No local recording is available"}, status_code=404
        )

    size = media.stat().st_size
    byte_range = _parse_range(request.headers.get("range"), size)
    if byte_range is None:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{size}", "Accept-Ranges": "bytes"},
        )
    start, end = byte_range
    length = end - start + 1

    def chunks() -> Iterator[bytes]:
        with media.open("rb") as audio:
            audio.seek(start)
            remaining = length
            while remaining:
                chunk = audio.read(min(64 * 1024, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    return StreamingResponse(
        chunks(),
        status_code=206 if request.headers.get("range") else 200,
        media_type=mimetypes.guess_type(media.name)[0] or "application/octet-stream",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Length": str(length),
            **(
                {"Content-Range": f"bytes {start}-{end}/{size}"}
                if request.headers.get("range")
                else {}
            ),
        },
    )


app = Starlette(
    routes=[
        Route("/radio/feed", radio_feed, methods=["GET"]),
        Route("/radio/ui/curate", curate_ui_endpoint, methods=["POST"]),
        Route("/radio/media", radio_media, methods=["GET"]),
    ]
)
