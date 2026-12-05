"""SQLite: transkrypcja, podsumowania i notatki. Czyta to też agent czatu."""

import hashlib
import json
import sqlite3
import time
from pathlib import Path

from radio_agent.events import DEDUP_WINDOW_H, normalize_type, same_event

SCHEMA = """
CREATE TABLE IF NOT EXISTS segments (id INTEGER PRIMARY KEY, ts REAL, text TEXT);
CREATE TABLE IF NOT EXISTS digests  (id INTEGER PRIMARY KEY, ts REAL, summary TEXT);
CREATE TABLE IF NOT EXISTS notes    (id INTEGER PRIMARY KEY, ts REAL, title TEXT, detail TEXT,
                                     importance INTEGER, category TEXT);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY, first_ts REAL, last_ts REAL, event_type TEXT, location TEXT,
    casualties INTEGER, urgency INTEGER, description TEXT, count INTEGER DEFAULT 1,
    verified INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS event_reports (
    id INTEGER PRIMARY KEY, event_id INTEGER, ts REAL, evidence TEXT, description TEXT,
    verified INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY, ts REAL, node TEXT, model TEXT, input TEXT, params TEXT,
    decision TEXT, duration_ms INTEGER, prev_hash TEXT, hash TEXT);
CREATE TABLE IF NOT EXISTS ui_screen (
    id INTEGER PRIMARY KEY CHECK (id = 1), updated_at REAL, screen_json TEXT);
CREATE TABLE IF NOT EXISTS ui_prefs (
    id INTEGER PRIMARY KEY CHECK (id = 1), focus TEXT, hidden_kinds TEXT,
    updated_at REAL);
"""

# Kolumny dodane po pierwszej wersji schematu (migracja działa też na starych bazach).
MIGRATIONS = [
    ("notes", "segment_ids", "TEXT DEFAULT '[]'"),
    ("notes", "approval", "TEXT DEFAULT ''"),
    ("events", "segment_ids", "TEXT DEFAULT '[]'"),
    ("events", "approval", "TEXT DEFAULT ''"),
    ("event_reports", "segment_ids", "TEXT DEFAULT '[]'"),
]
APPROVAL_TABLES = {"notes", "events"}

AUDIT_INPUT_MAX = 2000
AUDIT_DECISION_MAX = 1000
GENESIS = "0" * 64


