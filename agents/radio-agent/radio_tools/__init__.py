"""Lokalne narzędzia agenta (zwykłe funkcje Pythona, bez MCP)."""


def get_tools() -> list:
    """Zwraca narzędzia agenta bez operacji usuwania danych lub zapisu notatek do radia."""
    from langchain_core.tools import tool

    from radio_tools import (
        blackbox,
        crisis_tools,
        files,
        graph,
        kb_rag,
        procedures,
        radio_db,
    )

    restricted = {"add_note", "merge_entities", "restore_backup"}
    fns = [
        fn
        for module in (
            crisis_tools,
            radio_db,
            kb_rag,
            graph,
            blackbox,
            files,
            procedures,
        )
        for fn in module.TOOLS
        if fn.__name__ not in restricted
    ]
    return [tool(f) for f in fns]
