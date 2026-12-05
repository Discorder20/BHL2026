"""Serwer ACP (Agent Client Protocol) po stdio, do uruchomienia w JetBrains Air.

UWAGA: stdout to kanał protokołu JSON-RPC. Nic innego tam nie pisz (logi -> stderr).

Operator w Air dostaje:
  /start [url|plik]  uruchamia graf radiowy (nasłuch → transkrypcja → podsumowania) w tle
  /stop              zatrzymuje nasłuch
  /status            stan nasłuchu i liczniki z bazy
  /raport [godziny]  zdarzenia i notatki z radia wg ważności (bez LLM, działa też gdy model padł)
  /zdarzenia [godz.] [min. pilność]  ustrukturyzowane raporty zdarzeń (zdeduplikowane, z licznikiem zgłoszeń)
  /audyt [n]         dziennik audytowy „Czarna Skrzynka” + weryfikacja łańcucha haszy
  /offline           które elementy stosu działają lokalnie, a które wymagają sieci
  /dashboard         uruchamia read-only dashboard w osobnym procesie
  dowolny tekst      pytanie do asystenta radiowego (LLM + narzędzia, widoczne tool calle)

Uruchomienie diagnostyczne bez modelu i ffmpeg: `python -m radio_agent.acp_server --stub`.
"""

import argparse
import asyncio
import os
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

from acp import Agent, InitializeResponse, NewSessionResponse, PromptResponse, run_agent
from acp.schema import (
    AgentCapabilities,
    AgentMessageChunk,
    AvailableCommand,
    AvailableCommandsUpdate,
    ContentToolCallContent,
    Implementation,
    TextContentBlock,
    ToolCallProgress,
    ToolCallStart,
)
from radio_agent.backup import make_backup
from radio_agent.config import Settings
from radio_agent.offline import offline_report
from radio_agent.procedures import ProcedureStore, format_procedures, translate_query
from radio_agent.store import Store

VERSION = "0.1.0"

COMMANDS = {
    "start": "Uruchom nasłuch radia (opcjonalnie: adres strumienia lub plik)",
    "stop": "Zatrzymaj nasłuch",
    "status": "Stan nasłuchu i liczniki",
    "raport": "Zdarzenia i notatki z radia wg ważności (opcjonalnie: liczba godzin)",
    "zdarzenia": "Zdeduplikowane raporty zdarzeń (opcjonalnie: godziny, min. pilność)",
    "procedura": "Procedura pierwszej pomocy z bazy offline (numer zdarzenia albo fraza)",
    "backup": "Kopia zapasowa bazy teraz (spójna, sprawdzona, z rotacją)",
    "dashboard": "Uruchom read-only dashboard i pokaż jego adres",
    "audyt": "Dziennik audytowy (Czarna Skrzynka): ostatnie wpisy i weryfikacja integralności",
    "offline": "Co działa lokalnie, a co wymaga sieci",
    "pomoc": "Lista komend",
}
HELP = (
    "Komendy: "
    + ", ".join(f"/{k}" for k in COMMANDS)
    + ". Inny tekst trafia do asystenta radiowego."
)

SEARCH_TOOLS = {"search_transcript", "find_procedure"}


def log(*a: Any) -> None:
    print(*a, file=sys.stderr, flush=True)


def _text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(
            b.get("text", "") if isinstance(b, dict) else str(b) for b in content
        )
    return str(content or "")


APPROVAL_TAGS = {
    "approved": " · ✔ zatwierdzone przez operatora",
    "rejected": " · ✖ odrzucone przez operatora",
    "timeout": " · … brak decyzji operatora (dane zachowane)",
    "no_operator": " · … brak aktywnej sesji operatora",
}


def _approval_tag(row: dict) -> str:
    a = row.get("approval") or ""
    return APPROVAL_TAGS.get(a, f" · zgoda: {a}" if a else "")


def _segments_tag(row: dict) -> str:
    ids = row.get("segment_ids") or []
    return " · źródło: " + ", ".join(f"[segment #{i}]" for i in ids) if ids else ""


