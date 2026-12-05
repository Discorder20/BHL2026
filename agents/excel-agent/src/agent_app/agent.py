"""Główny agent. LangGraph tworzy go przez asynchroniczną fabrykę."""

from pathlib import Path

from deepagents import create_deep_agent
from deepagents.backends import FilesystemBackend
from langchain_mcp_adapters.client import MultiServerMCPClient

from agent_app.prompts import SYSTEM_PROMPT
from agent_app.subagents import build_subagents
from agent_app.tools import BASE_TOOLS
from shared_models import model

WORKSPACE = Path(__file__).resolve().parent / "workspace"
PROJECT_ROOT = Path(__file__).resolve().parents[2]
WORKBOOKS_DIR = PROJECT_ROOT / "workbooks"


def build_agent(tools=BASE_TOOLS):
    backend = FilesystemBackend(root_dir=str(WORKSPACE), virtual_mode=True)
    return create_deep_agent(
        model=model,
        tools=tools,
        system_prompt=SYSTEM_PROMPT,
        subagents=build_subagents(),
        skills=["/skills"],        # workspace/skills/*/SKILL.md
        memory=["/AGENTS.md"],     # workspace/AGENTS.md ładowany do kontekstu
        backend=backend,
        name="agent-app",
    ).with_config({"recursion_limit": 50})


async def make_graph():
    client = MultiServerMCPClient(
        {
            "excel": {
                "transport": "stdio",
                "command": "uvx",
                "args": [
                    "excel-mcp-server",
                    "stdio",
                    "--allow-dir",
                    str(WORKBOOKS_DIR),
                ],
            }
        }
    )
    mcp_tools = await client.get_tools()
    return build_agent([*BASE_TOOLS, *mcp_tools])
