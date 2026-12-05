import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from radio_agent.acp_server import (
    Listener,
    RadioAcpAgent,
    StubChat,
    StubListener,
    format_events,
    format_notes,
)
from radio_agent.config import Settings
from radio_agent.store import Store

AGENT_DIR = Path(__file__).resolve().parents[1]


class FakeConn:
    def __init__(self):
        self.updates = []
        self.permission_answer = "approve"  # option_id, "hang" albo "error"
        self.permission_calls = []

    async def request_permission(self, options, session_id, tool_call, **kw):
        from types import SimpleNamespace

        self.permission_calls.append((options, session_id, tool_call))
        if self.permission_answer == "hang":
            await asyncio.sleep(30)
        if self.permission_answer == "error":
            raise RuntimeError("klient nie wspiera zgód")
        return SimpleNamespace(
            outcome=SimpleNamespace(
                outcome="selected", option_id=self.permission_answer
            )
        )

    async def session_update(self, session_id, update, **kw):
        self.updates.append((session_id, update))

    def kinds(self):
        return [u.session_update for _, u in self.updates]


def make_agent(tmp_path, **overrides):
    base = Settings.from_env()
    s = Settings(**{**base.__dict__, "db_path": tmp_path / "r.db", **overrides})
    store = Store(s.db_path)

    async def chat():
        return StubChat()

    agent = RadioAcpAgent(s, store, StubListener(), chat)
    agent.on_connect(FakeConn())
    return agent, store


def text_block(t):
    from acp.schema import TextContentBlock

    return TextContentBlock(text=t)


def test_initialize_and_new_session_advertise_commands(tmp_path):
    agent, _ = make_agent(tmp_path)

    async def run():
        init = await agent.initialize(protocol_version=1)
        sess = await agent.new_session(cwd=str(tmp_path))
        return init, sess

    init, sess = asyncio.run(run())
    assert init.agent_info.name == "radio-agent" and init.protocol_version == 1
    assert sess.session_id
    cmds = agent._conn.updates[0][1].available_commands
    assert {"start", "stop", "status", "raport", "offline"} <= {c.name for c in cmds}


def test_raport_command_uses_db_without_llm(tmp_path):
    agent, store = make_agent(tmp_path)
    store.add_notes(
        [
            {
                "title": "Burza",
                "detail": "Ostrzeżenie IMGW",
                "importance": 5,
                "category": "pogoda",
            }
        ]
    )

    async def run():
        sid = await agent.new_session(cwd=".")
        resp = await agent.prompt([text_block("/raport 2")], sid.session_id)
        return resp

    resp = asyncio.run(run())
    assert resp.stop_reason == "end_turn"
    body = agent._conn.updates[-1][1].content.text
    assert "★5" in body and "[nota #1" in body and "Burza" in body


def test_dashboard_command_is_available_in_acp(tmp_path):
    agent, _ = make_agent(tmp_path)
    agent._dashboard_command = lambda arg: (
        "Dashboard uruchomiony: http://127.0.0.1:8765/"
    )

    async def run():
        sid = await agent.new_session(cwd=".")
        return await agent.prompt([text_block("/dashboard")], sid.session_id)

    resp = asyncio.run(run())
    assert resp.stop_reason == "end_turn"
    body = agent._conn.updates[-1][1].content.text
    assert "127.0.0.1:8765" in body


def test_chat_turn_streams_tool_call_then_answer(tmp_path):
    agent, _ = make_agent(tmp_path)

    async def run():
        sid = (await agent.new_session(cwd=".")).session_id
        await agent.prompt([text_block("co ważnego?")], sid)
        return sid

    sid = asyncio.run(run())
    kinds = agent._conn.kinds()
    assert kinds[1:] == ["tool_call", "tool_call_update", "agent_message_chunk"]
    assert len(agent._sessions[sid]) == 4  # user + 3 wiadomości z tury


def test_cancel_returns_cancelled(tmp_path):
    agent, _ = make_agent(tmp_path)

    class SlowChat:
        async def astream(self, *a, **k):
            await asyncio.sleep(30)
            yield {}

    async def slow_factory():
        return SlowChat()

    agent._chat_factory = slow_factory

    async def run():
        sid = (await agent.new_session(cwd=".")).session_id
        t = asyncio.create_task(agent.prompt([text_block("długie")], sid))
        await asyncio.sleep(0.1)
        await agent.cancel(sid)
        return await t

    assert asyncio.run(run()).stop_reason == "cancelled"


