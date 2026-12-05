"""Read-only dashboard: zdarzenia, notatki, liczniki i integralność audytu."""

import argparse
import hashlib
import html
import json
import sqlite3
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

GENESIS = "0" * 64


def _audit_hash(prev, ts, node, model, inp, params, decision):
    body = "\x1f".join([prev, repr(ts), node, model, inp, params, decision])
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def verify_audit(db_path: Path) -> tuple[bool, int, int | None]:
    prev, count = GENESIS, 0
    if not db_path.exists():
        return True, 0, None
    con = _connect(db_path)
    try:
        for row in con.execute(
            "SELECT id, ts, node, model, input, params, decision, prev_hash, hash FROM audit ORDER BY id"
        ):
            count += 1
            expect = _audit_hash(
                prev,
                row["ts"],
                row["node"],
                row["model"],
                row["input"] or "",
                row["params"] or "{}",
                row["decision"] or "",
            )
            if row["prev_hash"] != prev or row["hash"] != expect:
                return False, count, row["id"]
            prev = row["hash"]
        return True, count, None
    finally:
        con.close()


def _connect(db_path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db_path.resolve()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only=ON")
    return con


def table_exists(con: sqlite3.Connection, table: str) -> bool:
    return (
        con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        is not None
    )


def payload(db_path: Path) -> dict:
    if not db_path.exists():
        return {
            "generated_at": time.time(),
            "counts": {
                "segments": 0,
                "digests": 0,
                "notes": 0,
                "events": 0,
                "event_reports": 0,
                "audit": 0,
            },
            "events": [],
            "notes": [],
            "audit": [],
            "audit_integrity": {"ok": True, "total": 0, "bad_id": None},
        }
    con = _connect(db_path)
    try:
        counts = {}
        for table in (
            "segments",
            "digests",
            "notes",
            "events",
            "event_reports",
            "audit",
        ):
            counts[table] = (
                con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                if table_exists(con, table)
                else 0
            )

        events = []
        if table_exists(con, "events"):
            rows = con.execute(
                "SELECT id, last_ts, event_type, location, casualties, urgency, "
                "description, count, verified, approval FROM events "
                "ORDER BY urgency DESC, last_ts DESC LIMIT 100"
            ).fetchall()
            events = [dict(row) for row in rows]

        notes = []
        if table_exists(con, "notes"):
            rows = con.execute(
                "SELECT id, ts, title, detail, importance, category, approval "
                "FROM notes ORDER BY importance DESC, ts DESC LIMIT 100"
            ).fetchall()
            notes = [dict(row) for row in rows]

        audit_rows = []
        if table_exists(con, "audit"):
            rows = con.execute(
                "SELECT id, ts, node, model, decision, duration_ms "
                "FROM audit ORDER BY id DESC LIMIT 20"
            ).fetchall()
            audit_rows = [dict(row) for row in reversed(rows)]

        ok, audit_total, bad_id = verify_audit(db_path)
        return {
            "generated_at": time.time(),
            "counts": counts,
            "events": events,
            "notes": notes,
            "audit": audit_rows,
            "audit_integrity": {"ok": ok, "total": audit_total, "bad_id": bad_id},
        }
    finally:
        con.close()


def _time(ts: float) -> str:
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts)))
    except (TypeError, ValueError):
        return "-"


def _esc(value) -> str:
    return html.escape(str(value if value is not None else ""), quote=True)


def page(db_path: Path, refresh_s: int) -> str:
    data = payload(db_path)
    integrity = data["audit_integrity"]
    status = "OK" if integrity["ok"] else f"NARUSZONA od wpisu #{integrity['bad_id']}"
    status_class = "ok" if integrity["ok"] else "bad"
    counts = data["counts"]

    events = []
    for e in data["events"]:
        check = (
            "" if e["verified"] else '<span class="warn">⚠ niepotwierdzony cytat</span>'
        )
        approval = _esc(e["approval"]) if e["approval"] else ""
        casualties = (
            f'<div class="meta">Poszkodowani: {_esc(e["casualties"])}</div>'
            if e["casualties"] is not None
            else ""
        )
        events.append(
            f"""<article class="card event">
<div class="top"><strong>#{e["id"]} · {_esc(e["event_type"])}</strong><span class="urgency">pilność {e["urgency"]}/5</span></div>
<div class="meta">{_esc(e["location"] or "lokalizacja nieznana")} · {_esc(_time(e["last_ts"]))} · zgłoszeń: {e["count"]}</div>
{casualties}
<p>{_esc(e["description"])}</p>
<div>{check}{(" · zgoda: " + approval) if approval else ""}</div>
</article>"""
        )

    notes = []
    for n in data["notes"]:
        approval = _esc(n["approval"]) if n["approval"] else ""
        notes.append(
            f"""<article class="card note">
<div class="top"><strong>#{n["id"]} · {_esc(n["title"])}</strong><span class="urgency">ważność {n["importance"]}/5</span></div>
<div class="meta">{_esc(n["category"])} · {_esc(_time(n["ts"]))}</div>
<p>{_esc(n["detail"])}</p>
{("<div>zgoda: " + approval + "</div>") if approval else ""}
</article>"""
        )

    audit = []
    for row in data["audit"]:
        audit.append(
            f"<li><code>#{row['id']}</code> {_esc(_time(row['ts']))} "
            f"<b>{_esc(row['node'])}</b> → {_esc(row['decision'])} "
            f"<span>({_esc(row['duration_ms'])} ms)</span></li>"
        )

    return f"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Radio Agent — Dashboard</title>
