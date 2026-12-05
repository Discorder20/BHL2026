"""Główny Deep Agent dynamicznego ekranu."""

import asyncio
from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend

from ui_agent.config import Settings
from ui_agent.prompts import SYSTEM_PROMPT
from ui_agent.store import UIStore
from ui_agent.subagents import build_subagents
from ui_agent.tools import build_all_tools

WORKSPACE = Path(__file__).resolve().parent / "workspace"


def build_ui_agent(store: UIStore | None = None):
    from shared_models import get_model

    settings = Settings.from_env()
    active_store = store or UIStore(settings.db_path)
    backend = FilesystemBackend(root_dir=str(WORKSPACE), virtual_mode=True)
    model = get_model("UI_MODEL", fallback_env="MODEL")

    return create_deep_agent(
        model=model,
        tools=build_all_tools(active_store, WORKSPACE, settings.interests),
        system_prompt=SYSTEM_PROMPT,
        subagents=build_subagents(active_store),
        skills=["/skills"],
        memory=["/AGENTS.md", "/memory/user_rules.md"],
        backend=backend,
        name="ui-agent",
    ).with_config({"recursion_limit": 40})


async def make_graph():
    """Asynchroniczna fabryka grafu dla langgraph.json."""
    return await asyncio.to_thread(build_ui_agent)
