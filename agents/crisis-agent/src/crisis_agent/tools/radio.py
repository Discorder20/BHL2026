"""Read-only narzędzia do danych Radio Agent w lokalnej bazie SQLite."""

from __future__ import annotations

import math
import os
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path

from langchain_core.tools import tool

AGENTS_DIR = Path(__file__).resolve().parents[4]
DEFAULT_RADIO_DB = AGENTS_DIR / "radio-agent" / "data" / "radio.db"


def _db_path() -> Path:
    return Path(os.environ.get("RADIO_DB", str(DEFAULT_RADIO_DB)))


def _connect_readonly() -> sqlite3.Connection | None:
    path = _db_path()
    if not path.is_file():
        return None
    connection = sqlite3.connect(
        f"{path.resolve().as_uri()}?mode=ro",
        uri=True,
        timeout=5,
    )
    connection.row_factory = sqlite3.Row
    return connection


def _unavailable() -> list[dict]:
    return [
        {
            "status": "unavailable",
            "message": "Baza Radio Agent nie istnieje lub nie jest dostępna do odczytu.",
        }
    ]


def _read_error(error: sqlite3.OperationalError) -> list[dict]:
    return [{"status": "error", "message": f"Nie można odczytać danych radia: {error}"}]


def _format_rows(rows: list[sqlite3.Row], table: str) -> list[dict]:
    results: list[dict] = []
    for row in rows:
        item = dict(row)
        timestamp = item.get("ts")
        if isinstance(timestamp, (int, float)):
            item["time_utc"] = datetime.fromtimestamp(timestamp, UTC).isoformat(
                timespec="seconds"
            )
        item["source"] = f"radio-agent:{table}#{item['id']}"
        results.append(item)
    return results


@tool
def get_radio_alerts(hours: float = 24, min_importance: int = 1) -> list[dict]:
    """Odczytuje notatki radiowe z zadanego okresu, wraz z ID i statusem."""
    if not math.isfinite(hours) or not 0 < hours <= 24 * 30:
        return [
            {
                "status": "invalid_input",
                "message": "hours musi być w zakresie (0, 720].",
            }
        ]
    if not 1 <= min_importance <= 5:
        return [
            {
                "status": "invalid_input",
                "message": "min_importance musi być w zakresie 1–5.",
            }
        ]

    connection = _connect_readonly()
    if connection is None:
        return _unavailable()
    try:
        columns = {
            row["name"] for row in connection.execute("PRAGMA table_info(notes)")
        }
        fields = ["id", "ts", "title", "detail", "importance", "category"]
        if "approval" in columns:
            fields.append("approval")
        rows = connection.execute(
            f"SELECT {', '.join(fields)} FROM notes "
            "WHERE ts >= ? AND importance >= ? "
            "ORDER BY importance DESC, ts DESC LIMIT 30",
            (time.time() - hours * 3600, min_importance),
        ).fetchall()
        return _format_rows(rows, "notes") or [
            {"status": "empty", "message": "Brak notatek radiowych w zadanym okresie."}
        ]
    except sqlite3.OperationalError as error:
        return _read_error(error)
    finally:
        connection.close()


@tool
def get_radio_summaries(n: int = 5) -> list[dict]:
    """Odczytuje ostatnie podsumowania modelu zapisane przez Radio Agent."""
    if not 1 <= n <= 20:
        return [{"status": "invalid_input", "message": "n musi być w zakresie 1–20."}]

    connection = _connect_readonly()
    if connection is None:
        return _unavailable()
    try:
        rows = connection.execute(
            "SELECT id, ts, summary FROM digests ORDER BY ts DESC LIMIT ?",
            (n,),
        ).fetchall()
        return _format_rows(rows, "digests") or [
            {"status": "empty", "message": "Brak zapisanych podsumowań radia."}
        ]
    except sqlite3.OperationalError as error:
        return _read_error(error)
    finally:
        connection.close()


@tool
def search_radio_transcript(query: str, limit: int = 20) -> list[dict]:
    """Wyszukuje tekst w transkrypcji; wyniki zawierają ID i czas źródła."""
    normalized_query = query.strip()
    if not normalized_query or len(normalized_query) > 200:
        return [
            {
                "status": "invalid_input",
                "message": "query musi zawierać od 1 do 200 znaków.",
            }
        ]
    if not 1 <= limit <= 50:
        return [
            {"status": "invalid_input", "message": "limit musi być w zakresie 1–50."}
        ]

    escaped_query = (
        normalized_query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    )
    connection = _connect_readonly()
    if connection is None:
        return _unavailable()
    try:
        rows = connection.execute(
            "SELECT id, ts, text FROM segments "
            "WHERE text LIKE ? ESCAPE '\\' ORDER BY ts DESC LIMIT ?",
            (f"%{escaped_query}%", limit),
        ).fetchall()
        return _format_rows(rows, "segments") or [
            {"status": "empty", "message": "Brak trafień w transkrypcji."}
        ]
    except sqlite3.OperationalError as error:
        return _read_error(error)
    finally:
        connection.close()


@tool
def get_latest_radio_transcript(n: int = 10) -> list[dict]:
    """Odczytuje ostatnie fragmenty transkrypcji w kolejności chronologicznej."""
    if not 1 <= n <= 50:
        return [{"status": "invalid_input", "message": "n musi być w zakresie 1–50."}]

    connection = _connect_readonly()
    if connection is None:
        return _unavailable()
    try:
        rows = connection.execute(
            "SELECT id, ts, text FROM segments ORDER BY ts DESC LIMIT ?",
            (n,),
        ).fetchall()
        return _format_rows(list(reversed(rows)), "segments") or [
            {"status": "empty", "message": "Brak fragmentów transkrypcji."}
        ]
    except sqlite3.OperationalError as error:
        return _read_error(error)
    finally:
        connection.close()