def format_notes(notes: list[dict], hours: float) -> str:
    if not notes:
        return f"Brak notatek z ostatnich {hours:g} h."
    lines = [f"Notatki z ostatnich {hours:g} h (od najważniejszych):"]
    for n in notes:
        hhmm = time.strftime("%H:%M", time.localtime(n["ts"]))
        cat = f" · {n['category']}" if n.get("category") else ""
        lines.append(
            f"- ★{n['importance']} [nota #{n['id']}, {hhmm}] **{n['title']}**: {n['detail']}{cat}"
            f"{_segments_tag(n)}{_approval_tag(n)}"
        )
    return "\n".join(lines)


def format_events(events: list[dict], hours: float) -> str:
    if not events:
        return f"Brak zdarzeń z ostatnich {hours:g} h."
    lines = [f"Zdarzenia z ostatnich {hours:g} h (od najpilniejszych):"]
    for e in events:
        hhmm = time.strftime("%H:%M", time.localtime(e["last_ts"]))
        loc = e["location"] or "lokalizacja nieznana"
        extra = (
            f" · poszkodowani: {e['casualties']}"
            if e.get("casualties") is not None
            else ""
        )
        reports = f" · zgłoszeń: {e['count']}" if e["count"] > 1 else ""
        check = "" if e.get("verified") else " · ⚠ cytat niepotwierdzony w transkrypcji"
        lines.append(
            f"- ★{e['urgency']} [zdarzenie #{e['id']}, {hhmm}] **{e['event_type']}** — {loc}{extra}{reports}: "
            f"{e['description']}{check}{_segments_tag(e)}{_approval_tag(e)}"
        )
    return "\n".join(lines)


def format_audit(rows: list[dict], ok: bool, total: int, bad_id: int | None) -> str:
    head = (
        f"Integralność dziennika: OK ({total} wpisów, łańcuch haszy spójny)"
        if ok
        else f"Integralność dziennika: NARUSZONA od wpisu #{bad_id} (z {total} sprawdzonych)"
    )
    if not rows:
        return head + "\nBrak wpisów."
    lines = [head, f"Ostatnie {len(rows)} wpisów:"]
    for r in rows:
        hhmm = time.strftime("%H:%M:%S", time.localtime(r["ts"]))
        model = f" · {r['model']}" if r.get("model") else ""
        inp = " ".join((r.get("input") or "").split())
        inp = f" «{inp[:70]}{'…' if len(inp) > 70 else ''}»" if inp else ""
        lines.append(
            f"- [audyt #{r['id']}, {hhmm}] `{r['node']}`{model}{inp} ({r['duration_ms']} ms) → {r['decision']}"
        )
    return "\n".join(lines)