def test_model_failure_does_not_break_session(tmp_path):
    agent, _ = make_agent(tmp_path)

    async def broken():
        raise RuntimeError("brak klucza API")

    agent._chat_factory = broken

    async def run():
        sid = (await agent.new_session(cwd=".")).session_id
        return await agent.prompt([text_block("pytanie")], sid)

    assert asyncio.run(run()).stop_reason == "end_turn"
    assert "brak klucza API" in agent._conn.updates[-1][1].content.text


def test_listener_start_stop_lifecycle(tmp_path):
    """Listener uruchamia graf w tle i da się zatrzymać (bez ffmpeg, na fałszywych zależnościach)."""
    from radio_agent.graph import Deps, Digest

    base = Settings.from_env()
    s = Settings(
        **{
            **base.__dict__,
            "db_path": tmp_path / "r.db",
            "radio_url": "plik.mp3",
            "summary_interval_s": 0,
        }
    )
    closed = []

    class Src:
        async def read(self):
            await asyncio.sleep(0.01)
            return b"\x00\x00" * 10

        async def close(self):
            closed.append(1)

    class STT:
        def transcribe(self, pcm):
            return "komunikat testowy"

    async def analyzer(t, p):
        return Digest(summary="ok", notes=[])

    async def speaker(t):
        pass

    def build(url):
        return Deps(s, Store(s.db_path), Src(), STT(), analyzer, speaker)

    async def run():
        lst = Listener(build)
        msg = await lst.start("plik.mp3")
        await asyncio.sleep(0.3)
        running = lst.running
        status = lst.status(Store(s.db_path))
        stopped = await lst.stop()
        return msg, running, status, stopped, lst.running

    msg, running, status, stopped, after = asyncio.run(run())
    assert "uruchomiony" in msg and running and not after and closed == [1]
    assert "segmentów" in status and "zatrzymany" in stopped.lower()


def test_zdarzenia_and_raport_show_events(tmp_path):
    agent, store = make_agent(tmp_path)
    store.upsert_event(
        {
            "event_type": "pożar",
            "location": "Marszałkowska 10",
            "casualties": 2,
            "urgency": 5,
            "description": "Pożar w budynku",
            "evidence": "pożar",
            "verified": True,
        }
    )
    store.upsert_event(
        {
            "event_type": "pożar",
            "location": "Marszałkowskiej 10",
            "urgency": 4,
            "description": "Pożar",
            "evidence": "x",
            "verified": False,
        }
    )

    async def run(cmd):
        sid = (await agent.new_session(cwd=".")).session_id
        await agent.prompt([text_block(cmd)], sid)
        return agent._conn.updates[-1][1].content.text

    z = asyncio.run(run("/zdarzenia 2 4"))
    assert (
        "[zdarzenie #1" in z
        and "pożar" in z
        and "poszkodowani: 2" in z
        and "zgłoszeń: 2" in z
    )
    assert "⚠" not in z  # raz potwierdzone = potwierdzone
    assert "[zdarzenie #1" in asyncio.run(run("/raport"))
    assert "Użycie" in asyncio.run(run("/zdarzenia abc"))


def test_audyt_command_shows_chain_status_and_logs_commands(tmp_path):
    agent, store = make_agent(tmp_path)

    async def run(cmd):
        sid = (await agent.new_session(cwd=".")).session_id
        await agent.prompt([text_block(cmd)], sid)
        return agent._conn.updates[-1][1].content.text

    asyncio.run(run("/status"))
    asyncio.run(run("co ważnego?"))  # stub wywołuje get_notes -> wpis chat.tool
    out = asyncio.run(run("/audyt 10"))
    assert "Integralność dziennika: OK" in out
    assert (
        "`acp.command`" in out and "`chat.tool`" in out and "get_notes(hours=24)" in out
    )


def test_format_events_marks_unverified_and_empty():
    assert "Brak zdarzeń" in format_events([], 24)
    e = {
        "id": 4,
        "last_ts": time.time(),
        "location": "",
        "casualties": None,
        "count": 1,
        "urgency": 3,
        "event_type": "wypadek",
        "description": "Zderzenie",
        "verified": 0,
    }
    out = format_events([e], 24)
    assert "lokalizacja nieznana" in out and "niepotwierdzony" in out


