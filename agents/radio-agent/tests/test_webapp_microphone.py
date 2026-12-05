import asyncio
from types import SimpleNamespace

from radio_agent import webapp
from radio_agent.config import Settings
from starlette.testclient import TestClient


def test_microphone_audio_is_forwarded_and_stop_flushes_the_graph(monkeypatch):
    settings = Settings.from_env()
    monkeypatch.setattr(webapp, "_listener_task", None)
    monkeypatch.setattr(webapp, "_microphone_source", None)
    monkeypatch.setattr(
        webapp,
        "_production_deps",
        lambda _source: SimpleNamespace(settings=settings, source=object()),
    )

    class FakeMicrophoneSource:
        def __init__(self, _chunk_seconds):
            self.finished = asyncio.Event()
            self.chunks = []
            self.closed = False

        async def start(self):
            return None

        async def feed(self, chunk):
            self.chunks.append(chunk)

        async def finish(self):
            self.finished.set()

        async def close(self):
            self.closed = True

    microphone = FakeMicrophoneSource(30)
    monkeypatch.setattr(
        webapp,
        "MicrophoneAudioSource",
        lambda _chunk_seconds: microphone,
    )

    class FakeGraph:
        async def ainvoke(self, _input):
            await microphone.finished.wait()

    monkeypatch.setattr(webapp, "build_radio_graph", lambda _deps: FakeGraph())

    with TestClient(webapp.app) as client:
        invalid_audio = client.post(
            "/radio/audio",
            content=b"not webm",
            headers={"content-type": "audio/mp4"},
        )
        assert invalid_audio.status_code == 415

        rejected = client.post(
            "/radio/start",
            json={"microphone": True, "mime_type": "audio/mp4"},
        )
        assert rejected.status_code == 415

        started = client.post(
            "/radio/start",
            json={"microphone": True, "mime_type": "audio/webm;codecs=opus"},
        )
        assert started.status_code == 202
        assert started.json()["listener"]["source"] == "Mikrofon"
        assert started.json()["listener"]["microphone"] is True

        audio = client.post(
            "/radio/audio",
            content=b"webm chunk",
            headers={"content-type": "audio/webm;codecs=opus"},
        )
        assert audio.status_code == 204
        assert microphone.chunks == [b"webm chunk"]

        stopped = client.post("/radio/stop")
        assert stopped.status_code == 200
        assert stopped.json()["listener"]["active"] is False

    assert microphone.finished.is_set()
    assert microphone.closed is True
