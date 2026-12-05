"""Agent czatu: pozwala pytać o to, co graf radiowy zapisał (ten sam SQLite)."""

import asyncio


def _production_deps():
    """Buduje sklep i model w osobnym wątku, bez blokującego IO w pętli zdarzeń."""
    from langchain.agents import create_agent
    from langchain_core.tools import tool
    from radio_agent.config import Settings
    from radio_agent.store import Store

    from shared_models import get_model

    store = Store(Settings.from_env().db_path)

    @tool
    async def get_notes(hours: float = 24, min_importance: int = 1) -> list[dict]:
        """Notatki z radia z ostatnich `hours` godzin, od najważniejszych (importance 1-5)."""
        return await asyncio.to_thread(store.recent_notes, hours, min_importance)

    @tool
    async def get_summaries(n: int = 5) -> list[dict]:
        """Ostatnie n podsumowań radia (najnowsze pierwsze)."""
        return await asyncio.to_thread(store.recent_digests, n)

    @tool
    async def search_transcript(query: str) -> list[dict]:
        """Szuka słowa/frazy w surowej transkrypcji radia."""
        return await asyncio.to_thread(store.search_segments, query)

    @tool
    async def latest_transcript(n: int = 10) -> list[dict]:
        """Ostatnie n fragmentów transkrypcji (co radio mówi teraz)."""
        return await asyncio.to_thread(store.tail, n)

    return create_agent(
        get_model("MODEL"),
        tools=[get_notes, get_summaries, search_transcript, latest_transcript],
        system_prompt=(
            "Jesteś asystentem, który odpowiada na pytania o treść słuchanego radia. "
            "Korzystaj z narzędzi, odpowiadaj po polsku i zwięźle. Niczego nie zgaduj ponad zapisane dane."
        ),
        name="radio-assistant",
    )


async def make_graph():
    """Asynchroniczna fabryka dla drugiego grafu LangGraph."""
    return await asyncio.to_thread(_production_deps)