def _audit_hash(
    prev: str, ts: float, node: str, model: str, inp: str, params: str, decision: str
) -> str:
    body = "\x1f".join([prev, repr(ts), node, model, inp, params, decision])
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class Store:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._c() as c:
            c.executescript(SCHEMA)
            for table, col, decl in MIGRATIONS:
                cols = {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
                if col not in cols:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")

    def _c(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        if "segment_ids" in d:
            try:
                d["segment_ids"] = json.loads(d["segment_ids"] or "[]")
            except ValueError:
                d["segment_ids"] = []
        return d

    def add_segment(self, text: str, ts: float | None = None) -> int:
        with self._c() as c:
            return c.execute(
                "INSERT INTO segments(ts, text) VALUES (?, ?)",
                (ts or time.time(), text),
            ).lastrowid

    def get_segments(self, ids: list[int]) -> list[dict]:
        """Pełny tekst wskazanych segmentów (źródło do weryfikacji cytatu przez operatora)."""
        ids = [int(i) for i in ids][:50]
        if not ids:
            return []
        with self._c() as c:
            rows = c.execute(
                f"SELECT * FROM segments WHERE id IN ({','.join('?' * len(ids))}) ORDER BY ts",
                ids,
            ).fetchall()
        return [dict(r) for r in rows]

    def set_approval(self, table: str, ids: list[int], status: str) -> None:
        """Zapisuje decyzję operatora (approved / rejected / timeout / ...). Dane nigdy nie są kasowane."""
        if table not in APPROVAL_TABLES:
            raise ValueError(f"approval nie dotyczy tabeli {table}")
        if not ids:
            return
        with self._c() as c:
            c.execute(
                f"UPDATE {table} SET approval = ? WHERE id IN ({','.join('?' * len(ids))})",
                [status, *ids],
            )

    def add_digest(self, summary: str) -> None:
        with self._c() as c:
            c.execute(
                "INSERT INTO digests(ts, summary) VALUES (?, ?)", (time.time(), summary)
            )

    def add_notes(self, notes: list[dict]) -> list[int]:
        ids = []
        with self._c() as c:
            for n in notes:
                ids.append(
                    c.execute(
                        "INSERT INTO notes(ts, title, detail, importance, category, segment_ids) VALUES (?,?,?,?,?,?)",
                        (
                            time.time(),
                            n["title"],
                            n["detail"],
                            n["importance"],
                            n.get("category", ""),
                            json.dumps(n.get("segment_ids", [])),
                        ),
                    ).lastrowid  # fmt: skip
                )
        return ids

    def counts(self) -> dict:
        with self._c() as c:
            return {
                t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("segments", "digests", "notes", "events", "audit")
            }

    def recent_notes(self, hours: float = 24, min_importance: int = 1) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM notes WHERE ts >= ? AND importance >= ? ORDER BY importance DESC, ts DESC",
                (time.time() - hours * 3600, min_importance),
            ).fetchall()
        return [self._row(r) for r in rows]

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

    def save_ui_screen(self, screen: dict) -> dict:
        now = time.time()
        payload = {**screen, "updated_at": now}
        with self._c() as c:
            c.execute(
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
        with self._c() as c:
            row = c.execute("SELECT screen_json FROM ui_screen WHERE id = 1").fetchone()
        return json.loads(row["screen_json"]) if row else None

    def save_ui_prefs(
        self, focus: str = "", hidden_kinds: list[str] | None = None
    ) -> dict:
        if len(focus) > 200:
            raise ValueError("focus must be 200 characters or fewer")
        allowed = {
            "hero_alert",
            "summary_brief",
            "highlight_cards",
            "live_transcript",
            "suggested_actions",
            "quiet_state",
        }
        hidden = list(dict.fromkeys(hidden_kinds or []))
        invalid = set(hidden) - allowed
        if invalid:
            raise ValueError(f"Unknown UI block kinds: {', '.join(sorted(invalid))}")
        now = time.time()
        with self._c() as c:
            c.execute(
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
        with self._c() as c:
            row = c.execute("SELECT * FROM ui_prefs WHERE id = 1").fetchone()
        if not row:
            return {"focus": "", "hidden_kinds": [], "updated_at": None}
        return {
            "focus": row["focus"] or "",
            "hidden_kinds": json.loads(row["hidden_kinds"] or "[]"),
            "updated_at": row["updated_at"],
        }

    # --- zdarzenia (ustrukturyzowane raporty z deduplikacją) -------------------------------
    def upsert_event(self, ev: dict, ts: float | None = None) -> tuple[int, bool]:
        """Zapisuje zdarzenie albo dolicza zgłoszenie do istniejącego. Zwraca (id, czy_nowe)."""
        ts = ts or time.time()
        etype = normalize_type(ev["event_type"])
        verified = int(bool(ev.get("verified")))
        seg_new = list(ev.get("segment_ids", []))
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM events WHERE event_type = ? AND last_ts >= ? ORDER BY last_ts DESC",
                (etype, ts - DEDUP_WINDOW_H * 3600),
            ).fetchall()
            match = next((dict(r) for r in rows if same_event(ev, dict(r))), None)
            if match is None:
                cur = c.execute(
                    "INSERT INTO events(first_ts, last_ts, event_type, location, casualties, urgency,"
                    " description, count, verified, segment_ids) VALUES (?,?,?,?,?,?,?,1,?,?)",
                    (ts, ts, etype, ev.get("location", ""), ev.get("casualties"), ev["urgency"],
                     ev["description"], verified, json.dumps(seg_new)),
                )  # fmt: skip
                eid, is_new = cur.lastrowid, True
            else:
                eid, is_new = match["id"], False
                casualties = max(
                    (
                        x
                        for x in (match["casualties"], ev.get("casualties"))
                        if x is not None
                    ),
                    default=None,
                )
                higher = ev["urgency"] > match["urgency"]
                seg_old = self._row(match)["segment_ids"]
                segs = seg_old + [i for i in seg_new if i not in seg_old]
                c.execute(
                    "UPDATE events SET last_ts=?, count=count+1, casualties=?, urgency=?, description=?,"
                    " location=?, verified=?, segment_ids=? WHERE id=?",
                    (ts, casualties, max(match["urgency"], ev["urgency"]),
                     ev["description"] if higher else match["description"],
                     match["location"] or ev.get("location", ""), max(match["verified"], verified),
                     json.dumps(segs), eid),
                )  # fmt: skip
            c.execute(
                "INSERT INTO event_reports(event_id, ts, evidence, description, verified, segment_ids) VALUES (?,?,?,?,?,?)",
                (
                    eid,
                    ts,
                    ev.get("evidence", ""),
                    ev["description"],
                    verified,
                    json.dumps(seg_new),
                ),
            )
        return eid, is_new

    def get_event(self, event_id: int) -> dict | None:
        with self._c() as c:
            r = c.execute(
                "SELECT * FROM events WHERE id = ?", (int(event_id),)
            ).fetchone()
        return self._row(r) if r else None

    def recent_events(self, hours: float = 24, min_urgency: int = 1) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM events WHERE last_ts >= ? AND urgency >= ? ORDER BY urgency DESC, last_ts DESC",
                (time.time() - hours * 3600, min_urgency),
            ).fetchall()
        return [self._row(r) for r in rows]

    def event_reports(self, event_id: int) -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM event_reports WHERE event_id = ? ORDER BY ts",
                (event_id,),
            ).fetchall()
        return [self._row(r) for r in rows]

    # --- dziennik audytowy („Czarna Skrzynka”) z łańcuchem haszy ----------------------------
    def add_audit(
        self,
        node: str,
        inp: str = "",
        model: str = "",
        params: dict | None = None,
        decision: str = "",
        duration_ms: int = 0,
    ) -> int:
        """Dopisuje wpis; każdy zawiera hasz poprzedniego, więc edycja historii jest wykrywalna."""
        inp, decision = str(inp)[:AUDIT_INPUT_MAX], str(decision)[:AUDIT_DECISION_MAX]
        pjson = json.dumps(
            params or {}, ensure_ascii=False, sort_keys=True, default=str
        )
        ts = time.time()
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        try:
            c.execute("BEGIN IMMEDIATE")  # łańcuch musi być zapisywany szeregowo
            row = c.execute(
                "SELECT hash FROM audit ORDER BY id DESC LIMIT 1"
            ).fetchone()
            prev = row[0] if row else GENESIS
            h = _audit_hash(prev, ts, node, model, inp, pjson, decision)
            cur = c.execute(
                "INSERT INTO audit(ts, node, model, input, params, decision, duration_ms, prev_hash, hash)"
                " VALUES (?,?,?,?,?,?,?,?,?)",
                (ts, node, model, inp, pjson, decision, duration_ms, prev, h),
            )
            c.execute("COMMIT")
            return cur.lastrowid
        except Exception:
            c.execute("ROLLBACK") if c.in_transaction else None
            raise
        finally:
            c.close()

    def recent_audit(self, n: int = 20, node_prefix: str = "") -> list[dict]:
        with self._c() as c:
            rows = c.execute(
                "SELECT * FROM audit WHERE node LIKE ? ORDER BY id DESC LIMIT ?",
                (node_prefix + "%", n),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def verify_audit(self) -> tuple[bool, int, int | None]:
        """Sprawdza łańcuch haszy. Zwraca (ok, liczba_wpisów, id_pierwszego_uszkodzonego_wpisu)."""
        prev, n = GENESIS, 0
        with self._c() as c:
            for r in c.execute("SELECT * FROM audit ORDER BY id"):
                n += 1
                expect = _audit_hash(
                    prev,
                    r["ts"],
                    r["node"],
                    r["model"],
                    r["input"],
                    r["params"],
                    r["decision"],
                )
                if r["prev_hash"] != prev or r["hash"] != expect:
                    return False, n, r["id"]
                prev = r["hash"]
        return True, n, None
