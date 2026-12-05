"""Narzędzia do odczytu wspólnych danych radia."""

import asyncio

from langchain_core.tools import tool

from ui_agent.store import UIStore


def build_radio_read_tools(store: UIStore, default_interests: str = "") -> list:
    @tool
    async def inspect_radio_data(hours: float = 6) -> dict:
        """Pobiera podsumowania, notatki, transkrypcję, preferencje i obecny ekran."""
        digests, notes, segments, prefs, current, presets = await asyncio.gather(
            asyncio.to_thread(store.recent_digests, 5),
            asyncio.to_thread(store.recent_notes, hours, 1),
            asyncio.to_thread(store.tail, 20),
            asyncio.to_thread(store.get_ui_prefs),
            asyncio.to_thread(store.get_ui_screen),
            asyncio.to_thread(store.list_presets),
        )
        return {
            "default_interests": default_interests,
            "user_ui_preferences": prefs,
            "saved_presets": presets,
            "current_screen": current,
            "recent_digests": digests,
            "recent_notes": notes[:20],
            "latest_transcript": segments,
        }

    @tool
    async def search_radio_transcript(query: str, limit: int = 20) -> list[dict]:
        """Szuka konkretnego słowa lub frazy w transkrypcji radia."""
        return await asyncio.to_thread(store.search_segments, query, limit)

    @tool
    async def get_notes_by_topic(
        topic: str = "", min_importance: int = 1, hours: float = 24
    ) -> list[dict]:
        """Pobiera notatki filtrowane po temacie i minimalnej wadze 1-5."""
        return await asyncio.to_thread(store.search_notes, topic, min_importance, hours)

    @tool
    async def get_radio_pipeline_events(limit: int = 15) -> list[dict]:
        """Sprawdza ostatnie zdarzenia pracy radia, błędy i ciszę."""
        return await asyncio.to_thread(store.recent_events, limit)

    return [
        inspect_radio_data,
        search_radio_transcript,
        get_notes_by_topic,
        get_radio_pipeline_events,
    ]