class Listener:
    """Uruchamia graf radiowy jako zadanie w tle w procesie serwera ACP."""

    def __init__(self, build_deps: Callable[[str | None], Any]):
        self._build = build_deps
        self.task: asyncio.Task | None = None
        self.deps: Any = None
        self.started: float | None = None
        self.error: str | None = None
        self.approver: Callable[[str, str], Awaitable[str]] | None = (
            None  # ustawia RadioAcpAgent
        )
        self._backup_task: asyncio.Task | None = None
        self._last_backup = 0.0
        self.last_backup: str = ""  # opis ostatniej kopii (do /status)

    async def backup(self, reason: str, min_gap_s: float = 0.0) -> str:
        """Kopia bazy (to_thread) + wpis do audytu. Nigdy nie rzuca wyjątku; min_gap_s ogranicza częstość."""
        d = self.deps
        if d is None or time.time() - self._last_backup < min_gap_s:
            return ""
        self._last_backup = time.time()
        s = d.settings
        try:
            info = await asyncio.to_thread(
                make_backup,
                s.db_path,
                s.backup_dir,
                s.backup_keep,
                Path(s.backup_extra_dir) if s.backup_extra_dir else None,
            )
            msg = f"{'OK' if info['ok'] else 'NIEZGODNA'} {Path(info['path']).name} (integrity: {info['integrity']}, {info['counts']['events']} zdarzeń, {info['counts']['audit']} wpisów audytu)"
            if info.get("extra_error"):
                msg += f"; drugi katalog: {info['extra_error']}"
        except Exception as e:  # noqa: BLE001
            msg = f"BŁĄD kopii: {type(e).__name__}: {e}"
            log(f"[backup] {msg}")
        self.last_backup = f"{time.strftime('%H:%M:%S')} {msg}"
        try:
            await asyncio.to_thread(
                d.store.add_audit, "backup", reason, "", None, msg, 0
            )
        except Exception as e:  # noqa: BLE001
            log(f"[audit] pominięto wpis (backup): {e}")
        return msg

    async def _backup_loop(self, every_s: float) -> None:
        while True:
            await asyncio.sleep(every_s)
            await self.backup("cyklicznie")

    @property
    def running(self) -> bool:
        return self.task is not None and not self.task.done()

    async def start(self, url: str | None = None) -> str:
        if self.running:
            return "Nasłuch już działa. Zatrzymaj go przez /stop."
        from radio_agent.graph import build_radio_graph

        self.deps = await asyncio.to_thread(self._build, url)
        if self.approver and self.deps.settings.approval:
            inner = self.approver

            async def approver(title: str, detail: str) -> str:
                await self.backup(
                    "przed zgodą operatora", min_gap_s=30
                )  # migawka zanim decyzja zmieni rekord
                return await inner(title, detail)

            self.deps.approver = approver
        if not self.deps.settings.radio_url:
            return "Brak źródła: podaj /start <adres lub plik> albo ustaw RADIO_URL w agents/.env."
        graph = build_radio_graph(self.deps)
        self.started, self.error = time.time(), None
        self.task = asyncio.create_task(self._run(graph))
        await self.backup("start nasłuchu", min_gap_s=30)
        every = self.deps.settings.backup_interval_min * 60
        if every > 0:
            self._backup_task = asyncio.create_task(self._backup_loop(every))
        return f"Nasłuch uruchomiony: {self.deps.settings.radio_url}"

    async def _run(self, graph: Any) -> None:
        try:
            await graph.ainvoke({})
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
            log(f"[radio] błąd grafu: {self.error}")
        finally:
            close = getattr(self.deps.source, "close", None)
            if close:
                await close()

    async def stop(self) -> str:
        if not self.running:
            return "Nasłuch nie działa."
        self.task.cancel()
        tasks = [self.task] + ([self._backup_task] if self._backup_task else [])
        if self._backup_task:
            self._backup_task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        self._backup_task = None
        return "Nasłuch zatrzymany."

    def status(self, store: Store) -> str:
        c = store.counts()
        state = (
            "działa"
            if self.running
            else ("zakończony błędem" if self.error else "zatrzymany")
        )
        lines = [f"Nasłuch: {state}"]
        if self.deps:
            lines.append(f"Źródło: {self.deps.settings.radio_url}")
        if self.started and self.running:
            lines.append(f"Działa od {int((time.time() - self.started) // 60)} min")
        if self.error:
            lines.append(f"Ostatni błąd: {self.error}")
        if self.last_backup:
            lines.append(f"Ostatnia kopia: {self.last_backup}")
        lines.append(
            f"W bazie: {c['segments']} segmentów, {c['digests']} podsumowań, {c['notes']} notatek"
        )
        last = store.recent_digests(1)
        if last:
            lines.append(f"Ostatnie podsumowanie: {last[0]['summary']}")
        return "\n".join(lines)


