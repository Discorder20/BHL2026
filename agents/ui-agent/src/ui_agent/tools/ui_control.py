"""Narzędzia publikacji ekranu, preferencji i presetów."""

import asyncio
from typing import Literal

from langchain_core.tools import tool
from pydantic import BaseModel, Field

from ui_agent.store import UIStore


class UIItem(BaseModel):
    title: str = Field(description="Krótki tytuł karty, max 8 słów")
    detail: str = Field(description="1-2 zdania konkretu")
    tag: str = Field(default="", description="Krótki tag")
    importance: int = Field(default=3, ge=1, le=5)
    ask_prompt: str = Field(default="", description="Pytanie po kliknięciu karty")


class UIBlock(BaseModel):
    kind: Literal[
        "hero_alert",
        "summary_brief",
        "highlight_cards",
        "live_transcript",
        "suggested_actions",
        "quiet_state",
    ]
    title: str = Field(default="")
    body: str = Field(default="")
    severity: Literal["info", "warning", "urgent"] = Field(default="info")
    items: list[UIItem] = Field(default_factory=list)
    prompts: list[str] = Field(default_factory=list)
    max_segments: int = Field(default=8, ge=1, le=30)


class DynamicScreen(BaseModel):
    headline: str
    mood: Literal["calm", "active", "alert"]
    rationale: str
    ui_suggestions: list[str] = Field(default_factory=list)
    blocks: list[UIBlock] = Field(default_factory=list)


def build_ui_control_tools(store: UIStore) -> list:
    @tool
    async def update_ui_preferences(
        focus: str = "", hidden_kinds: list[str] | None = None
    ) -> dict:
        """Ustawia filtry widoku. Użyj focus='reset', aby wyczyścić."""
        if focus.strip().lower() == "reset":
            return await asyncio.to_thread(store.save_ui_prefs, "", [])
        current = await asyncio.to_thread(store.get_ui_prefs)
        new_focus = focus if focus else current["focus"]
        new_hidden = hidden_kinds if hidden_kinds is not None else current["hidden_kinds"]
        return await asyncio.to_thread(store.save_ui_prefs, new_focus, new_hidden)

    @tool
    async def publish_ui_screen(
        headline: str,
        mood: Literal["calm", "active", "alert"],
        rationale: str,
        ui_suggestions: list[str],
        blocks: list[UIBlock],
    ) -> str:
        """Publikuje nowy układ ekranu i propozycje dla okna czatu."""
        screen = DynamicScreen(
            headline=headline,
            mood=mood,
            rationale=rationale,
            ui_suggestions=ui_suggestions[:4],
            blocks=blocks,
        ).model_dump()
        await asyncio.to_thread(store.save_ui_screen, screen)
        return f"Opublikowano ekran '{headline}' ({len(blocks)} bloków)."

    @tool
    async def save_ui_preset(name: str, description: str = "") -> str:
        """Zapisuje obecny ekran jako nazwany preset."""
        current = await asyncio.to_thread(store.get_ui_screen)
        if not current:
            return "Brak opublikowanego ekranu do zapisania."
        saved = await asyncio.to_thread(store.save_preset, name, description, current)
        return f"Zapisano preset '{saved['name']}'."

    @tool
    async def apply_ui_preset(name: str) -> str:
        """Przywraca nazwany preset ekranu."""
        preset = await asyncio.to_thread(store.get_preset, name)
        if not preset:
            available = await asyncio.to_thread(store.list_presets)
            names = ", ".join(item["name"] for item in available) or "brak"
            return f"Nie znaleziono presetu '{name}'. Dostępne presety: {names}."
        await asyncio.to_thread(store.save_ui_screen, preset["screen"])
        return f"Zastosowano preset '{preset['name']}'."

    return [update_ui_preferences, publish_ui_screen, save_ui_preset, apply_ui_preset]
