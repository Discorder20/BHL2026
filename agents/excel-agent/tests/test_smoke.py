import os

os.environ.setdefault("GOOGLE_API_KEY", "dummy")
os.environ.setdefault("MODEL", "google_genai:gemini-3.5-flash-lite")


def test_graph_builds():
    from agent_app.agent import build_agent

    assert build_agent() is not None


def test_graph_loads_excel_mcp_tools(monkeypatch):
    import asyncio

    from agent_app import agent

    connections = {}

    class FakeMCPClient:
        def __init__(self, configured_connections):
            connections.update(configured_connections)

        async def get_tools(self):
            return []

    monkeypatch.setattr(agent, "MultiServerMCPClient", FakeMCPClient)

    assert asyncio.run(agent.make_graph()) is not None
    assert connections["excel"]["command"] == "uvx"
    assert connections["excel"]["args"] == [
        "excel-mcp-server",
        "stdio",
        "--allow-dir",
        str(agent.WORKBOOKS_DIR),
    ]


def test_word_count():
    from agent_app.tools import word_count

    assert word_count.invoke({"text": "ala ma kota"}) == 3
