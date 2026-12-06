"""HTTP API for the radio dashboard and dynamic UI curator."""

import asyncio
import dataclasses
import json
import mimetypes
import sqlite3
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from radio_agent.config import Settings
from radio_agent.dashboard import _media_file, payload
from radio_agent.graph import _production_deps, build_radio_graph
from radio_agent.io import MicrophoneAudioSource
from radio_agent.store import Store
from radio_agent.ui_agent import build_ui_curator
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

_RECORDING_SUFFIXES = {".mp3", ".wav", ".m4a", ".ogg"}
_listener_lock = asyncio.Lock()
_listener_task: asyncio.Task | None = None
_listener_source = ""
_listener_started: float | None = None
_listener_error: str | None = None
_microphone_source: MicrophoneAudioSource | None = None
_listener_uses_microphone = False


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
    return {
        **data,
        "ui_screen": screen,
        "ui_prefs": prefs,
        "listener": _listener_status(),
    }


def _recordings_dir() -> Path:
    return Path(__file__).resolve().parents[2] / "data" / "recordings"


def _available_recordings(directory: Path | None = None) -> list[dict[str, str]]:
    root = (directory or _recordings_dir()).resolve()
    if not root.is_dir():
        return []
    recordings = []
    for path in sorted(root.iterdir(), key=lambda item: item.name.casefold()):
        if path.suffix.lower() not in _RECORDING_SUFFIXES or not path.is_file():
            continue
        try:
            resolved = path.resolve()
            resolved.relative_to(root)
        except (OSError, ValueError):
            continue
        recordings.append({"name": path.name, "label": path.stem.replace("-", " ")})
    return recordings


def _stream_host(url: str) -> str | None:
    if not url or any(character.isspace() for character in url):
        return None
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        parsed.port
    except ValueError:
        return None
    if parsed.scheme not in {"http", "https", "rtmp", "icecast"} or not host:
        return None
    return host


def _custom_stream_host(url: object) -> str | None:
    if not isinstance(url, str) or len(url) > 2048:
        return None
    host = _stream_host(url)
    if host is None:
        return None
    try:
        parsed = urlsplit(url)
    except ValueError:
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return host


def _resolve_recording(name: object) -> Path | None:
    if not isinstance(name, str) or not name:
        return None
    for recording in _available_recordings():
        if recording["name"] == name:
            return _recordings_dir() / name
    return None


def _listener_status() -> dict:
    task = _listener_task
    active = task is not None and not task.done()
    return {
        "active": active,
        "source": _listener_source,
        "microphone": _listener_uses_microphone,
        "started_at": _listener_started,
        "error": _listener_error,
    }


async def _run_listener(deps: Any, graph: Any) -> None:
    global _listener_error, _microphone_source
    try:
        await graph.ainvoke({})
    except asyncio.CancelledError:
        raise
    except Exception as error:
        _listener_error = f"{type(error).__name__}: {error}"
        print(f"[radio] błąd grafu: {_listener_error}", file=sys.stderr)
    finally:
        close = getattr(deps.source, "close", None)
        if close:
            try:
                await close()
            except Exception as error:
                _listener_error = f"{type(error).__name__}: {error}"
                print(f"[radio] błąd zamykania źródła: {_listener_error}", file=sys.stderr)
        if deps.source is _microphone_source:
            _microphone_source = None


async def radio_feed(_request: Request) -> JSONResponse:
    feed = await asyncio.to_thread(_read_feed)
    return JSONResponse(feed, headers={"Cache-Control": "no-store"})


async def radio_sources(_request: Request) -> JSONResponse:
    stream_host = _stream_host(Settings.from_env().radio_url)
    return JSONResponse(
        {
            "recordings": _available_recordings(),
            "stream_available": stream_host is not None,
            "stream_label": f"Strumień · {stream_host}" if stream_host else None,
        },
        headers={"Cache-Control": "no-store"},
    )


