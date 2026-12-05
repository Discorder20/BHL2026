"""ACP (stdio) entry point for the JetBrains Air UI agent."""

import asyncio
import sys

from acp import run_agent
from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from deepagents_acp.server import AgentServerACP
from langgraph.checkpoint.memory import MemorySaver

from ui_agent.agent import WORKSPACE
from ui_agent.config import Settings
from ui_agent.prompts import SYSTEM_PROMPT
from ui_agent.store import UIStore
from ui_agent.subagents import build_subagents
from ui_agent.tools import build_all_tools


def build_agent() -> AgentServerACP:
    from shared_models import get_model

    settings = Settings.from_env()
    store = UIStore(settings.db_path)
    backend = FilesystemBackend(root_dir=str(WORKSPACE), virtual_mode=True)
    agent = create_deep_agent(
        model=get_model("UI_MODEL", fallback_env="MODEL"),
        tools=build_all_tools(store, WORKSPACE, settings.interests),
        system_prompt=SYSTEM_PROMPT,
        subagents=build_subagents(store),
        skills=["/skills"],
        memory=["/AGENTS.md", "/memory/user_rules.md"],
        backend=backend,
        checkpointer=MemorySaver(),
        interrupt_on={
            "clear_user_rules": True,
            "save_ui_preset": True,
        },
        name="crisis-radio-ui-agent",
    )
    return AgentServerACP(agent)


async def serve() -> None:
    sys.stdout = sys.stderr
    await run_agent(build_agent())


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except Exception as exc:
        print(f"[acp_server] error: {exc}", file=sys.stderr)
        raise
