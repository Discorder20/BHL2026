import asyncio

import radio_agent.webapp as webapp
from starlette.testclient import TestClient


def test_radio_sources_expose_configured_stream_without_leaking_url(monkeypatch):
    monkeypatch.setenv("RADIO_URL", "https://radio.example/live?token=secret")

    response = TestClient(webapp.app).get("/radio/sources")

    assert response.status_code == 200
    assert response.json()["stream_available"] is True
    assert response.json()["stream_label"] == "Strumień · radio.example"
    assert "secret" not in response.text


def test_radio_start_uses_only_configured_stream(monkeypatch):
    stream_url = "https://radio.example/live"
    monkeypatch.setenv("RADIO_URL", stream_url)
    monkeypatch.setattr(webapp, "_listener_task", None)
    started_sources = []

    class FakeSource:
        async def close(self):
            return None

    class FakeDeps:
        source = FakeSource()

    class FakeGraph:
        async def ainvoke(self, _input):
            await asyncio.sleep(0)

    def build_deps(source):
        started_sources.append(source)
        return FakeDeps()

    monkeypatch.setattr(webapp, "_production_deps", build_deps)
    monkeypatch.setattr(webapp, "build_radio_graph", lambda _deps: FakeGraph())

    response = TestClient(webapp.app).post("/radio/start", json={"stream": True})

    assert response.status_code == 202
    assert started_sources == [stream_url]
    assert response.json()["listener"]["source"] == "Strumień · radio.example"


def test_radio_start_rejects_stream_mode_without_configured_stream(monkeypatch):
    monkeypatch.setenv("RADIO_URL", "")

    response = TestClient(webapp.app).post("/radio/start", json={"stream": True})

    assert response.status_code == 422
    assert response.json()["error"] == "Configure a valid stream URL in RADIO_URL"
