"""Główny agent. `langgraph dev` serwuje zmienną `graph` (patrz langgraph.json)."""

from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

from agent_app.models import model
from agent_app.prompts import SYSTEM_PROMPT
from agent_app.subagents import build_subagents
from agent_app.tools import BASE_TOOLS

WORKSPACE = Path(__file__).resolve().parent / "workspace"


def build_agent():
    backend = FilesystemBackend(root_dir=str(WORKSPACE), virtual_mode=True)
    return create_deep_agent(
        model=model,
        tools=BASE_TOOLS,
        system_prompt=SYSTEM_PROMPT,
        subagents=build_subagents(),
        skills=["/skills"],        # workspace/skills/*/SKILL.md
        memory=["/AGENTS.md"],     # workspace/AGENTS.md ładowany do kontekstu
        backend=backend,
        name="agent-app",
    ).with_config({"recursion_limit": 50})


graph = build_agent()
