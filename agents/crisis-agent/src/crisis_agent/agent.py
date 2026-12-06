"""Główny graf agenta kryzysowego."""

from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

from crisis_agent.prompts import SYSTEM_PROMPT
from crisis_agent.subagents import build_subagents
from crisis_agent.tools import BASE_TOOLS
from shared_models import model

WORKSPACE = Path(__file__).resolve().parent / "workspace"


def build_agent():
    backend = FilesystemBackend(root_dir=str(WORKSPACE), virtual_mode=True)
    return create_deep_agent(
        model=model,
        tools=BASE_TOOLS,
        system_prompt=SYSTEM_PROMPT,
        subagents=build_subagents(),
        skills=["/skills"],
        memory=["/AGENTS.md"],
        backend=backend,
        name="crisis-agent",
    ).with_config({"recursion_limit": 50})


graph = build_agent()
