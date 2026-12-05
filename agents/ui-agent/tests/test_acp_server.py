from deepagents_acp.server import AgentServerACP
from ui_agent.acp_server import build_agent


def test_acp_server_builds_ui_agent_with_test_database(tmp_path, monkeypatch):
    monkeypatch.setenv("RADIO_DB", str(tmp_path / "radio.db"))
    monkeypatch.setenv("MODEL", "google_genai:gemini-2.5-flash")
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy")

    assert isinstance(build_agent(), AgentServerACP)
