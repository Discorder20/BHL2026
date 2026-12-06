import os

os.environ.setdefault("MODEL", "google_genai:gemini-2.5-flash")
os.environ.setdefault("GOOGLE_API_KEY", "dummy")


def test_orchestrator_graph_builds(tmp_path, monkeypatch):
    monkeypatch.setenv("RADIO_DB", str(tmp_path / "radio.db"))
    from agent_orchestrator.graph import graph

    assert graph is not None
