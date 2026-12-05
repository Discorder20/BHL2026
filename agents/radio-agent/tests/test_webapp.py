import asyncio
from types import SimpleNamespace

from radio_agent import webapp
from starlette.testclient import TestClient


def test_radio_sources_are_limited_to_local_recordings(tmp_path, monkeypatch):
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    demo = recordings / "demo.mp3"
    demo.write_bytes(b"audio")
    (recordings / "notes.txt").write_text("not audio")
    outside = tmp_path / "outside.mp3"
    outside.write_bytes(b"outside")
    (recordings / "linked.mp3").symlink_to(outside)
    monkeypatch.setattr(webapp, "_recordings_dir", lambda: recordings)

    assert webapp._available_recordings() == [
        {"name": "demo.mp3", "label": "demo"}
    ]
    assert webapp._resolve_recording("demo.mp3") == demo
    assert webapp._resolve_recording("../outside.mp3") is None
    assert webapp._resolve_recording("linked.mp3") is None


def test_radio_listener_can_be_started_and_stopped_from_api(tmp_path, monkeypatch):
    recordings = tmp_path / "recordings"
    recordings.mkdir()
    (recordings / "demo.mp3").write_bytes(b"audio")
    monkeypatch.setattr(webapp, "_recordings_dir", lambda: recordings)

    class Source:
        closed = False

        async def close(self):
            self.closed = True

    source = Source()

    class Graph:
        async def ainvoke(self, _input):
            await asyncio.Event().wait()

    monkeypatch.setattr(
        webapp, "_production_deps", lambda _recording: SimpleNamespace(source=source)
    )
    monkeypatch.setattr(webapp, "build_radio_graph", lambda _deps: Graph())

    with TestClient(webapp.app) as client:
        started = client.post("/radio/start", json={"recording": "demo.mp3"})
        assert started.status_code == 202
        assert started.json()["listener"]["active"] is True
        assert client.post("/radio/start", json={"recording": "demo.mp3"}).status_code == 409

        stopped = client.post("/radio/stop")
        assert stopped.status_code == 200
        assert stopped.json()["listener"]["active"] is False

    assert source.closed is True
