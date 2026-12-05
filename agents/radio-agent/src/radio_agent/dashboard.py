"""Read-only dashboard: zdarzenia, notatki, liczniki i integralność audytu."""

import argparse
import hashlib
import html
import json
import mimetypes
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


def _latest_source(con: sqlite3.Connection) -> str:
    if not table_exists(con, "audit"):
        return ""
    row = con.execute(
        "SELECT input FROM audit WHERE node='capture' ORDER BY id DESC LIMIT 1"
    ).fetchone()
    return str(row["input"] or "") if row else ""


def _media_file(db_path: Path, recordings_dir: Path | None = None) -> Path | None:
    if not db_path.exists():
        return None
    con = _connect(db_path)
    try:
        source = _latest_source(con)
    finally:
        con.close()

    if not source or urlparse(source).scheme:
        return None
    path = Path(source).expanduser()
    if not path.is_absolute():
        path = (Path.cwd() / path).resolve()
    else:
        path = path.resolve()
    recordings_dir = (
        recordings_dir or Path(__file__).resolve().parents[2] / "data" / "recordings"
    ).resolve()
    try:
        path.relative_to(recordings_dir)
    except ValueError:
        return None
    if path.is_file() and path.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"}:
        return path
    return None


def _source_display(source: str) -> str:
    if not source:
        return "Nieustalone"
    parsed = urlparse(source)
    if parsed.scheme:
        return f"{parsed.hostname or parsed.scheme}{parsed.path}"
    return Path(source).name or source


