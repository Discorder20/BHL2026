"""Definicje subagentów. Subagent to dict; odziedziczone pola (np. model) można nadpisać."""

from agent_app.models import model, strong_model
from agent_app.prompts import RESEARCHER_PROMPT, REVIEWER_PROMPT
from agent_app.tools.search import internet_search, search_enabled


def build_subagents() -> list[dict]:
    subagents = [
        {
            "name": "reviewer",
            "description": "Sprawdza draft pod kątem błędów i spójności. Wyślij mu treść do przeglądu.",
            "system_prompt": REVIEWER_PROMPT,
            "model": strong_model,
        }
    ]

    # Subagent z narzędziem zewnętrznym tylko gdy skonfigurowano klucz.
    if search_enabled():
        subagents.append(
            {
                "name": "researcher",
                "description": "Bada jedno pytanie w internecie i zwraca zwięzłe podsumowanie.",
                "system_prompt": RESEARCHER_PROMPT,
                "tools": [internet_search],
                "model": model,
                # Bramka human-in-the-loop dla wrażliwego narzędzia:
                # "interrupt_on": {"internet_search": {"allowed_decisions": ["approve", "edit", "reject"]}},
            }
        )
    return subagents
