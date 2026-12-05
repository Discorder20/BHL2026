import asyncio
import sqlite3
import threading

import pytest
from radio_agent.acp_server import Listener
from radio_agent.backup import make_backup
from radio_agent.config import Settings
from radio_agent.graph import Deps, Digest
from radio_agent.store import Store
from test_acp import make_agent, text_block


def filled_store(tmp_path):
    st = Store(tmp_path / "r.db")
    for i in range(5):
        st.add_segment(f"segment {i}")
    st.upsert_event(
        {"event_type": "pożar", "location": "ul. Krótka 4", "urgency": 4, "description": "Pożar.", "evidence": "pożar",
         "casualties": None, "verified": 1}
    )  # fmt: skip
    st.add_audit("test", "x", "m", None, "d", 1)
    return st


def test_backup_opens_with_same_counters(tmp_path):
    st = filled_store(tmp_path)
    info = make_backup(st.path, tmp_path / "bk")
    assert info["ok"] and info["integrity"] == "ok"
    copy = Store(info["path"])
    assert copy.counts() == st.counts() == info["counts"]
    assert copy.verify_audit()[0]  # łańcuch haszy działa też w kopii


def test_rotation_keeps_newest_and_unique_names(tmp_path):
    st = filled_store(tmp_path)
    names = [
        make_backup(st.path, tmp_path / "bk", keep=3)["path"] for _ in range(6)
    ]  # ta sama sekunda
    assert len(set(names)) == 6
    left = sorted(p.name for p in (tmp_path / "bk").glob("radio-*.db"))
    assert (
        len(left) == 3
        and left == sorted(left)
        and left == sorted(n.rsplit("/", 1)[1] for n in names)[-3:]
    )
    assert not list((tmp_path / "bk").glob("*.tmp"))


def test_extra_dir_copy_and_unavailable_extra_does_not_fail(tmp_path):
    st = filled_store(tmp_path)
    ok = make_backup(st.path, tmp_path / "bk", extra_dir=tmp_path / "usb")
    assert ok["ok"] and (tmp_path / "usb" / ok["path"].rsplit("/", 1)[1]).exists()
    blocker = tmp_path / "plik"
    blocker.write_text("x")  # "nośnik" to plik, nie katalog
    bad = make_backup(st.path, tmp_path / "bk", extra_dir=blocker / "usb")
    assert bad["ok"] and "extra_error" in bad


def test_backup_is_consistent_during_concurrent_writes(tmp_path):
    st = filled_store(tmp_path)
    stop = threading.Event()

    def writer():
        while not stop.is_set():
            st.add_segment("zapis w trakcie kopii")

    t = threading.Thread(target=writer)
    t.start()
    try:
        infos = [make_backup(st.path, tmp_path / "bk", keep=20) for _ in range(5)]
    finally:
        stop.set()
        t.join()
    assert all(i["ok"] and i["integrity"] == "ok" for i in infos)
    c = sqlite3.connect(infos[-1]["path"])
    assert c.execute("SELECT COUNT(*) FROM segments").fetchone()[0] >= 5


def test_backup_command(tmp_path):
    agent, store = make_agent(tmp_path, backup_dir=tmp_path / "bk")
    store.add_segment("a")
    agent._sessions["s1"] = []
    asyncio.run(agent.prompt([text_block("/backup")], "s1"))
    out = [
        u.content.text
        for _, u in agent._conn.updates
        if u.session_update == "agent_message_chunk"
    ][-1]
    assert "Kopia zapasowa OK" in out and "integrity_check: ok" in out
    assert len(list((tmp_path / "bk").glob("radio-*.db"))) == 1
    assert any(r["node"] == "backup" for r in store.recent_audit(10))


def _listener(tmp_path, **over):
    base = Settings.from_env()
    s = Settings(
        **{**base.__dict__, "db_path": tmp_path / "r.db", "backup_dir": tmp_path / "bk", "radio_url": "plik.mp3",
           "summary_interval_s": 0, **over}
    )  # fmt: skip

    class Src:
        async def read(self):
            await asyncio.sleep(0.01)
            return b"\x00\x00" * 10

        async def close(self):
            pass

    class STT:
        def transcribe(self, pcm):
            return "komunikat"

    async def analyzer(t, p):
        return Digest(summary="ok", notes=[])

    async def speaker(t):
        pass

    store = Store(s.db_path)
    return Listener(lambda url: Deps(s, store, Src(), STT(), analyzer, speaker)), store


def test_listener_backs_up_on_start_and_periodically_and_audits(tmp_path):
    lst, store = _listener(tmp_path, backup_interval_min=0)

    async def run():
        await lst.start("plik.mp3")
        await asyncio.sleep(0.2)
        await lst.stop()

    asyncio.run(run())
    assert len(list((tmp_path / "bk").glob("radio-*.db"))) == 1  # start
    assert "OK" in lst.last_backup
    assert any(
        r["node"] == "backup" and r["input"] == "start nasłuchu"
        for r in store.recent_audit(500, "backup")
    )

    lst2, _ = _listener(tmp_path / "x", backup_interval_min=0.001)  # ~0,06 s

    async def run2():
        await lst2.start("plik.mp3")
        await asyncio.sleep(0.5)
        await lst2.stop()
        assert lst2._backup_task is None

    asyncio.run(run2())
    assert len(list((tmp_path / "x" / "bk").glob("radio-*.db"))) >= 2


def test_backup_failure_never_raises_and_is_reported(tmp_path, monkeypatch):
    lst, store = _listener(tmp_path)
    lst.deps = lst._build(None)

    def boom(*a, **k):
        raise OSError("dysk pełny")

    monkeypatch.setattr("radio_agent.acp_server.make_backup", boom)
    msg = asyncio.run(lst.backup("test"))
    assert "BŁĄD" in msg and "dysk pełny" in msg
    assert any("dysk pełny" in r["decision"] for r in store.recent_audit(10, "backup"))


def test_backup_before_approval_is_throttled(tmp_path):
    lst, _ = _listener(tmp_path, backup_interval_min=0)
    calls = []

    async def inner(title, detail):
        calls.append(title)
        return "approved"

    lst.approver = inner

    async def run():
        await lst.start("plik.mp3")  # start robi kopię (min_gap 30 s)
        res = [await lst.deps.approver(f"t{i}", "d") for i in range(3)]
        await lst.stop()
        return res

    assert asyncio.run(run()) == ["approved"] * 3 and len(calls) == 3
    assert (
        len(list((tmp_path / "bk").glob("radio-*.db"))) == 1
    )  # kolejne w oknie 30 s pominięte


@pytest.mark.parametrize("val", ["", "usb"])
def test_settings_backup_env(monkeypatch, val):
    monkeypatch.setenv("RADIO_BACKUP_DIR", val)
    monkeypatch.setenv("RADIO_BACKUP_KEEP", "4")
    s = Settings.from_env()
    assert s.backup_extra_dir == val and s.backup_keep == 4
