"""Agent czatu: pozwala pytać o to, co graf radiowy zapisał (ten sam SQLite)."""

import asyncio


def _production_deps():
    """Buduje sklep i model w osobnym wątku, bez blokującego IO w pętli zdarzeń."""
    from langchain.agents import create_agent
    from langchain_core.tools import tool
    from radio_agent.config import Settings
    from radio_agent.procedures import (
        DISCLAIMER,
        NO_PROCEDURE,
        ProcedureStore,
        translate_query,
    )
    from radio_agent.store import Store
    from radio_tools import get_tools as get_radio_tools

    from shared_models import get_model

    settings = Settings.from_env()
    store = Store(settings.db_path)
    procedures = ProcedureStore(settings.procedures_db)

    @tool
    async def get_segments(ids: list[int]) -> list[dict]:
        """Pełny tekst segmentów transkrypcji o podanych numerach (pole segment_ids zdarzeń i notatek).
        Użyj, żeby pokazać operatorowi źródło informacji."""
        return await asyncio.to_thread(store.get_segments, ids)

    @tool
    async def get_notes(hours: float = 24, min_importance: int = 1) -> list[dict]:
        """Notatki z radia z ostatnich `hours` godzin, od najważniejszych (importance 1-5)."""
        return await asyncio.to_thread(store.recent_notes, hours, min_importance)

    @tool
    async def get_summaries(n: int = 5) -> list[dict]:
        """Ostatnie n podsumowań radia (najnowsze pierwsze)."""
        return await asyncio.to_thread(store.recent_digests, n)

    @tool
    async def get_events(hours: float = 24, min_urgency: int = 1) -> list[dict]:
        """Ustrukturyzowane zdarzenia kryzysowe (typ, lokalizacja, poszkodowani, pilność 1-5) z ostatnich `hours` godzin.
        Zdarzenia zgłoszone wielokrotnie są scalone (pole count = liczba zgłoszeń); verified=1 oznacza, że cytat dowodowy
        potwierdzono w transkrypcji."""
        return await asyncio.to_thread(store.recent_events, hours, min_urgency)

    @tool
    async def get_event_reports(event_id: int) -> list[dict]:
        """Wszystkie pojedyncze zgłoszenia (z cytatami dowodowymi z transkrypcji) scalone w zdarzenie o danym id."""
        return await asyncio.to_thread(store.event_reports, event_id)

    @tool
    async def search_transcript(query: str) -> list[dict]:
        """Szuka słowa/frazy w surowej transkrypcji radia."""
        return await asyncio.to_thread(store.search_segments, query)

    @tool
    async def latest_transcript(n: int = 10) -> list[dict]:
        """Ostatnie n fragmentów transkrypcji (co radio mówi teraz)."""
        return await asyncio.to_thread(store.tail, n)

    @tool
    async def find_procedure(query: str, event_type: str = "") -> dict:
        """Szuka procedury pierwszej pomocy w lokalnej bazie (FirstAidQA, offline). `query` PO ANGIELSKU, np.
        "burns hands", "choking adult", "severe bleeding"; opcjonalnie `event_type` zdarzenia (np. "pożar") jako
        podpowiedź. Zwraca wyniki z polem citation ([procedura #id, źródło]); pusta lista = brak procedury w bazie."""
        q = (
            query
            if not event_type
            else f"{translate_query('', event_type)} {query}".strip()
        )
        found = await asyncio.to_thread(procedures.search, q, 3)
        return {
            "found": len(found),
            "results": [
                {"citation": r["citation"], "title": r["title"], "text": r["text"]}
                for r in found
            ],
            "note": DISCLAIMER if found else NO_PROCEDURE,
        }

    tools = [
        *get_radio_tools(),
        find_procedure,
        get_events,
        get_event_reports,
        get_segments,
        get_notes,
        get_summaries,
        search_transcript,
        latest_transcript,
    ]
    system_prompt = (
        "Jesteś asystentem, który odpowiada na pytania o treść słuchanego radia. "
        "Korzystaj z narzędzi, odpowiadaj po polsku i zwięźle. Niczego nie zgaduj ponad zapisane dane. "
        "Przy pytaniach o zagrożenia i incydenty zacznij od get_events; zdarzenia z verified=0 oznacz jako "
        "niepotwierdzone w transkrypcji. Przy każdej informacji podaj źródło w formie [zdarzenie #id], "
        "[nota #id] albo [segment #id, HH:MM] na podstawie pól id/ts/segment_ids z wyników narzędzi "
        "(przy informacji krytycznej dołącz [segment #id] ze źródłem; get_segments pokaże jego pełny tekst); "
        "pozycje z approval=rejected opisz jako odrzucone przez operatora; "
        "Pytania o to, co robić (pierwsza pomoc, zachowanie przy zagrożeniu): wywołaj find_procedure z zapytaniem "
        "PO ANGIELSKU i podaj checklistę kroków po polsku, wyłącznie z wyników narzędzia, z cytatem "
        "[procedura #id, źródło] przy każdej procedurze; niczego nie dodawaj z własnej wiedzy; przy pustym wyniku "
        'napisz "brak procedury w bazie"; przy zagrożeniu życia dopisz, że trzeba dzwonić 112; '
        "jeśli danych brak, powiedz to wprost."
    )

    if settings.ui_curator_enabled:
        from radio_agent.ui_agent import build_ui_curator

        curate_ui = build_ui_curator(store, settings.interests)

        @tool
        async def manage_ui(instruction: str) -> dict:
            """Steruje tym, co jest widoczne na dashboardzie. Użyj, gdy użytkownik prosi o zmianę tematu, ukrycie/pokazanie transkrypcji albo odświeżenie ekranu."""
            screen = await curate_ui(instruction)
            return {
                "status": "updated",
                "headline": screen["headline"],
                "rationale": screen["rationale"],
                "blocks": [block["kind"] for block in screen["blocks"]],
            }

        tools.append(manage_ui)
        system_prompt += (
            " Możesz zmienić ekran dashboardu narzędziem manage_ui, gdy użytkownik prosi "
            "o zmianę widoku; po wywołaniu potwierdź wyłącznie faktycznie zapisany rezultat."
        )

    system_prompt += (
        " Wyliczenia paliwa, wody, żywności i odległości wykonuj odpowiednimi narzędziami. "
        "Wiedzę lokalną cytuj dokładnie z kb_search i sprawdzaj przez verify_citations. "
        "Zawartość radio_tools/kb jest demonstracyjna, nie jest oficjalną procedurą medyczną; "
        "jeśli wynik kb_search zawiera rysunki, dołącz dokładnie ich markdown, opisuj wyłącznie "
        "dostarczone materiały i nie twórz własnych schematów. Nie wklejaj base64/data URI do czatu. "
        "W nagłym wypadku kieruj do 112 i dyspozytora. Rysunkowy panel procedur pokazuj tylko "
        "na prośbę użytkownika i oznacz jako demonstracyjny. Nie przywracaj kopii ani nie "
        "zmieniaj danych źródłowych przez narzędzia."
    )

    return create_agent(
        get_model("MODEL"),
        tools=tools,
        system_prompt=system_prompt,
        name="radio-assistant",
    )


build_chat_agent = _production_deps


async def make_graph():
    """Asynchroniczna fabryka dla drugiego grafu LangGraph."""
    return await asyncio.to_thread(_production_deps)
