import asyncio
import os

os.environ.setdefault("MODEL", "google_genai:gemini-2.5-flash")
os.environ.setdefault("GOOGLE_API_KEY", "dummy")


def test_ui_agent_builds_with_tools_memory_and_skills(tmp_path):
    from ui_agent.agent import WORKSPACE, build_ui_agent
    from ui_agent.store import UIStore

    assert (WORKSPACE / "AGENTS.md").exists()
    assert (WORKSPACE / "memory" / "user_rules.md").exists()
    assert (WORKSPACE / "skills" / "alert-mode" / "SKILL.md").exists()

    graph = build_ui_agent(store=UIStore(tmp_path / "radio.db"))
    assert graph is not None


def test_tools_memory_presets_and_publish(tmp_path):
    from ui_agent.store import UIStore
    from ui_agent.tools import build_all_tools
    from ui_agent.tools.ui_control import UIBlock, UIItem

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store = UIStore(tmp_path / "radio.db")
    tools = {tool.name: tool for tool in build_all_tools(store, workspace, "pogoda, ruch")}

    memory_result = asyncio.run(
        tools["remember_user_rule"].ainvoke(
            {"rule": "Nie pokazuj wiadomości sportowych"}
        )
    )
    assert "Zapamiętano" in memory_result
    assert "Nie pokazuj wiadomości sportowych" in asyncio.run(
        tools["list_user_rules"].ainvoke({})
    )

    publish_result = asyncio.run(
        tools["publish_ui_screen"].ainvoke(
            {
                "headline": "Korek na S8",
                "mood": "alert",
                "rationale": "Wykryto pilne utrudnienie drogowe",
                "ui_suggestions": ["Pokaż napisy", "Przywróć pełny widok"],
                "blocks": [
                    UIBlock(
                        kind="hero_alert",
                        title="Blokada na S8",
                        body="Zablokowany pas w kierunku Marek.",
                        severity="urgent",
                    ),
                    UIBlock(
                        kind="highlight_cards",
                        title="Szczegóły",
                        items=[
                            UIItem(
                                title="Objazd",
                                detail="Kierowcy kierowani na trasę Toruńską.",
                                tag="Ruch",
                                importance=4,
                            )
                        ],
                    ),
                ],
            }
        )
    )
    assert "Opublikowano" in publish_result
    assert "Zapisano preset" in asyncio.run(
        tools["save_ui_preset"].ainvoke(
            {"name": "dojazd", "description": "Widok drogowy"}
        )
    )
    assert "Zastosowano preset" in asyncio.run(
        tools["apply_ui_preset"].ainvoke({"name": "dojazd"})
    )