def test_request_approval_maps_operator_choice(tmp_path):
    agent, _ = make_agent(tmp_path)

    async def run(answer):
        agent._conn.permission_answer = answer
        return await agent._request_approval(
            "Radio: 1 krytyczna pozycja", "Zdarzenie #1 pożar"
        )

    async def scenario():
        assert await agent._request_approval("t", "d") == "no_operator"  # brak sesji
        await agent.new_session(cwd=".")
        assert await run("approve") == "approved"
        assert await run("reject") == "rejected"
        assert await run("???") == "cancelled"

    asyncio.run(scenario())
    options, sid, call = agent._conn.permission_calls[-1]
    assert sid == agent._last_sid and {o.option_id for o in options} == {
        "approve",
        "reject",
    }
    assert call.title == "Radio: 1 krytyczna pozycja"


def test_request_approval_timeout_and_listener_wiring(tmp_path):
    agent, _ = make_agent(tmp_path, approval_timeout_s=0)

    async def scenario():
        await agent.new_session(cwd=".")
        agent._conn.permission_answer = "hang"
        return await agent._request_approval("t", "d")

    assert asyncio.run(scenario()) == "timeout"
    assert (
        agent.listener.approver == agent._request_approval
    )  # Listener dostaje approver od agenta ACP


def test_format_shows_segments_and_approval_status():
    note = {
        "id": 3,
        "ts": time.time(),
        "importance": 5,
        "title": "Ewakuacja",
        "detail": "Szkoła",
        "category": "",
        "segment_ids": [11, 12],
        "approval": "rejected",
    }
    out = format_notes([note], 24)
    assert (
        "[segment #11]" in out
        and "[segment #12]" in out
        and "odrzucone przez operatora" in out
    )
    e = {
        "id": 4,
        "last_ts": time.time(),
        "location": "Rynek",
        "casualties": None,
        "count": 1,
        "urgency": 5,
        "event_type": "pożar",
        "description": "Pożar",
        "verified": 1,
        "segment_ids": [5],
        "approval": "timeout",
    }
    out = format_events([e], 24)
    assert "[segment #5]" in out and "brak decyzji operatora" in out


def test_format_notes_empty():
    assert "Brak notatek" in format_notes([], 24)


def test_stdio_protocol_end_to_end_stub():
    """Prawdziwy proces po stdio, surowy JSON-RPC jak z Air. Stdout = wyłącznie ramki protokołu."""
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(AGENT_DIR / "src"), str(AGENT_DIR.parent)]),
        "MODEL": "x",
    }
    p = subprocess.Popen(
        [sys.executable, "-m", "radio_agent.acp_server", "--stub"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
        cwd=str(AGENT_DIR),
    )

    def send(obj):
        p.stdin.write(json.dumps(obj) + "\n")
        p.stdin.flush()

    def read_until_id(rid, collected, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            line = p.stdout.readline()
            assert line, "serwer zamknął stdout: " + p.stderr.read()
            msg = json.loads(line)  # każda linia stdout musi być JSON-em
            collected.append(msg)
            if msg.get("id") == rid:
                return msg
        raise AssertionError("timeout")

    try:
        got = []
        send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": 1},
            }
        )
        init = read_until_id(1, got)
        assert init["result"]["agentInfo"]["name"] == "radio-agent"

        send(
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": "session/new",
                "params": {"cwd": str(AGENT_DIR), "mcpServers": []},
            }
        )
        new = read_until_id(2, got)
        sid = new["result"]["sessionId"]

        send(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "session/prompt",
                "params": {
                    "sessionId": sid,
                    "prompt": [{"type": "text", "text": "co ważnego?"}],
                },
            }
        )
        got3 = []
        done = read_until_id(3, got3)
        assert done["result"]["stopReason"] == "end_turn"
        kinds = [
            m["params"]["update"]["sessionUpdate"]
            for m in got3
            if m.get("method") == "session/update"
        ]
        assert kinds == ["tool_call", "tool_call_update", "agent_message_chunk"]

        send(
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "session/prompt",
                "params": {
                    "sessionId": sid,
                    "prompt": [{"type": "text", "text": "/offline"}],
                },
            }
        )
        got4 = []
        read_until_id(4, got4)
        text = [
            m["params"]["update"]["content"]["text"]
            for m in got4
            if m.get("method") == "session/update"
        ][0]
        assert "STT" in text and "TTS" in text
    finally:
        p.stdin.close()
        p.terminate()
        p.wait(timeout=10)


