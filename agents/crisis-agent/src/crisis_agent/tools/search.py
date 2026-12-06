"""Opcjonalne wyszukiwanie Tavily; wymaga extra `search` i TAVILY_API_KEY."""

import os

from langchain_core.tools import tool


def search_enabled() -> bool:
    return bool(os.environ.get("TAVILY_API_KEY"))


@tool
def internet_search(query: str, max_results: int = 5) -> dict:
    """Wyszukuje źródła internetowe. Wyniki należy cytować i weryfikować."""
    normalized_query = query.strip()
    if not normalized_query:
        return {"status": "invalid_input", "message": "query nie może być pusty."}
    if not 1 <= max_results <= 10:
        return {
            "status": "invalid_input",
            "message": "max_results musi być w zakresie 1–10.",
        }

    from tavily import TavilyClient

    return TavilyClient(api_key=os.environ["TAVILY_API_KEY"]).search(
        normalized_query,
        max_results=max_results,
    )
