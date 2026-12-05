"""Web search (Tavily). Wymaga: uv sync --extra search oraz TAVILY_API_KEY."""

import os

from langchain_core.tools import tool


def search_enabled() -> bool:
    return bool(os.environ.get("TAVILY_API_KEY"))


@tool
def internet_search(query: str, max_results: int = 5) -> dict:
    """Przeszukuje internet i zwraca wyniki."""
    from tavily import TavilyClient

    return TavilyClient(api_key=os.environ["TAVILY_API_KEY"]).search(query, max_results=max_results)
