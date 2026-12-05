"""SQLite access for radio data, dynamic UI state, preferences and presets."""

import json
import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS segments (id INTEGER PRIMARY KEY, ts REAL, text TEXT);
CREATE TABLE IF NOT EXISTS digests (id INTEGER PRIMARY KEY, ts REAL, summary TEXT);
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY, ts REAL, title TEXT, detail TEXT,
    importance INTEGER, category TEXT, segment_ids TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, ts REAL, node TEXT, kind TEXT,
    message TEXT, data TEXT
);
CREATE TABLE IF NOT EXISTS ui_screen (
    id INTEGER PRIMARY KEY CHECK (id = 1), updated_at REAL, screen_json TEXT
);
CREATE TABLE IF NOT EXISTS ui_prefs (
    id INTEGER PRIMARY KEY CHECK (id = 1), focus TEXT, hidden_kinds TEXT,
    updated_at REAL
);
CREATE TABLE IF NOT EXISTS ui_presets (
    name TEXT PRIMARY KEY, description TEXT, screen_json TEXT, updated_at REAL
);
"""


class UIStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._c() as connection:
            connection.execute("PRAGMA journal_mode=WAL;")
            connection.executescript(SCHEMA)
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(notes)")}
            if "segment_ids" not in columns:
                connection.execute("ALTER TABLE notes ADD COLUMN segment_ids TEXT")

    def _c(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path, timeout=10.0)
        connection.row_factory = sqlite3.Row
        return connection

    def save_ui_screen(self, screen: dict) -> dict:
        now = time.time()
        payload = {**screen, "updated_at": now}
        with self._c() as connection:
            connection.execute(
                """
                INSERT INTO ui_screen(id, updated_at, screen_json)
                VALUES (1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    screen_json = excluded.screen_json
                """,
                (now, json.dumps(payload, ensure_ascii=False)),
            )
        return payload

    def get_ui_screen(self) -> dict | None:
        with self._c() as connection:
            row = connection.execute(
                "SELECT screen_json FROM ui_screen WHERE id = 1"
            ).fetchone()
        if not row:
            return None
        try:
            return json.loads(row["screen_json"])
        except (TypeError, json.JSONDecodeError):
            return None

    def save_ui_prefs(self, focus: str = "", hidden_kinds: list[str] | None = None) -> dict:
        now = time.time()
        hidden = hidden_kinds or []
        with self._c() as connection:
            connection.execute(
                """
                INSERT INTO ui_prefs(id, focus, hidden_kinds, updated_at)
                VALUES (1, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    focus = excluded.focus,
                    hidden_kinds = excluded.hidden_kinds,
                    updated_at = excluded.updated_at
                """,
                (focus, json.dumps(hidden, ensure_ascii=False), now),
            )
        return {"focus": focus, "hidden_kinds": hidden, "updated_at": now}

    def get_ui_prefs(self) -> dict:
        with self._c() as connection:
            row = connection.execute("SELECT * FROM ui_prefs WHERE id = 1").fetchone()
        if not row:
            return {"focus": "", "hidden_kinds": [], "updated_at": None}
        try:
            hidden = json.loads(row["hidden_kinds"] or "[]")
        except (TypeError, json.JSONDecodeError):
            hidden = []
        return {
            "focus": row["focus"] or "",
            "hidden_kinds": hidden,
            "updated_at": row["updated_at"],
        }

    def save_preset(self, name: str, description: str, screen: dict) -> dict:
        now = time.time()
        key = name.strip().lower()
        with self._c() as connection:
            connection.execute(
                """
                INSERT INTO ui_presets(name, description, screen_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    description = excluded.description,
                    screen_json = excluded.screen_json,
                    updated_at = excluded.updated_at
                """,
                (key, description, json.dumps(screen, ensure_ascii=False), now),
            )
        return {"name": key, "description": description, "updated_at": now}

    def get_preset(self, name: str) -> dict | None:
        with self._c() as connection:
            row = connection.execute(
                "SELECT * FROM ui_presets WHERE name = ?", (name.strip().lower(),)
            ).fetchone()
        if not row:
            return None
        try:
            screen = json.loads(row["screen_json"])
        except (TypeError, json.JSONDecodeError):
            return None
        return {"name": row["name"], "description": row["description"], "screen": screen}

    def list_presets(self) -> list[dict]:
        with self._c() as connection:
            rows = connection.execute(
                "SELECT name, description, updated_at FROM ui_presets ORDER BY updated_at DESC"
            ).fetchall()
        return [dict(row) for row in rows]

    def recent_digests(self, n: int = 5) -> list[dict]:
        with self._c() as connection:
            rows = connection.execute(
                "SELECT * FROM digests ORDER BY ts DESC LIMIT ?", (n,)
            ).fetchall()
        return [dict(row) for row in rows]

    def recent_notes(self, hours: float = 24, min_importance: int = 1) -> list[dict]:
        with self._c() as connection:
            rows = connection.execute(
                """
                SELECT * FROM notes
                WHERE ts >= ? AND importance >= ?
                ORDER BY importance DESC, ts DESC
                """,
                (time.time() - hours * 3600, min_importance),
            ).fetchall()
        return [dict(row) for row in rows]

    def search_notes(
        self, topic: str = "", min_importance: int = 1, hours: float = 24
    ) -> list[dict]:
        like = f"%{topic.strip()}%"
        with self._c() as connection:
            if topic.strip():
                rows = connection.execute(
                    """
                    SELECT * FROM notes
                    WHERE ts >= ? AND importance >= ?
                      AND (title LIKE ? OR detail LIKE ? OR category LIKE ?)
                    ORDER BY importance DESC, ts DESC LIMIT 30
                    """,
                    (time.time() - hours * 3600, min_importance, like, like, like),
                ).fetchall()
            else:
                rows = connection.execute(
                    """
                    SELECT * FROM notes
                    WHERE ts >= ? AND importance >= ?
                    ORDER BY importance DESC, ts DESC LIMIT 30
                    """,
                    (time.time() - hours * 3600, min_importance),
                ).fetchall()
        return [dict(row) for row in rows]

    def search_segments(self, query: str, limit: int = 20) -> list[dict]:
        with self._c() as connection:
            rows = connection.execute(
                "SELECT * FROM segments WHERE text LIKE ? ORDER BY ts DESC LIMIT ?",
                (f"%{query}%", limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def tail(self, n: int = 20) -> list[dict]:
        with self._c() as connection:
            rows = connection.execute(
                "SELECT * FROM segments ORDER BY ts DESC LIMIT ?", (n,)
            ).fetchall()
        return [dict(row) for row in reversed(rows)]

    def recent_events(self, limit: int = 20) -> list[dict]:
        with self._c() as connection:
            columns = {
                row["name"] for row in connection.execute("PRAGMA table_info(events)")
            }
            if "ts" in columns:
                rows = connection.execute(
                    "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            elif "last_ts" in columns:
                rows = connection.execute(
                    """
                    SELECT *, last_ts AS ts
                    FROM events
                    ORDER BY id DESC LIMIT ?
                    """,
                    (limit,),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
        return [dict(row) for row in rows]