class RadioAcpAgent(Agent):
    def __init__(
        self,
        settings: Settings,
        store: Store,
        listener: Listener,
        chat_factory: Callable[[], Awaitable[Any]],
        procedures: ProcedureStore | None = None,
    ):
        self.settings, self.store, self.listener = settings, store, listener
        self._procedures_store = procedures
        self._chat_factory = chat_factory
        self._chat: Any = None
        self._sessions: dict[str, list] = {}
        self._tasks: dict[str, asyncio.Task | None] = {}
        self._dashboard_process: Any = None
        self._dashboard_url: str = ""
        self._conn: Any = None
        self._last_sid: str | None = None  # sesja, do której kierujemy prośby o zgodę
        listener.approver = self._request_approval

    def on_connect(self, conn: Any) -> None:
        self._conn = conn

    # --- protokół -----------------------------------------------------------------------
    async def initialize(
        self,
        protocol_version: int,
        client_capabilities=None,
        client_info=None,
        **kwargs,
    ):
        return InitializeResponse(
            protocol_version=min(protocol_version, 1),
            agent_capabilities=AgentCapabilities(),
            agent_info=Implementation(
                name="radio-agent", title="Radio Agent", version=VERSION
            ),
        )

    async def new_session(
        self, cwd: str, additional_directories=None, mcp_servers=None, **kwargs
    ):
        sid = uuid.uuid4().hex
        self._last_sid = sid
        self._sessions[sid] = []
        await self._conn.session_update(
            sid,
            AvailableCommandsUpdate(
                available_commands=[
                    AvailableCommand(name=k, description=v) for k, v in COMMANDS.items()
                ]
            ),
        )
        return NewSessionResponse(session_id=sid)

    async def cancel(self, session_id: str, **kwargs) -> None:
        task = self._tasks.get(session_id)
        if task:
            task.cancel()

    async def prompt(self, prompt: list, session_id: str, **kwargs) -> PromptResponse:
        text = "\n".join(
            b.text for b in prompt if getattr(b, "type", None) == "text"
        ).strip()
        self._tasks[session_id] = asyncio.current_task()
        self._last_sid = session_id
        try:
            if text.startswith("/"):
                answer = await self._command(text)
                if not text.startswith(
                    "/audyt"
                ):  # sam odczyt audytu nie zaśmieca dziennika
                    await self._audit(
                        "acp.command", text, answer.splitlines()[0] if answer else ""
                    )
                await self._say(session_id, answer)
            elif text:
                await self._chat_turn(session_id, text)
        except asyncio.CancelledError:
            return PromptResponse(stop_reason="cancelled")
        except Exception as e:  # noqa: BLE001
            log(f"[acp] błąd tury: {type(e).__name__}: {e}")
            await self._say(
                session_id,
                f"Błąd: {type(e).__name__}: {e}\nKomendy /raport, /status i /offline działają bez modelu.",
            )
        finally:
            self._tasks[session_id] = None
        return PromptResponse(stop_reason="end_turn")

    # --- komendy ------------------------------------------------------------------------
    async def _audit(
        self, node: str, inp: str, decision: str = "", params: dict | None = None
    ) -> None:
        """Wpis do Czarnej Skrzynki; awaria audytu nie przerywa pracy operatora."""
        try:
            await asyncio.to_thread(
                self.store.add_audit,
                node,
                inp,
                os.environ.get("MODEL", ""),
                params,
                decision,
                0,
            )
        except Exception as e:  # noqa: BLE001
            log(f"[audit] pominięto wpis ({node}): {e}")

    async def _request_approval(self, title: str, detail: str) -> str:
        """Prośba o zgodę operatora (ACP session/request_permission). Zwraca approved|rejected|timeout|cancelled|no_operator.

        Wywoływana z zadania w tle grafu, więc nigdy nie wstrzymuje nasłuchu. Błędy propagują się do grafu,
        który zapisuje status "error" w rekordzie i w audycie.
        """
        sid = self._last_sid
        if not sid or self._conn is None:
            return "no_operator"
        from acp.schema import PermissionOption, ToolCallUpdate

        options = [
            PermissionOption(option_id="approve", name="Zatwierdź", kind="allow_once"),
            PermissionOption(option_id="reject", name="Odrzuć", kind="reject_once"),
        ]
        call = ToolCallUpdate(
            tool_call_id=f"approval-{uuid.uuid4().hex[:8]}",
            title=title,
            kind="other",
            status="pending",
            content=[ContentToolCallContent(content=TextContentBlock(text=detail))],
            raw_input={"detail": detail},
        )
        try:
            resp = await asyncio.wait_for(
                self._conn.request_permission(
                    options=options, session_id=sid, tool_call=call
                ),
                timeout=self.settings.approval_timeout_s,
            )
        except TimeoutError:
            return "timeout"
        option_id = getattr(getattr(resp, "outcome", None), "option_id", None)
        return {"approve": "approved", "reject": "rejected"}.get(option_id, "cancelled")

    async def _say(self, sid: str, text: str) -> None:
        await self._conn.session_update(
            sid, AgentMessageChunk(content=TextContentBlock(text=text))
        )

    async def _command(self, text: str) -> str:
        cmd, _, arg = text[1:].partition(" ")
        arg = arg.strip()
        if cmd == "start":
            return await self.listener.start(arg or None)
        if cmd == "stop":
            return await self.listener.stop()
        if cmd == "status":
            return await asyncio.to_thread(self.listener.status, self.store)
        if cmd == "raport":
            try:
                hours = float(arg) if arg else 24.0
            except ValueError:
                return "Użycie: /raport [liczba godzin]"
            events = await asyncio.to_thread(self.store.recent_events, hours, 1)
            notes = format_notes(
                await asyncio.to_thread(self.store.recent_notes, hours, 1), hours
            )
            return format_events(events, hours) + "\n\n" + notes if events else notes
        if cmd == "zdarzenia":
            try:
                parts = arg.split()
                hours = float(parts[0]) if parts else 24.0
                min_urgency = int(parts[1]) if len(parts) > 1 else 1
            except ValueError:
                return "Użycie: /zdarzenia [liczba godzin] [minimalna pilność 1-5]"
            return format_events(
                await asyncio.to_thread(self.store.recent_events, hours, min_urgency),
                hours,
            )
        if cmd == "audyt":
            try:
                n = int(arg) if arg else 15
            except ValueError:
                return "Użycie: /audyt [liczba wpisów]"
            ok, total, bad = await asyncio.to_thread(self.store.verify_audit)
            return format_audit(
                await asyncio.to_thread(self.store.recent_audit, n), ok, total, bad
            )
        if cmd == "backup":
            return await self._backup_now()
        if cmd == "dashboard":
            return await asyncio.to_thread(self._dashboard_command, arg)
        if cmd == "procedura":
            return await self._procedura(arg)
        if cmd == "offline":
            return offline_report(self.settings)
        return HELP

    async def _backup_now(self) -> str:
        """/backup: ręczna kopia (działa też bez uruchomionego nasłuchu)."""
        s = self.settings
        try:
            info = await asyncio.to_thread(
                make_backup,
                s.db_path,
                s.backup_dir,
                s.backup_keep,
                Path(s.backup_extra_dir) if s.backup_extra_dir else None,
            )
        except Exception as e:  # noqa: BLE001
            await self._audit("backup", "ręcznie", f"BŁĄD: {e}")
            return f"Kopia nie powiodła się: {type(e).__name__}: {e}"
        c = info["counts"]
        head = (
            "Kopia zapasowa OK" if info["ok"] else "UWAGA: kopia niezgodna ze źródłem"
        )
        lines = [
            f"{head}: {info['path']}",
            f"integrity_check: {info['integrity']} · segmenty {c['segments']}, notatki {c['notes']}, zdarzenia {c['events']}, audyt {c['audit']} · usunięto starych: {info['removed']}",
        ]
        if info.get("extra"):
            lines.append(f"Drugi katalog: {info['extra']}")
        if info.get("extra_error"):
            lines.append(f"Drugi katalog NIEDOSTĘPNY: {info['extra_error']}")
        await self._audit("backup", "ręcznie", lines[0])
        return "\n".join(lines)

    def _dashboard_command(self, arg: str) -> str:
        """/dashboard: uruchamia read-only dashboard w osobnym procesie."""
        s = self.settings
        host, port = s.dashboard_host, s.dashboard_port
        url = f"http://127.0.0.1:{port}/"

        if arg.lower() in {"stop", "zatrzymaj"}:
            if self._dashboard_process and self._dashboard_process.poll() is None:
                self._dashboard_process.terminate()
                self._dashboard_process.wait(timeout=3)
            self._dashboard_process = None
            self._dashboard_url = ""
            return "Dashboard zatrzymany."

        def reachable() -> bool:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    return True
            except OSError:
                return False

        if (
            self._dashboard_process is not None
            and self._dashboard_process.poll() is not None
        ):
            self._dashboard_process = None
            self._dashboard_url = ""
        if reachable():
            self._dashboard_url = url
            return f"Dashboard działa: {url}"

        cmd = [
            sys.executable,
            "-m",
            "radio_agent.dashboard",
            "--db",
            str(s.db_path),
            "--host",
            host,
            "--port",
            str(port),
            "--refresh",
            str(s.dashboard_refresh_s),
        ]
        try:
            self._dashboard_process = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            for _ in range(30):
                if reachable():
                    self._dashboard_url = url
                    return f"Dashboard uruchomiony: {url}"
                time.sleep(0.1)
            if self._dashboard_process.poll() is None:
                self._dashboard_process.terminate()
            self._dashboard_process = None
            return "Nie udało się uruchomić dashboardu."
        except Exception as exc:  # noqa: BLE001
            self._dashboard_process = None
            return f"Błąd dashboardu: {type(exc).__name__}: {exc}"

    async def _procedura(self, arg: str) -> str:
        """/procedura <numer zdarzenia | fraza>: wyszukiwanie w bazie procedur bez LLM (wynik po angielsku, z cytatem)."""
        if not arg:
            return "Użycie: /procedura <numer zdarzenia | fraza>, np. /procedura 3 albo /procedura poparzenie"
        if self._procedures_store is None:
            self._procedures_store = await asyncio.to_thread(
                ProcedureStore, self.settings.procedures_db
            )
        ps = self._procedures_store
        if await asyncio.to_thread(ps.count) == 0:
            return (
                "Baza procedur jest pusta. Wczytaj zbiór jednorazowo przy dostępie do sieci: "
                "python scripts/ingest_procedures.py --help"
            )
        ref = arg.lstrip("#")
        if ref.isdigit():
            ev = await asyncio.to_thread(self.store.get_event, int(ref))
            if not ev:
                return f"Nie ma zdarzenia #{ref}."
            query = translate_query(
                ev["description"], ev["event_type"], passthrough=False
            )
            if not query:
                return f"Dla typu „{ev['event_type']}” nie ma automatycznego zapytania; podaj frazę: /procedura <fraza>"
        else:
            query = translate_query(arg)
        results = await asyncio.to_thread(ps.search, query, 3)
        return format_procedures(results, query, await asyncio.to_thread(ps.sources))

    # --- czat z narzędziami -------------------------------------------------------------
    async def _chat_turn(self, sid: str, text: str) -> None:
        if self._chat is None:
            self._chat = await self._chat_factory()
        history = self._sessions[sid]
        history.append(("user", text))
        produced: list = []
        async for update in self._chat.astream(
            {"messages": history}, stream_mode="updates"
        ):
            for payload in update.values():
                for m in (payload or {}).get("messages", []):
                    produced.append(m)
                    await self._emit_message(sid, m)
        history.extend(produced)

    async def _emit_message(self, sid: str, m: Any) -> None:
        mtype = getattr(m, "type", "")
        if mtype == "ai":
            for tc in getattr(m, "tool_calls", None) or []:
                args = ", ".join(
                    f"{k}={v!r}" for k, v in (tc.get("args") or {}).items()
                )
                await self._audit(
                    "chat.tool",
                    f"{tc['name']}({args})",
                    "wywołanie narzędzia",
                    tc.get("args"),
                )
                await self._conn.session_update(
                    sid,
                    ToolCallStart(
                        tool_call_id=tc["id"],
                        title=f"{tc['name']}({args})",
                        kind="search" if tc["name"] in SEARCH_TOOLS else "read",
                        status="in_progress",
                        raw_input=tc.get("args"),
                    ),
                )
            body = _text(getattr(m, "content", "")).strip()
            if body and not getattr(m, "tool_calls", None):
                await self._say(sid, body)
        elif mtype == "tool":
            out = _text(getattr(m, "content", ""))
            shown = out if len(out) <= 1500 else out[:1500] + " …"
            await self._conn.session_update(
                sid,
                ToolCallProgress(
                    tool_call_id=m.tool_call_id,
                    status="completed",
                    content=[
                        ContentToolCallContent(content=TextContentBlock(text=shown))
                    ],
                    raw_output=out,
                ),
            )


