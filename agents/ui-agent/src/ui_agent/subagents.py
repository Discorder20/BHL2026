"""Subagenci UI Deep Agenta."""

from ui_agent.prompts import ANALYST_PROMPT
from ui_agent.store import UIStore
from ui_agent.tools.radio_data import build_radio_read_tools


def build_subagents(store: UIStore) -> list[dict]:
    from shared_models import get_model

    return [
        {
            "name": "radio-analyst",
            "description": "Przeszukuje historię transkrypcji i notatek pod konkretnym tematem.",
            "system_prompt": ANALYST_PROMPT,
            "tools": build_radio_read_tools(store),
            "model": get_model("MODEL"),
        }
    ]