def _progress(row: dict | None, source_eof: bool = False) -> dict:
    if not row:
        return {
            "active": False,
            "complete": False,
            "node": None,
            "stage": "Brak danych o pracy agenta",
            "decision": "",
        }
    decision = str(row.get("decision") or "")
    node = row.get("node") or ""
    if source_eof and node in {"capture", "speak"}:
        return {
            "active": False,
            "complete": True,
            "node": "end",
            "stage": "Plik został przetworzony do końca",
            "decision": decision,
        }
    stages = {
        "capture": "Odbieranie audio",
        "transcribe": "Transkrypcja audio",
        "summarize": "Analiza i podsumowanie",
        "save_notes": "Zapisywanie podsumowania i notatek",
        "save_events": "Weryfikacja i aktualizacja zdarzeń",
        "curate_ui": "Dobieranie widoku dashboardu",
        "approve": "Wysłano prośbę o zgodę operatora",
        "approval": "Zapis decyzji operatora",
        "speak": "Odczyt podsumowania",
        "backup": "Tworzenie kopii zapasowej",
    }
    graph_nodes = {
        "capture",
        "transcribe",
        "summarize",
        "save_notes",
        "save_events",
        "curate_ui",
        "approve",
        "speak",
    }
    recent = time.time() - float(row.get("ts") or 0) <= 120
    is_graph_node = node in graph_nodes
    stage = stages.get(node)
    if not stage:
        stage = (
            "Nasłuch nie został uruchomiony (tryb diagnostyczny)"
            if "[stub] nasłuch nie jest uruchamiany" in decision
            else "Oczekiwanie na nasłuch"
        )
    return {
        "active": recent and is_graph_node,
        "complete": False,
        "node": node if is_graph_node else None,
        "stage": stage,
        "decision": decision,
        "ts": row.get("ts"),
    }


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
            "last_summary": None,
            "audit": [],
            "segments": [],
            "progress": _progress(None),
            "source": "Nieustalone",
            "audio_available": False,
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

        last_summary = None
        if table_exists(con, "digests"):
            row = con.execute(
                "SELECT summary FROM digests ORDER BY ts DESC LIMIT 1"
            ).fetchone()
            last_summary = row["summary"] if row else None

        audit_rows = []
        latest_audit = None
        if table_exists(con, "audit"):
            rows = con.execute(
                "SELECT id, ts, node, model, decision, duration_ms "
                "FROM audit ORDER BY id DESC LIMIT 20"
            ).fetchall()
            audit_rows = [dict(row) for row in reversed(rows)]
            latest_audit = dict(rows[0]) if rows else None
            source = _latest_source(con)
            capture = con.execute(
                "SELECT decision FROM audit WHERE node='capture' ORDER BY id DESC LIMIT 1"
            ).fetchone()
            source_eof = bool(capture and "EOF" in (capture["decision"] or ""))
        else:
            source = ""
            source_eof = False

        segments = []
        if table_exists(con, "segments"):
            rows = con.execute(
                "SELECT id, ts, text FROM segments ORDER BY ts DESC LIMIT 30"
            ).fetchall()
            segments = [dict(row) for row in reversed(rows)]

        ok, audit_total, bad_id = verify_audit(db_path)
        return {
            "generated_at": time.time(),
            "counts": counts,
            "events": events,
            "notes": notes,
            "last_summary": last_summary,
            "segments": segments,
            "audit": audit_rows,
            "progress": _progress(latest_audit, source_eof),
            "source": _source_display(source),
            "audio_available": _media_file(db_path) is not None,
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

    segments = []
    for segment in data["segments"]:
        segments.append(
            f'<article class="card transcript"><div class="meta">segment #{segment["id"]} · '
            f"{_esc(_time(segment['ts']))}</div><p>{_esc(segment['text'])}</p></article>"
        )
    wave_bars = "".join("<span></span>" for _ in range(28))

    script = """<script>
const stageNames = ["Odbieranie audio","Transkrypcja audio","Analiza i podsumowanie","Zapisywanie podsumowania i notatek","Weryfikacja i aktualizacja zdarzeń","Odczyt podsumowania"];
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmtTime = (ts) => ts ? new Date(ts * 1000).toLocaleTimeString() : "";
function updateSteps(stage, active) {
  const idx = stageNames.indexOf(stage);
  $("agent-steps").innerHTML = stageNames.map((name, i) =>
    `<span class="step ${i === idx && active ? "current" : (idx >= 0 && i < idx ? "past" : "")}">${esc(name)}</span>`
  ).join("");
}
function updateEvents(rows) {
  $("events").innerHTML = rows.length ? rows.map(e => `<article class="card event">
    <div class="top"><strong>#${e.id} · ${esc(e.event_type)}</strong><span class="urgency">pilność ${e.urgency}/5</span></div>
    <div class="meta">${esc(e.location || "lokalizacja nieznana")} · ${esc(fmtTime(e.last_ts))} · zgłoszeń: ${e.count}</div>
    ${e.casualties == null ? "" : `<div class="meta">Poszkodowani: ${e.casualties}</div>`}
    <p>${esc(e.description)}</p>${e.verified ? "" : '<span class="warn">⚠ niepotwierdzony cytat</span>'}
  </article>`).join("") : "<p>Brak zdarzeń.</p>";
}
function updateSegments(rows) {
  const pane = $("segments");
  const wasNearBottom = pane.scrollHeight - pane.scrollTop - pane.clientHeight < 60;
  pane.innerHTML = rows.length ? rows.map(s => `<article class="card transcript">
    <div class="meta">segment #${s.id} · ${esc(fmtTime(s.ts))}</div><p>${esc(s.text)}</p>
  </article>`).join("") : '<p class="muted">Czekam na pierwsze fragmenty audio…</p>';
  if (wasNearBottom) pane.scrollTop = pane.scrollHeight;
}
async function refreshDashboard() {
  try {
    const response = await fetch("/api/data", {cache:"no-store"});
    if (!response.ok) throw new Error("HTTP " + response.status);
    const d = await response.json();
    const active = d.progress.active;
    $("status-dot").className = "dot " + (active ? "active" : (d.progress.complete ? "done" : ""));
    $("progress-card").classList.toggle("is-active", active);
    $("agent-status").textContent = active ? "Radio Agent pracuje" : (d.progress.complete ? "Przetwarzanie MP3 zakończone" : "Oczekiwanie na pracę agenta");
    $("agent-stage").textContent = d.progress.stage;
    $("agent-decision").textContent = d.progress.decision || "";
    $("radio-source").textContent = d.source;
    updateSteps(d.progress.stage, active);
    $("count-segments").textContent = d.counts.segments;
    $("count-digests").textContent = d.counts.digests;
    $("count-events").textContent = d.counts.events;
    $("count-notes").textContent = d.counts.notes;
    $("count-reports").textContent = d.counts.event_reports;
    $("count-audit").textContent = d.audit_integrity.total;
    $("events-chip").textContent = d.counts.events + " zapisane";
    $("segments-chip").textContent = d.counts.segments + " segmentów";
    const audit = d.audit_integrity;
    $("audit-status").textContent = audit.ok ? "OK" : "NARUSZONA od wpisu #" + audit.bad_id;
    $("audit-status").className = audit.ok ? "ok" : "bad";
    $("audit").innerHTML = d.audit.length ? d.audit.map(r => `<li><code>#${r.id}</code> ${esc(fmtTime(r.ts))} <b>${esc(r.node)}</b> → ${esc(r.decision)} <span>(${r.duration_ms} ms)</span></li>`).join("") : "<li>Brak wpisów.</li>";
    $("notes").innerHTML = d.notes.length ? d.notes.map(n => `<article class="card note">
      <div class="top"><strong>#${n.id} · ${esc(n.title)}</strong><span class="urgency">ważność ${n.importance}/5</span></div>
      <div class="meta">${esc(n.category)} · ${esc(fmtTime(n.ts))}</div><p>${esc(n.detail)}</p>
    </article>`).join("") : "<p>Brak notatek.</p>";
    $("audio-hint").textContent = d.audio_available ? "MP3 z katalogu nagrań — możesz odsłuchać." : "Odtwarzacz pojawi się, gdy źródłem będzie lokalny MP3 z katalogu nagrań.";
    const player = $("radio-audio");
    if (d.audio_available && player.getAttribute("src") !== "/media") player.setAttribute("src", "/media");
    player.hidden = !d.audio_available;
    $("audio-card").classList.toggle("playing", !player.paused && !player.ended);
    updateEvents(d.events);
    updateSegments(d.segments);
  } catch (error) {
    $("agent-status").textContent = "Brak połączenia z bazą agenta";
    $("agent-decision").textContent = String(error);
  }
}
updateSteps(__STAGE__, __ACTIVE__);
const player = $("radio-audio");
for (const event of ["play", "pause", "ended"]) {
  player.addEventListener(event, () => $("audio-card").classList.toggle("playing", !player.paused && !player.ended));
}
setInterval(refreshDashboard, __INTERVAL__);
</script>"""
    script = (
        script.replace(
            "__STAGE__", json.dumps(data["progress"]["stage"], ensure_ascii=False)
        )
        .replace("__ACTIVE__", str(data["progress"]["active"]).lower())
        .replace("__INTERVAL__", str(max(1000, refresh_s) * 1000))
    )

    return f"""<!doctype html>
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Radio Agent — Dashboard</title>
<style>
* {{ box-sizing:border-box }}
:root {{ color-scheme:dark; font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif; background:#080d12; color:#e7edf4 }}
body {{ min-width:320px; min-height:100vh; margin:0; background:radial-gradient(ellipse at 18% -12%,#12342d 0,transparent 36%),radial-gradient(ellipse at 88% 0%,#17223a 0,transparent 32%),#080d12; color:#e7edf4 }}
header {{ border-bottom:1px solid #ffffff12; background:#080d12c9; backdrop-filter:blur(18px); padding:22px max(24px,calc((100vw - 1560px)/2)) }}
.header-inner {{ display:flex; align-items:center; gap:16px }}
.brand-mark {{ display:grid; width:48px; height:48px; place-items:center; border:1px solid #39d6a033; border-radius:15px; background:linear-gradient(145deg,#13372e,#111c28); color:#6ee7b7; font-size:1.35rem; font-weight:800; box-shadow:0 8px 36px #10b98118 }}
.eyebrow {{ margin:0 0 3px; color:#71d9b2; font-size:.7rem; font-weight:800; letter-spacing:.2em; text-transform:uppercase }}
header h1 {{ margin:0; font-size:1.2rem; letter-spacing:.02em }}
header small {{ display:block; margin-top:5px; color:#81909e }}
main {{ max-width:1600px; margin:auto; padding:24px }}
.grid {{ display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px }}
.card,.progress,.audio-box,.chat-panel {{ border:1px solid #ffffff12; border-radius:16px; background:linear-gradient(145deg,#121a23ed,#0d141ced); box-shadow:0 12px 36px #0003,inset 0 1px #ffffff08 }}
.card {{ padding:16px; margin:10px 0 }}
.stat {{ position:relative; overflow:hidden; min-height:108px; padding:18px 20px; text-align:left }}
.stat::after {{ position:absolute; right:-28px; bottom:-50px; width:110px; height:110px; border:1px solid #34d39917; border-radius:50%; content:"" }}
.stat b {{ display:block; color:#f4f8fb; font-size:1.8rem; line-height:1.1 }}
.stat div {{ margin-top:9px; color:#95a3b1; font-size:.84rem }}
.top {{ display:flex; justify-content:space-between; gap:8px }}
.meta {{ margin-top:6px; color:#91a0ae; font-size:.84rem }}
.urgency {{ color:#fda4af; font-size:.8rem; font-weight:750 }}
.warn {{ color:#fbbf24 }} .ok {{ color:#6ee7b7 }} .bad {{ color:#fda4af }}
.workspace {{ display:grid; grid-template-columns:minmax(0,1.15fr) minmax(360px,.85fr); gap:18px; align-items:start }}
.chat-panel {{ position:sticky; top:12px; padding:14px }}
.chat-panel iframe {{ width:100%; height:calc(100vh - 155px); min-height:560px; border:1px solid #ffffff16; border-radius:11px; background:#0b1118 }}
.chat-panel .chat-link {{ display:flex; justify-content:space-between; margin:1px 2px 12px; color:#8ee8c2; font-size:.85rem; text-decoration:none }}
.chat-panel .chat-link:hover {{ color:#c6ffe7 }}
@media(max-width:980px) {{ .workspace {{ grid-template-columns:1fr }} .chat-panel {{ position:static }} .chat-panel iframe {{ height:720px }} }}
.top-grid {{ display:grid; grid-template-columns:minmax(280px,.9fr) minmax(360px,1.1fr); gap:14px }}
.progress,.audio-box {{ position:relative; overflow:hidden; min-height:206px; margin:0 0 14px; padding:20px }}
.progress.is-active {{ border-color:#34d39944; box-shadow:0 0 40px #10b9810c,inset 0 1px #ffffff0a }}
.progress-head {{ display:flex; align-items:center; gap:11px; font-size:1.02rem; font-weight:750 }}
.dot {{ flex:0 0 auto; width:11px; height:11px; border-radius:50%; background:#667482 }}
.dot.active {{ background:#4ade80; box-shadow:0 0 0 5px #4ade8022; animation:pulse 1.4s infinite }}
.dot.done {{ background:#60a5fa; box-shadow:0 0 0 5px #60a5fa18 }}
.progress p {{ line-height:1.55 }}
.progress #agent-stage {{ color:#b9f4dc }}
.steps {{ display:flex; flex-wrap:wrap; gap:7px; margin-top:16px }}
.step {{ border:1px solid #ffffff10; border-radius:999px; background:#ffffff06; color:#8e9ba8; padding:6px 10px; font-size:.72rem }}
.step.current {{ border-color:#34d39955; background:#10b9811c; color:#a7f3d0; font-weight:750 }}
.step.past {{ border-color:#60a5fa30; background:#60a5fa0d; color:#9dbfe8 }}
.audio-title {{ display:flex; align-items:center; justify-content:space-between; gap:10px }}
.audio-title strong {{ font-size:.98rem }}
.audio-tag {{ border:1px solid #ffffff16; border-radius:999px; color:#9ba9b7; padding:5px 9px; font-size:.67rem; letter-spacing:.1em }}
.playing .audio-tag {{ border-color:#34d39955; color:#6ee7b7 }}
.visualizer {{ display:flex; align-items:center; justify-content:center; gap:4px; height:72px; margin:8px 0 12px; overflow:hidden }}
.visualizer span {{ width:5px; height:var(--bar-height,18px); border-radius:6px; background:linear-gradient(180deg,#34d399,#5279dd); opacity:.52; transform:scaleY(.38); transform-origin:center; transition:opacity .25s }}
.visualizer span:nth-child(4n) {{ --bar-height:42px }} .visualizer span:nth-child(4n+1) {{ --bar-height:26px }} .visualizer span:nth-child(4n+2) {{ --bar-height:55px }} .visualizer span:nth-child(4n+3) {{ --bar-height:34px }}
.playing .visualizer span {{ opacity:.95; animation:wave .8s ease-in-out infinite alternate }}
.playing .visualizer span:nth-child(3n) {{ animation-delay:-.4s }} .playing .visualizer span:nth-child(4n) {{ animation-delay:-.2s }}
.audio-box audio {{ width:100%; height:40px; margin-top:2px; accent-color:#34d399 }}
.muted {{ color:#8e9ba8 }}
.section-heading {{ display:flex; align-items:center; justify-content:space-between; gap:10px; margin:26px 0 10px }}
h2 {{ margin:0; font-size:1.08rem; letter-spacing:.01em }}
.count-chip {{ border:1px solid #ffffff12; border-radius:999px; color:#a8b5c1; padding:4px 9px; font-size:.72rem }}
.event {{ border-left:2px solid #fb7185 }}
.note {{ border-left:2px solid #60a5fa }}
.transcript {{ border-left:2px solid #34d399 }}
.event p,.note p,.transcript p {{ margin:10px 0 0; color:#d5dde5; line-height:1.65; white-space:pre-wrap }}
.transcript-list {{ max-height:650px; overflow:auto; padding-right:4px; scrollbar-color:#32404e transparent; scrollbar-width:thin }}
.transcript-list .card {{ background:#0e161e }}
details {{ margin-top:22px; border:1px solid #ffffff12; border-radius:13px; background:#ffffff04; padding:14px 16px }}
summary {{ color:#bcc8d3; cursor:pointer; font-weight:650 }}
details h2 {{ margin-top:18px }}
.audit {{ max-height:320px; overflow:auto; border:1px solid #ffffff0e; border-radius:10px; background:#080d12a8; padding:12px 12px 12px 38px; color:#c3ced8; font-size:.84rem }}
.audit li {{ padding:5px 0; line-height:1.5 }}
.audit code {{ color:#83c9ad }}
.audit span {{ color:#82909d }}
.integrity-line {{ margin:16px 2px 8px; color:#9ba8b5; font-size:.85rem }}
.integrity-line b {{ color:#6ee7b7 }}
@keyframes pulse {{ 50% {{ box-shadow:0 0 0 9px #4ade8010 }} }}
@keyframes wave {{ to {{ transform:scaleY(1); filter:brightness(1.3) }} }}
@media(max-width:760px) {{ main {{ padding:16px }} .grid {{ grid-template-columns:repeat(2,minmax(0,1fr)) }} .top-grid {{ grid-template-columns:1fr }} header {{ padding:18px 16px }} .progress,.audio-box {{ min-height:unset }} }}
@media(max-width:460px) {{ .grid {{ grid-template-columns:1fr 1fr; gap:8px }} .stat {{ min-height:92px; padding:14px }} .stat b {{ font-size:1.55rem }} .step {{ font-size:.66rem }} }}
@media(prefers-reduced-motion:reduce) {{ *,*::before,*::after {{ animation-duration:.01ms!important; animation-iteration-count:1!important; scroll-behavior:auto!important }} }}
</style></head><body>
<header><div class="header-inner"><div class="brand-mark" aria-hidden="true">R</div><div><p class="eyebrow">Radio operations · live monitoring</p><h1>Radio Agent</h1><small>Panel nasłuchu i analizy zdarzeń · ostatnia aktualizacja: {_esc(_time(data["generated_at"]))}</small></div></div></header>
<main>
<div class="top-grid">
<section class="progress {"is-active" if data["progress"]["active"] else ""}" id="progress-card">
<div class="progress-head"><span id="status-dot" class="dot {"active" if data["progress"]["active"] else "done" if data["progress"]["complete"] else ""}"></span>
<span id="agent-status" aria-live="polite">{"Radio Agent pracuje" if data["progress"]["active"] else "Przetwarzanie MP3 zakończone" if data["progress"]["complete"] else "Oczekiwanie na pracę agenta"}</span></div>
<p>Etap: <b id="agent-stage">{_esc(data["progress"]["stage"])}</b></p>
<div class="steps" id="agent-steps"></div>
<p class="meta" id="agent-decision">{_esc(data["progress"].get("decision", ""))}</p>
<p class="meta">Źródło: <b id="radio-source">{_esc(data["source"])}</b></p>
</section>
<section class="audio-box" id="audio-card">
<div class="audio-title"><strong>Odsłuch audycji / nagrania</strong><span class="audio-tag">AUDIO</span></div>
<p class="meta" id="audio-hint">{"MP3 dostępne do odsłuchu." if data["audio_available"] else "Odtwarzacz pojawi się, gdy źródłem będzie lokalny MP3 z katalogu nagrań."}</p>
<div class="visualizer" aria-hidden="true">{wave_bars}</div>
<audio id="radio-audio" controls preload="none" {"src='/media'" if data["audio_available"] else "hidden"}></audio>
</section>
</div>
<section class="grid">
<article class="card stat"><b id="count-segments">{counts["segments"]}</b><div>segmentów</div></article>
<article class="card stat"><b id="count-digests">{counts["digests"]}</b><div>podsumowań</div></article>
<article class="card stat"><b id="count-events">{counts["events"]}</b><div>zdarzeń</div></article>
<article class="card stat"><b id="count-notes">{counts["notes"]}</b><div>notatek</div></article>
<article class="card stat"><b id="count-reports">{counts["event_reports"]}</b><div>raportów zdarzeń</div></article>
<article class="card stat"><b id="count-audit">{integrity["total"]}</b><div>wpisów w audycie</div></article>
</section>
<p class="integrity-line">Integralność łańcucha audytu: <b id="audit-status" class="{status_class}">{status}</b></p>
<div class="workspace">
<div>
<div class="section-heading"><h2>Zdarzenia</h2><span class="count-chip" id="events-chip">{counts["events"]} zapisane</span></div><section id="events">{"".join(events) or "<p class='muted'>Brak zdarzeń.</p>"}</section>
<div class="section-heading"><h2>Transkrypcja na żywo</h2><span class="count-chip" id="segments-chip">{counts["segments"]} segmentów</span></div><section class="transcript-list" id="segments">{"".join(segments) or "<p class='muted'>Czekam na pierwsze fragmenty audio…</p>"}</section>
<details><summary>Notatki i dziennik audytu</summary>
<h2>Notatki</h2><section id="notes">{"".join(notes) or "<p>Brak notatek.</p>"}</section>
<h2>Ostatni audyt etapów</h2><ul class="audit" id="audit">{"".join(audit) or "<li>Brak wpisów.</li>"}</ul>
</details>
</div>
<aside class="chat-panel">
<a class="chat-link" href="http://localhost:3000" target="_blank" rel="noopener">Otwórz Chat UI w osobnej karcie ↗</a>
<iframe src="http://localhost:3000" title="Agent Chat UI"></iframe>
</aside>
</div>
</main>
{script}</body></html>"""


class DashboardHandler(BaseHTTPRequestHandler):
    db_path: Path
    refresh_s: int

    def _send_media(self):
        media = _media_file(self.db_path)
        if media is None:
            self.send_error(404, "Brak lokalnego pliku MP3 w katalogu nagrań")
            return

        size = media.stat().st_size
        start, end = 0, size - 1
        range_header = self.headers.get("Range")
        if range_header:
            try:
                unit, value = range_header.split("=", 1)
                if unit != "bytes":
                    raise ValueError
                first, last = value.split("-", 1)
                if first:
                    start = int(first)
                    end = int(last) if last else size - 1
                else:
                    length = int(last)
                    start = max(0, size - length)
                if start > end or start >= size:
                    raise ValueError
                end = min(end, size - 1)
            except ValueError:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return

        length = end - start + 1
        self.send_response(206 if range_header else 200)
        self.send_header(
            "Content-Type",
            mimetypes.guess_type(media.name)[0] or "application/octet-stream",
        )
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        if range_header:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            with media.open("rb") as audio:
                audio.seek(start)
                remaining = length
                while remaining:
                    chunk = audio.read(min(64 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except OSError:
            return

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/media":
            self._send_media()
            return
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
