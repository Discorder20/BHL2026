"""Definicje wyspecjalizowanych subagentów."""

from crisis_agent.prompts import (
    PROCEDURE_EXPERT_PROMPT,
    RADIO_INTEL_PROMPT,
    RESEARCHER_PROMPT,
    REVIEWER_PROMPT,
)
from crisis_agent.tools import PROCEDURE_TOOLS, RADIO_TOOLS, RAG_TOOLS
from crisis_agent.tools.search import internet_search, search_enabled
from shared_models import model, strong_model


def build_subagents() -> list[dict]:
    subagents = [
        {
            "name": "procedure_rag_expert",
            "description": (
                "Wyszukuje w lokalnych dokumentach procedury kryzysowe i zwraca "
                "wyłącznie instrukcje z cytowaniem pliku oraz sekcji."
            ),
            "system_prompt": PROCEDURE_EXPERT_PROMPT,
            "tools": [*RAG_TOOLS, *PROCEDURE_TOOLS],
            "model": model,
        },
        {
            "name": "radio_intel",
            "description": (
                "Sprawdza notatki, podsumowania i transkrypcje z Radio Agent, "
                "podając czas, identyfikatory oraz poziom weryfikacji."
            ),
            "system_prompt": RADIO_INTEL_PROMPT,
            "tools": RADIO_TOOLS,
            "model": model,
        },
        {
            "name": "reviewer",
            "description": (
                "Weryfikuje źródła, rozdzielenie faktów od niepotwierdzonych "
                "doniesień oraz bezpieczeństwo raportu."
            ),
            "system_prompt": REVIEWER_PROMPT,
            "model": strong_model,
        },
    ]

    if search_enabled():
        subagents.append(
            {
                "name": "researcher",
                "description": (
                    "Wyszukuje aktualne informacje w internecie i podaje "
                    "instytucję, datę oraz dokładne adresy źródeł."
                ),
                "system_prompt": RESEARCHER_PROMPT,
                "tools": [internet_search],
                "model": model,
            }
        )
    return subagents