<style>
body {{ font-family: system-ui,sans-serif; margin:0; background:#eef3f7; color:#17212b }}
header {{ background:#12263a; color:white; padding:18px 24px }}
main {{ max-width:1100px; margin:auto; padding:20px }}
.grid {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px }}
.card {{ background:white; border-radius:10px; padding:14px; margin:10px 0; box-shadow:0 1px 4px #0001 }}
.stat {{ text-align:center }} .top {{ display:flex; justify-content:space-between; gap:8px }}
.meta {{ color:#5d6875; font-size:.9em; margin-top:5px }}
.urgency {{ color:#9b1c31; font-weight:bold }}
.warn {{ color:#9b6500 }} .ok {{ color:#1f7a46 }} .bad {{ color:#ad1d31 }}
.columns {{ display:grid; grid-template-columns:1fr 1fr; gap:16px }}
.audit {{ background:white; border-radius:10px; padding:12px 28px }}
@media(max-width:760px) {{ .grid,.columns {{ grid-template-columns:1fr }} }}
.workspace {{ display:grid; grid-template-columns:minmax(0,1.15fr) minmax(360px,.85fr); gap:16px; align-items:start }}
.chat-panel {{ position:sticky; top:12px; background:white; border-radius:10px; padding:12px; box-shadow:0 1px 4px #0001 }}
.chat-panel iframe {{ width:100%; height:calc(100vh - 145px); min-height:560px; border:1px solid #d5dee7; border-radius:8px; background:white }}
.chat-panel .chat-link {{ display:block; margin-bottom:8px; color:#315f91 }}
@media(max-width:980px) {{ .workspace {{ grid-template-columns:1fr }} .chat-panel {{ position:static }} .chat-panel iframe {{ height:720px }} }}
</style></head><body>
<header><h1>Radio Agent — zdarzenia kryzysowe</h1><small>Ostatnia aktualizacja: {_esc(_time(data["generated_at"]))}</small></header>
<main>
<section class="grid">
<article class="card stat"><b>{counts["segments"]}</b><div>segmentów</div></article>
<article class="card stat"><b>{counts["digests"]}</b><div>podsumowań</div></article>
<article class="card stat"><b>{counts["events"]}</b><div>zdarzeń</div></article>
</section>
<p>Notatki: <b>{counts["notes"]}</b> · raporty: <b>{counts["event_reports"]}</b> · audyt: <b class="{status_class}">{status}</b> ({integrity["total"]} wpisów)</p>
<div class="workspace">
<div>
<div class="columns"><section><h2>Zdarzenia</h2>{"".join(events) or "<p>Brak zdarzeń.</p>"}</section>
<section><h2>Notatki</h2>{"".join(notes) or "<p>Brak notatek.</p>"}</section></div>
<h2>Ostatni audyt</h2><ul class="audit">{"".join(audit) or "<li>Brak wpisów.</li>"}</ul>
</div>
<aside class="chat-panel">
<a class="chat-link" href="http://localhost:3000" target="_blank" rel="noopener">Otwórz Chat UI w osobnej karcie ↗</a>
<iframe src="http://localhost:3000" title="Agent Chat UI"></iframe>
</aside>
</div>
</main></body></html>"""


class DashboardHandler(BaseHTTPRequestHandler):
    db_path: Path
    refresh_s: int

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/healthz":
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/api/data":
            try:
                body = json.dumps(payload(self.db_path), ensure_ascii=False).encode()
            except sqlite3.Error as exc:
                body = json.dumps({"error": str(exc)}, ensure_ascii=False).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if path == "/":
            body = page(self.db_path, self.refresh_s).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def log_message(self, format, *args):
        return


def serve(db_path: Path, host: str = "127.0.0.1", port: int = 8765, refresh_s: int = 5):
    DashboardHandler.db_path = db_path
    DashboardHandler.refresh_s = refresh_s
    server = ThreadingHTTPServer((host, port), DashboardHandler)
    server.serve_forever(poll_interval=0.5)


def main():
    ap = argparse.ArgumentParser(description="Dashboard Radio Agent (read-only)")
    ap.add_argument("--db", default="")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--refresh", type=int, default=5)
    args = ap.parse_args()
    db_path = (
        Path(args.db)
        if args.db
        else Path(__file__).resolve().parents[2] / "data" / "radio.db"
    )
    serve(db_path, args.host, args.port, args.refresh)


if __name__ == "__main__":
    main()
