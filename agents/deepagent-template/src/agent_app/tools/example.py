"""Przykładowe narzędzie. Docstring i typy argumentów są tym, co widzi model."""

from langchain_core.tools import tool


@tool
def word_count(text: str) -> int:
    """Zwraca liczbę słów w podanym tekście."""
    return len(text.split())
