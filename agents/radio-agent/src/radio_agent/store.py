"""SQLite: transkrypcja, podsumowania i notatki. Czyta to też agent czatu."""

import sqlite3
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS segments (id INTEGER PRIMARY KEY, ts REAL, text TEXT);
CREATE TABLE IF NOT EXISTS digests  (id INTEGER PRIMARY KEY, ts REAL, summary TEXT);
CREATE TABLE IF NOT EXISTS notes    (id INTEGER PRIMARY KEY, ts REAL, title TEXT, detail TEXT,
                                     importance INTEGER, category TEXT);
"""


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._c() as c:
            c.executescript(SCHEMA)

    def _c(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def add_segment(self, text: str, ts: float | None = None) -> None:
        with self._c() as c:
            c.execute(
                "INSERT INTO segments(ts, text) VALUES (?, ?)",
                (ts or time.time(), text),
            )

    def add_digest(self, summary: str) -> None:
        with self._c() as c:
            c.execute(
                "INSERT INTO digests(ts, summary) VALUES (?, ?)", (time.time(), summary)
            )

    def add_notes(self, notes: list[dict]) -> None:
        with self._c() as c:
            c.executemany(
                "INSERT INTO notes(ts, title, detail, importance, category) VALUES (?,?,?,?,?)",
                [
                    (
                        time.time(),
                        n["title"],
                        n["detail"],
                        n["importance"],
                        n.get("category", ""),
                    )
                    for n in notes
                ],
            )

    def recent_notes(self, hours: float = 24, min_importance: int = 1) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM notes WHERE ts >= ? AND importance >= ? ORDER BY importance DESC, ts DESC",
                (time.time() - hours * 3600, min_importance),
            ).fetchall()
        return [dict(r) for r in rows]

    def recent_digests(self, n: int = 5) -> list[dict]:
        with self._c() as c:
            return [
                dict(r)
                for r in c.execute(
                    "SELECT * FROM digests ORDER BY ts DESC LIMIT ?", (n,)
                )
            ]

    def search_segments(self, query: str, limit: int = 20) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM segments WHERE text LIKE ? ORDER BY ts DESC LIMIT ?",
                (f"%{query}%", limit),
            ).fetchall()
        return [dict(r) for r in rows]

    def tail(self, n: int = 10) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM segments ORDER BY ts DESC LIMIT ?", (n,)
            ).fetchall()
        return [dict(r) for r in reversed(rows)]
