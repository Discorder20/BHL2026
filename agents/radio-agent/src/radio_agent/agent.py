"""Agent czatu: pozwala pytać o to, co graf radiowy zapisał (ten sam SQLite)."""

from langchain.agents import create_agent
from langchain_core.tools import tool

from radio_agent.config import Settings
from radio_agent.store import Store

store = Store(Settings.from_env().db_path)


@tool
def get_notes(hours: float = 24, min_importance: int = 1) -> list[dict]:
    """Notatki z radia z ostatnich `hours` godzin, od najważniejszych (importance 1-5)."""
    return store.recent_notes(hours, min_importance)


@tool
def get_summaries(n: int = 5) -> list[dict]:
    """Ostatnie n podsumowań radia (najnowsze pierwsze)."""
    return store.recent_digests(n)


@tool
def search_transcript(query: str) -> list[dict]:
    """Szuka słowa/frazy w surowej transkrypcji radia."""
    return store.search_segments(query)


@tool
def latest_transcript(n: int = 10) -> list[dict]:
    """Ostatnie n fragmentów transkrypcji (co radio mówi teraz)."""
    return store.tail(n)


graph = create_agent(
    __import__("shared_models").model,
    tools=[get_notes, get_summaries, search_transcript, latest_transcript],
    system_prompt=(
        "Jesteś asystentem, który odpowiada na pytania o treść słuchanego radia. "
        "Korzystaj z narzędzi, odpowiadaj po polsku i zwięźle. Niczego nie zgaduj ponad zapisane dane."
    ),
    name="radio-assistant",
)
