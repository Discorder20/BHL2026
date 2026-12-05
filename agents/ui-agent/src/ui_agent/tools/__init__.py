from pathlib import Path

from ui_agent.store import UIStore
from ui_agent.tools.memory_tools import build_memory_tools
from ui_agent.tools.radio_data import build_radio_read_tools
from ui_agent.tools.ui_control import build_ui_control_tools


def build_all_tools(store: UIStore, workspace: Path, default_interests: str) -> list:
    return [
        *build_radio_read_tools(store, default_interests=default_interests),
        *build_ui_control_tools(store),
        *build_memory_tools(workspace),
    ]