# --- tryb diagnostyczny --------------------------------------------------------------------
class _Msg:
    def __init__(
        self, type: str, content: str = "", tool_calls=None, tool_call_id: str = ""
    ):
        self.type, self.content, self.tool_calls, self.tool_call_id = (
            type,
            content,
            tool_calls or [],
            tool_call_id,
        )


class StubChat:
    """Udaje agenta czatu (jedno wywołanie narzędzia + odpowiedź), bez modelu i sieci."""

    async def astream(self, inputs: dict, stream_mode: str = "updates"):
        yield {
            "model": {
                "messages": [
                    _Msg(
                        "ai",
                        tool_calls=[
                            {"id": "stub-1", "name": "get_notes", "args": {"hours": 24}}
                        ],
                    )
                ]
            }
        }
        yield {
            "tools": {
                "messages": [_Msg("tool", "[stub] brak danych", tool_call_id="stub-1")]
            }
        }
        yield {
            "model": {
                "messages": [
                    _Msg(
                        "ai",
                        "[stub] Połączenie ACP działa. Podłącz prawdziwy model w agents/.env.",
                    )
                ]
            }
        }


class StubListener(Listener):
    def __init__(self):
        super().__init__(lambda url: None)

    async def start(self, url: str | None = None) -> str:
        # Diagnostyka okna zgody: ta sama ścieżka co zgoda z grafu (_request_approval -> session/request_permission).
        if self.approver:
            status = await self.approver(
                "[stub] Test zgody operatora",
                "Zdarzenie testowe, pilność 5/5. Zatwierdź lub odrzuć.",
            )
            return f"[stub] nasłuch nie jest uruchamiany w trybie diagnostycznym. Wynik zgody: {status}."
        return "[stub] nasłuch nie jest uruchamiany w trybie diagnostycznym."


def build_agent(stub: bool = False) -> RadioAcpAgent:
    s = Settings.from_env()
    store = Store(s.db_path)
    if stub:

        async def chat_factory():
            return StubChat()

        return RadioAcpAgent(s, store, StubListener(), chat_factory)

    from radio_agent.agent import _production_deps as build_chat
    from radio_agent.graph import _production_deps as build_deps

    async def chat_factory():
        return await asyncio.to_thread(build_chat)

    return RadioAcpAgent(s, store, Listener(build_deps), chat_factory)


async def serve(stub: bool) -> None:
    from acp.stdio import stdio_streams

    out_stream, in_stream = await stdio_streams()
    sys.stdout = sys.stderr  # zabezpieczenie: przypadkowy print() nie zepsuje protokołu
    await run_agent(build_agent(stub), in_stream, out_stream)


def main() -> None:
    ap = argparse.ArgumentParser(description="Radio Agent — serwer ACP po stdio")
    ap.add_argument(
        "--stub", action="store_true", help="tryb diagnostyczny bez modelu i ffmpeg"
    )
    args = ap.parse_args()
    try:
        asyncio.run(serve(args.stub))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
