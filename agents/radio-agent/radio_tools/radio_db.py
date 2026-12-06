"""Narzędzia `radio-db`: odczyt SQL (tylko SELECT, połączenie read-only) + zapis wyłącznie przez walidowane narzędzia."""

import re
import sqlite3
import time

from radio_tools.blackbox import maybe_backup
from radio_tools.common import DB_PATH, audited, norm

MAX_ROWS = 200

SCHEMA = """
CREATE TABLE IF NOT EXISTS segments (id INTEGER PRIMARY KEY, ts REAL, text TEXT);
CREATE TABLE IF NOT EXISTS digests  (id INTEGER PRIMARY KEY, ts REAL, summary TEXT);
CREATE TABLE IF NOT EXISTS notes    (id INTEGER PRIMARY KEY, ts REAL, title TEXT, detail TEXT,
                                     importance INTEGER, category TEXT);
"""


def _rw() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DB_PATH, timeout=5)
    c.executescript(SCHEMA)
    c.row_factory = sqlite3.Row
    return c


def _ro(restricted: bool = True) -> sqlite3.Connection:
    """Połączenie tylko do odczytu (mode=ro + query_only). restricted=True dodaje authorizer: tylko SELECT/READ/FUNCTION."""
    if not DB_PATH.is_file():
        raise FileNotFoundError(f"Brak bazy radia: {DB_PATH}")
    c = sqlite3.connect(
        f"{DB_PATH.resolve().as_uri()}?mode=ro", uri=True, timeout=5
    )
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only = ON")
    if not restricted:
        return c
    ok = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}

    def authorizer(action, *_):
        return sqlite3.SQLITE_OK if action in ok else sqlite3.SQLITE_DENY

    c.set_authorizer(authorizer)
    deadline = time.monotonic() + 3
    c.set_progress_handler(lambda: 1 if time.monotonic() > deadline else 0, 10000)  # przerwij zbyt długie zapytania
    return c


def db_schema() -> dict:
    """Tabele i kolumny bazy radiowej (ts = epoch w sekundach)."""
    with _ro(restricted=False) as c:  # stałe, wewnętrzne zapytania (PRAGMA) — bez danych od modelu
        out = {}
        for (name,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"):
            out[name] = [r["name"] for r in c.execute(f"PRAGMA table_info({name})")]
        return out


def sql_select(query: str, limit: int = 50) -> dict:
    """Wykonuje pojedyncze zapytanie SELECT (tylko odczyt). Czas: ts to epoch, np. WHERE ts > strftime('%s','now')-3600."""
    q = query.strip().rstrip(";")
    if ";" in q or not re.match(r"(?is)^(select|with)\b", q):
        raise ValueError("Dozwolone jest jedno zapytanie SELECT.")
    limit = max(1, min(limit, MAX_ROWS))
    try:
        with _ro() as c:
            rows = c.execute(q).fetchmany(limit + 1)
    except sqlite3.DatabaseError as e:
        raise ValueError(f"Zapytanie odrzucone: {e}") from e
    return {"rows": [dict(r) for r in rows[:limit]], "obcięto": len(rows) > limit}


def count_reports(slowa_kluczowe: list[str], minuty: int = 60, zrodlo: str = "segments") -> dict:
    """Ile zgłoszeń z ostatnich `minuty` zawiera KTÓREKOLWIEK ze słów (podaj odmiany, np. ["Praga","Pragi","Pradze"]).

    zrodlo: 'segments' (surowa transkrypcja) lub 'notes' (notatki).
    """
    if zrodlo not in ("segments", "notes"):
        raise ValueError("zrodlo: segments | notes")
    if not slowa_kluczowe:
        raise ValueError("podaj co najmniej jedno słowo")
    col = "text" if zrodlo == "segments" else "title || ' ' || detail"
    since = time.time() - minuty * 60
    with _ro() as c:
        rows = c.execute(f"SELECT id, ts, {col} AS t FROM {zrodlo} WHERE ts >= ? ORDER BY ts DESC", (since,)).fetchall()
    keys = [norm(k) for k in slowa_kluczowe]
    hits = [r for r in rows if any(k in norm(r["t"]) for k in keys)]
    return {"liczba": len(hits), "okno_min": minuty, "ids": [r["id"] for r in hits][:50], "przyklad": hits[0]["t"][:200] if hits else None}


def add_note(title: str, detail: str, importance: int, category: str = "") -> dict:
    """Zapisuje notatkę (jedyna ścieżka zapisu). importance 1-5."""
    title, detail = title.strip(), detail.strip()
    if not title or not 1 <= importance <= 5 or len(title) > 200 or len(detail) > 2000:
        raise ValueError("title niepusty (<=200), importance 1-5, detail <=2000")
    if importance >= 4:
        maybe_backup("przed zapisem krytycznej notatki")  # kopia przed ważną zmianą (max co 5 min)
    with _rw() as c:
        cur = c.execute(
            "INSERT INTO notes(ts, title, detail, importance, category) VALUES (?,?,?,?,?)",
            (time.time(), title, detail, importance, category.strip()[:50]),
        )
        return {"id": cur.lastrowid, "zapisano": True}


TOOLS = [db_schema, sql_select, count_reports, add_note]
TOOLS = [audited("radio-db")(_f) for _f in TOOLS]  # audyt każdego wywołania
