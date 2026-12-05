"""Prosty HTTP API odczytu aktualnego ekranu i presetów."""

import asyncio
import json
import sqlite3

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from ui_agent.config import Settings


async def ui_state(request: Request) -> JSONResponse:
    del request
    settings = await asyncio.to_thread(Settings.from_env)

    def read_state() -> dict:
        if not settings.db_path.exists():
            return {"ui_screen": None, "ui_prefs": {"focus": "", "hidden_kinds": [], "updated_at": None}, "presets": []}
        connection = sqlite3.connect(f"file:{settings.db_path.resolve()}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        try:
            tables = {
                row["name"]
                for row in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            screen = None
            prefs = {"focus": "", "hidden_kinds": [], "updated_at": None}
            presets = []
            if "ui_screen" in tables:
                row = connection.execute(
                    "SELECT screen_json FROM ui_screen WHERE id=1"
                ).fetchone()
                if row:
                    screen = json.loads(row["screen_json"])
            if "ui_prefs" in tables:
                row = connection.execute(
                    "SELECT * FROM ui_prefs WHERE id=1"
                ).fetchone()
                if row:
                    prefs = {
                        "focus": row["focus"] or "",
                        "hidden_kinds": json.loads(row["hidden_kinds"] or "[]"),
                        "updated_at": row["updated_at"],
                    }
            if "ui_presets" in tables:
                presets = [
                    dict(row)
                    for row in connection.execute(
                        "SELECT name, description, updated_at FROM ui_presets ORDER BY updated_at DESC"
                    )
                ]
            return {"ui_screen": screen, "ui_prefs": prefs, "presets": presets}
        finally:
            connection.close()

    return JSONResponse(
        await asyncio.to_thread(read_state),
        headers={"Cache-Control": "no-store"},
    )


app = Starlette(routes=[Route("/ui/state", ui_state, methods=["GET"])])
