"""Lokalne narzędzia agenta (zwykłe funkcje Pythona, bez MCP).

    from radio_tools import get_tools
    agent = create_agent(model, tools=[*obecne, *get_tools()])
"""


def get_tools() -> list:
    """Wszystkie narzędzia jako langchain `StructuredTool` (opis = docstring, argumenty = sygnatura)."""
    from langchain_core.tools import tool

    from radio_tools import blackbox, crisis_tools, files, graph, kb_rag, procedures, radio_db

    fns = [*crisis_tools.TOOLS, *radio_db.TOOLS, *kb_rag.TOOLS, *graph.TOOLS, *blackbox.TOOLS, *files.TOOLS, *procedures.TOOLS]
    return [tool(f) for f in fns]