def test_real_create_agent_updates_render_as_tool_calls(tmp_path):
    """Produkcyjny create_agent (langchain) -> te same aktualizacje ACP co w StubChat."""
    from langchain.agents import create_agent
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import AIMessage
    from langchain_core.outputs import ChatGeneration, ChatResult
    from langchain_core.tools import tool

    class Scripted(BaseChatModel):
        script: list
        i: int = 0

        @property
        def _llm_type(self):
            return "scripted"

        def bind_tools(self, *a, **k):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kw):
            msg = self.script[self.i]
            self.i += 1
            return ChatResult(generations=[ChatGeneration(message=msg)])

    @tool
    def get_notes(hours: float = 24) -> list[dict]:
        """Notatki z radia."""
        return [{"id": 7, "title": "Burza", "importance": 5}]

    model = Scripted(
        script=[
            AIMessage(
                content="",
                tool_calls=[{"id": "c1", "name": "get_notes", "args": {"hours": 6}}],
            ),
            AIMessage(content="Burza o 19:42 [nota #7]."),
        ]
    )
    chat = create_agent(model, tools=[get_notes], system_prompt="test")
    agent, _ = make_agent(tmp_path)

    async def factory():
        return chat

    agent._chat_factory = factory

    async def run():
        sid = (await agent.new_session(cwd=".")).session_id
        await agent.prompt([text_block("co z pogodą?")], sid)

    asyncio.run(run())
    ups = [u for _, u in agent._conn.updates[1:]]
    assert [u.session_update for u in ups] == [
        "tool_call",
        "tool_call_update",
        "agent_message_chunk",
    ]
    assert ups[0].title == "get_notes(hours=6)" and ups[0].kind == "read"
    assert "Burza" in ups[1].raw_output and "[nota #7]" in ups[2].content.text


def test_stdio_request_permission_wire_format_stub():
    """Prawdziwy SDK + surowy JSON-RPC: serwer wysyła session/request_permission, klient (jak Air) odpowiada wyborem."""
    env = {
        **os.environ,
        "PYTHONPATH": os.pathsep.join([str(AGENT_DIR / "src"), str(AGENT_DIR.parent)]),
        "MODEL": "x",
    }
    p = subprocess.Popen(
        [sys.executable, "-m", "radio_agent.acp_server", "--stub"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True,
        cwd=str(AGENT_DIR),
    )

    def send(obj):
        p.stdin.write(json.dumps(obj) + "\n")
        p.stdin.flush()

    def run(rid, method, params, choice):
        send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        seen, end = [], time.time() + 20
        while time.time() < end:
            line = p.stdout.readline()
            assert line, "serwer zamknął stdout: " + p.stderr.read()
            msg = json.loads(line)
            seen.append(msg)
            if msg.get("method") == "session/request_permission":
                outcome = (
                    {"outcome": "cancelled"}
                    if choice is None
                    else {"outcome": "selected", "optionId": choice}
                )
                send(
                    {"jsonrpc": "2.0", "id": msg["id"], "result": {"outcome": outcome}}
                )
            if msg.get("id") == rid and "method" not in msg:
                return seen
        raise AssertionError("timeout")

    try:
        run(1, "initialize", {"protocolVersion": 1}, "approve")
        sid = run(
            2, "session/new", {"cwd": str(AGENT_DIR), "mcpServers": []}, "approve"
        )[-1]["result"]["sessionId"]
        for choice, expected in (
            ("approve", "approved"),
            ("reject", "rejected"),
            (None, "cancelled"),
        ):
            seen = run(
                10,
                "session/prompt",
                {"sessionId": sid, "prompt": [{"type": "text", "text": "/start"}]},
                choice,
            )
            req = [m for m in seen if m.get("method") == "session/request_permission"]
            assert len(req) == 1
            params = req[0]["params"]
            assert params["sessionId"] == sid
            assert {o["optionId"] for o in params["options"]} == {"approve", "reject"}
            assert params["toolCall"]["toolCallId"] and params["toolCall"]["title"]
            text = "".join(
                m["params"]["update"]["content"]["text"]
                for m in seen
                if m.get("method") == "session/update"
                and m["params"]["update"]["sessionUpdate"] == "agent_message_chunk"
            )
            assert f"Wynik zgody: {expected}" in text, text
    finally:
        p.stdin.close()
        p.terminate()
        p.wait(timeout=10)
