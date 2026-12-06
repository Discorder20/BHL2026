"""Główny graf kierujący zapytania do wyspecjalizowanych agentów."""

from deepagents import create_deep_agent
from deepagents.middleware.subagents import CompiledSubAgent

from crisis_agent.agent import graph as crisis_agent
from shared_models import model
from ui_agent.agent import build_ui_agent

from agent_orchestrator.prompts import SYSTEM_PROMPT


def build_orchestrator():
    subagents: list[CompiledSubAgent] = [
        {
            "name": "crisis-agent",
            "description": (
                "Odpowiada na pytania o zagrożenia, procedury, alerty, dane radiowe "
                "i źródła."
            ),
            "runnable": crisis_agent,
        },
        {
            "name": "ui-agent",
            "description": (
                "Obsługuje prośby o ekran, jego zawartość, filtry, preferencje "
                "i presety."
            ),
            "runnable": build_ui_agent(),
        },
    ]
    return create_deep_agent(
        model=model,
        system_prompt=SYSTEM_PROMPT,
        subagents=subagents,
        name="agent",
    ).with_config({"recursion_limit": 60})


graph = build_orchestrator()