async def radio_start(request: Request) -> JSONResponse:
    global _listener_task, _listener_source, _listener_started, _listener_error
    global _microphone_source, _listener_uses_microphone
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > 4096:
                return JSONResponse(
                    {"error": "Request body is too large"}, status_code=413
                )
        except ValueError:
            return JSONResponse(
                {"error": "Invalid content length"}, status_code=400
            )
    try:
        body = await request.json()
    except ValueError:
        return JSONResponse({"error": "Expected a JSON request body"}, status_code=400)
    if not isinstance(body, dict):
        return JSONResponse({"error": "Expected a JSON object"}, status_code=400)
    use_microphone = body.get("microphone") is True
    if use_microphone:
        mime_type = body.get("mime_type")
        if not isinstance(mime_type, str) or not mime_type.startswith("audio/webm"):
            return JSONResponse(
                {"error": "Microphone must provide WebM audio"},
                status_code=415,
            )
        source = "Mikrofon"
        source_label = source
    elif body.get("stream") is True:
        source_url = Settings.from_env().radio_url
        stream_host = _stream_host(source_url)
        if stream_host is None:
            return JSONResponse(
                {"error": "Configure a valid stream URL in RADIO_URL"},
                status_code=422,
            )
        source = source_url
        source_label = f"Strumień · {stream_host}"
    elif "stream_url" in body:
        source_url = body["stream_url"]
        if not isinstance(source_url, str):
            return JSONResponse(
                {"error": "Enter a valid stream URL without embedded credentials"},
                status_code=422,
            )
        stream_host = _custom_stream_host(source_url)
        if stream_host is None:
            return JSONResponse(
                {"error": "Enter a valid stream URL without embedded credentials"},
                status_code=422,
            )
        source = source_url
        source_label = f"Strumień · {stream_host}"
    else:
        recording = _resolve_recording(body.get("recording"))
        if recording is None:
            return JSONResponse(
                {"error": "Choose a configured stream or available local recording"},
                status_code=422,
            )
        source = str(recording)
        source_label = recording.name

    async with _listener_lock:
        if _listener_task is not None and not _listener_task.done():
            return JSONResponse(
                {"error": "Radio listening is already running"},
                status_code=409,
            )
        _microphone_source = None
        try:
            deps = await asyncio.to_thread(_production_deps, source)
            if use_microphone:
                _microphone_source = MicrophoneAudioSource(
                    deps.settings.chunk_seconds
                )
                await _microphone_source.start()
                deps.source = _microphone_source
                deps.settings = dataclasses.replace(
                    deps.settings, radio_url="Mikrofon"
                )
            graph = build_radio_graph(deps)
        except Exception as error:
            if use_microphone and _microphone_source is not None:
                await _microphone_source.close()
                _microphone_source = None
            detail = f"{type(error).__name__}: {error}"
            print(
                f"[radio] nie udało się uruchomić nasłuchu: {detail}",
                file=sys.stderr,
            )
            return JSONResponse(
                {"error": "Could not start radio listening", "detail": detail},
                status_code=500,
            )
        _listener_source = source_label
        _listener_uses_microphone = use_microphone
        _listener_started = time.time()
        _listener_error = None
        _listener_task = asyncio.create_task(_run_listener(deps, graph))

    return JSONResponse(
        {"listener": _listener_status()},
        status_code=202,
        headers={"Cache-Control": "no-store"},
    )


async def radio_audio(request: Request) -> Response:
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            chunk_length = int(content_length)
        except ValueError:
            return JSONResponse({"error": "Invalid content length"}, status_code=400)
        if chunk_length < 0:
            return JSONResponse({"error": "Invalid content length"}, status_code=400)
        if chunk_length > 1_048_576:
            return JSONResponse({"error": "Audio chunk is too large"}, status_code=413)
    if not request.headers.get("content-type", "").lower().startswith("audio/webm"):
        return JSONResponse({"error": "Expected WebM audio"}, status_code=415)
    chunk = await request.body()
    if len(chunk) > 1_048_576:
        return JSONResponse({"error": "Audio chunk is too large"}, status_code=413)
    if not chunk:
        return Response(status_code=204)
    async with _listener_lock:
        source = _microphone_source
        if (
            source is None
            or _listener_task is None
            or _listener_task.done()
        ):
            return JSONResponse(
                {"error": "Microphone listening is not running"}, status_code=409
            )
        try:
            await source.feed(chunk)
        except Exception as error:
            detail = f"{type(error).__name__}: {error}"
            print(f"[radio] nie przyjęto audio z mikrofonu: {detail}", file=sys.stderr)
            return JSONResponse(
                {"error": "Could not accept microphone audio", "detail": detail},
                status_code=500,
            )
    return Response(status_code=204)


async def radio_stop(_request: Request) -> JSONResponse:
    global _listener_task, _microphone_source
    microphone_source = None
    task = None
    async with _listener_lock:
        task = _listener_task
        if task is not None and not task.done():
            microphone_source = _microphone_source
            if microphone_source is not None:
                await microphone_source.finish()
            else:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
                _listener_task = None
    if microphone_source is not None and task is not None:
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=120)
        except TimeoutError:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        async with _listener_lock:
            if _listener_task is task:
                _listener_task = None
            if _microphone_source is microphone_source:
                _microphone_source = None
    return JSONResponse(
        {"listener": _listener_status()},
        headers={"Cache-Control": "no-store"},
    )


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
        Route("/radio/sources", radio_sources, methods=["GET"]),
        Route("/radio/start", radio_start, methods=["POST"]),
        Route("/radio/audio", radio_audio, methods=["POST"]),
        Route("/radio/stop", radio_stop, methods=["POST"]),
        Route("/radio/ui/curate", curate_ui_endpoint, methods=["POST"]),
        Route("/radio/media", radio_media, methods=["GET"]),
    ]
)
