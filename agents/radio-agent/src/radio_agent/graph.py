"""Cały agent radiowy jako graf LangGraph (cykl):

capture → transcribe ─┬─(za wcześnie)──────────────► capture   (pętla nasłuchu)
                      └─(okno minęło / koniec)─► summarize → save_notes → save_events → approve → speak ─┬► capture
                                                                                                         └► END (koniec pliku)

Każdy węzeł dopisuje wpis do dziennika audytowego („Czarna Skrzynka”, tabela audit).
`approve` prosi operatora (ACP session/request_permission) o zgodę na pozycje krytyczne, ale w tle:
pętla nasłuchu nigdy nie czeka na człowieka, a dane są zapisane zanim padnie decyzja.
"""

import asyncio
import json
import operator
import re
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from radio_agent.config import Settings
from radio_agent.events import (
    Event,
    clean_segment_ids,
    locate_segments,
    verify_evidence,
)
from radio_agent.store import Store

RESET = {"_reset": True}

FRAZY_HALUCYNACJI = (
    "dziękuję za oglądanie",
    "dziekuje za oglądanie",
    "dziękuję za uwagę",
    "dziekuje za uwage",
    "do zobaczenia",
    "napisy dla niesłyszących",
    "napisy przygotował",
)


def filter_transcript_segment(text: str) -> str:
    """Usuwa typowe błędne/halucynacyjne segmenty Whispera."""
    cleaned = " ".join((text or "").split()).strip()
    if not cleaned:
        return ""

    lowered = cleaned.casefold()
    if any(fraza in lowered for fraza in FRAZY_HALUCYNACJI):
        return ""

    words = re.findall(r"\b[\w]+\b", cleaned.casefold(), flags=re.UNICODE)
    if len(words) >= 2:
        unique = set(words)
        if len(unique) == 1:
            return ""
    if len(cleaned) < 3:
        return ""
    return cleaned


def _buffer(old: list[dict], new: list[dict]) -> list[dict]:
    """Reducer bufora transkrypcji: dopisuje segmenty, a [RESET] czyści."""
    if new and new[0].get("_reset"):
        return []
    return (old or []) + new


class Note(BaseModel):
    title: str = Field(description="Krótki tytuł, max 8 słów")
    detail: str = Field(
        description="1-2 zdania z konkretami (liczby, miejsca, godziny)"
    )
    importance: int = Field(
        ge=1, le=5, description="1 = ciekawostka, 5 = pilne/kluczowe dla użytkownika"
    )
    category: str = Field(
        default="", description="np. wiadomości, pogoda, ruch, ostrzeżenie, muzyka"
    )
    segment_ids: list[int] = Field(
        default_factory=list,
        description="Numery segmentów (#id z początku linii transkrypcji), z których pochodzi notatka",
    )


class Digest(BaseModel):
    summary: str = Field(
        description="Podsumowanie okna czasowego, 2-5 zdań, po polsku, nadaje się do przeczytania na głos"
    )
    notes: list[Note] = Field(default_factory=list)
    events: list[Event] = Field(
        default_factory=list,
        description="Zdarzenia kryzysowe/alarmowe z transkrypcji (pożar, wypadek, zagrożenie...); puste, jeśli brak",
    )


class RadioState(TypedDict, total=False):
    audio: bytes | None  # ostatnia porcja audio (czyszczona po transkrypcji)
    eof: bool  # źródło się skończyło (tryb pliku)
    buffer: Annotated[list[dict], _buffer]  # transkrypcja od ostatniego podsumowania
    window_start: float  # początek bieżącego okna podsumowania
    digest: dict | None  # wynik summarize
    last_summary: str  # kontekst dla kolejnego podsumowania
    notes: Annotated[list[dict], operator.add]  # wszystkie notatki z sesji
    note_ids: list[
        int
    ]  # id notatek zapisanych w bieżącym oknie (zgodne z kolejnością digest["notes"])
    event_ids: list[int | None]  # id zdarzeń z bieżącego okna (None = błąd zapisu)
    event_new: list[
        bool
    ]  # czy zdarzenie powstało teraz (a nie jako kolejne zgłoszenie)


@dataclass
class Deps:
    settings: Settings
    store: Store
    source: Any  # .read() -> bytes | None
    transcriber: Any  # .transcribe(bytes) -> str
    analyzer: Callable[
        [str, str], Awaitable[Digest]
    ]  # (transkrypcja, poprzednie podsumowanie)
    speaker: Callable[[str], Awaitable[None]]
    model_name: str = ""  # nazwa modelu podsumowującego, trafia do dziennika audytowego
    approver: Callable[[str, str], Awaitable[str]] | None = (
        None  # (tytuł, opis) -> approved|rejected|timeout|...
    )
    ui_curator: Callable[[str], Awaitable[dict]] | None = None


def build_radio_graph(d: Deps):
    s = d.settings
    background: set[asyncio.Task] = (
        set()
    )  # zadania zgód w tle (trzymamy referencje, żeby nie zniknęły)

    async def audit(
        node: str,
        inp: str = "",
        decision: str = "",
        params: dict | None = None,
        t0: float | None = None,
    ):
        """Wpis do dziennika audytowego. Awaria audytu nigdy nie zatrzymuje pętli nasłuchu."""
        try:
            ms = int((time.time() - t0) * 1000) if t0 else 0
            await asyncio.to_thread(
                d.store.add_audit, node, inp, d.model_name, params, decision, ms
            )
        except Exception as e:  # noqa: BLE001
            print(f"[audit] pominięto wpis ({node}): {e}", file=sys.stderr)

    async def capture(state: RadioState) -> dict:
        t0 = time.time()
        chunk = await d.source.read()
        update: dict = {"audio": chunk, "eof": chunk is None}
        if not state.get("window_start"):
            update["window_start"] = time.time()
        await audit(
            "capture", s.radio_url, "koniec źródła (EOF)" if chunk is None else f"porcja audio {len(chunk)} B",
            {"chunk_seconds": s.chunk_seconds}, t0,
        )  # fmt: skip
        return update

    async def transcribe(state: RadioState) -> dict:
        t0 = time.time()
        pcm = state.get("audio")
        update: dict = {"audio": None}
        if pcm:
            decision = ""
            try:
                raw_text = await asyncio.to_thread(d.transcriber.transcribe, pcm)
                text = filter_transcript_segment(raw_text)
                if not text:
                    decision = "odrzucono (pusty lub halucynacja Whispera)"
            except Exception as e:
                print(f"[stt] pominięto segment po błędzie: {e}", file=sys.stderr)
                text, decision = "", f"błąd STT: {type(e).__name__}: {e}"
            if text:
                seg_id = await asyncio.to_thread(d.store.add_segment, text)
                update["buffer"] = [{"id": seg_id, "ts": time.time(), "text": text}]
                decision = f"zapisano segment #{seg_id}: {text}"
            await audit(
                "transcribe", f"audio {len(pcm)} B", decision,
                {"stt": s.stt_model or f"faster-whisper/{s.whisper_model}", "language": s.language}, t0,
            )  # fmt: skip
        return update

    def route_after_transcribe(
        state: RadioState,
    ) -> Literal["capture", "summarize", "__end__"]:
        has_text = bool(state.get("buffer"))
        if state.get("eof"):
            return "summarize" if has_text else END
        if has_text and time.time() - state["window_start"] >= s.summary_interval_s:
            return "summarize"
        return "capture"

    async def summarize(state: RadioState) -> dict:
        t0 = time.time()
        transcript = "\n".join(
            f"[#{seg['id']} {time.strftime('%H:%M', time.localtime(seg['ts']))}] {seg['text']}"
            if seg.get("id") is not None
            else f"[{time.strftime('%H:%M', time.localtime(seg['ts']))}] {seg['text']}"
            for seg in state["buffer"]
        )
        digest = (
            await d.analyzer(transcript, state.get("last_summary", ""))
        ).model_dump()
        # Ograniczanie halucynacji: numery segmentów spoza okna są odrzucane, a zdarzenie bez cytatu
        # pochodzącego z transkrypcji dostaje verified=False.
        valid = {seg["id"] for seg in state["buffer"] if seg.get("id") is not None}
        for n in digest["notes"]:
            n["segment_ids"] = clean_segment_ids(n.get("segment_ids", []), valid)
        for ev in digest["events"]:
            ev["verified"] = verify_evidence(ev.get("evidence", ""), transcript)
            ids = clean_segment_ids(ev.get("segment_ids", []), valid)
            ev["segment_ids"] = ids or locate_segments(
                ev.get("evidence", ""), state["buffer"]
            )
        ok = sum(e["verified"] for e in digest["events"])
        await audit(
            "summarize", transcript,
            f"podsumowanie ({len(digest['summary'])} zn.), notatek: {len(digest['notes'])}, "
            f"zdarzeń: {len(digest['events'])} (z potwierdzonym cytatem: {ok})",
            {"interests": s.interests, "interval_s": s.summary_interval_s}, t0,
        )  # fmt: skip
        return {"digest": digest}

    async def save_notes(state: RadioState) -> dict:
        t0 = time.time()
        digest = state["digest"]
        await asyncio.to_thread(d.store.add_digest, digest["summary"])
        note_ids = (
            await asyncio.to_thread(d.store.add_notes, digest["notes"])
            if digest["notes"]
            else []
        )
        await audit(
            "save_notes", digest["summary"],
            "zapisano: " + (", ".join(f"★{n['importance']} {n['title']}" for n in digest["notes"]) or "brak notatek"),
            None, t0,
        )  # fmt: skip
        return {
            "note_ids": note_ids,
            "notes": digest["notes"],
            "last_summary": digest["summary"],
            "buffer": [RESET],
            "window_start": time.time(),
        }

    async def curate_ui(state: RadioState) -> dict:
        if d.ui_curator is None:
            return {}
        t0 = time.time()
        try:
            screen = await d.ui_curator("")
            await audit(
                "curate_ui",
                state["digest"]["summary"],
                f"odświeżono ekran: {screen['headline']}",
                {
                    "mood": screen["mood"],
                    "blocks": [b["kind"] for b in screen["blocks"]],
                },
                t0,
            )
        except Exception as e:  # noqa: BLE001
            print(f"[ui-curator] pominięto aktualizację ekranu: {e}", file=sys.stderr)
            await audit(
                "curate_ui",
                state["digest"]["summary"],
                f"błąd: {type(e).__name__}: {e}",
                t0=t0,
            )
        return {}

    async def save_events(state: RadioState) -> dict:
        """Deterministyczna deduplikacja: to samo zdarzenie = jeden rekord z licznikiem zgłoszeń."""
        t0 = time.time()
        digest = state["digest"]
        results, ids, flags = [], [], []
        for ev in digest["events"]:
            try:
                eid, is_new = await asyncio.to_thread(d.store.upsert_event, ev)
                ids.append(eid)
                flags.append(is_new)
                results.append(
                    f"#{eid} {'NOWE' if is_new else 'duplikat'}: {ev['event_type']}, {ev['location'] or 'brak lokalizacji'}"
                    f", pilność {ev['urgency']}, cytat {'OK' if ev.get('verified') else 'NIEPOTWIERDZONY'}"
                )
            except Exception as e:  # noqa: BLE001
                print(f"[events] pominięto zdarzenie: {e}", file=sys.stderr)
                ids.append(None)
                flags.append(False)
                results.append(f"błąd zapisu: {type(e).__name__}: {e}")
        await audit(
            "save_events",
            json.dumps(digest["events"], ensure_ascii=False),
            "; ".join(results) or "brak zdarzeń",
            None,
            t0,
        )
        return {"event_ids": ids, "event_new": flags}

    async def run_approval(
        items: dict[str, list[int]], title: str, detail: str
    ) -> None:
        """Zadanie w tle: pyta operatora, zapisuje decyzję przy rekordach i w audycie. Dane zostają w każdym przypadku."""
        t0 = time.time()
        try:
            status = await d.approver(title, detail)
        except Exception as e:  # noqa: BLE001
            print(f"[approval] błąd: {e}", file=sys.stderr)
            status = "error"
        for table, ids in items.items():
            try:
                await asyncio.to_thread(d.store.set_approval, table, ids, status)
            except Exception as e:  # noqa: BLE001
                print(
                    f"[approval] nie zapisano decyzji ({table}): {e}", file=sys.stderr
                )
        await audit(
            "approval", detail, f"decyzja operatora: {status}",
            {"items": items, "timeout_s": s.approval_timeout_s}, t0,
        )  # fmt: skip

    async def approve(state: RadioState) -> dict:
        """Zgoda operatora na pozycje krytyczne. Start w tle, więc nasłuch nie czeka na człowieka."""
        digest = state["digest"]
        if not (d.approver and s.approval):
            return {}
        notes = [
            (nid, n)
            for nid, n in zip(state.get("note_ids", []), digest["notes"])
            if n["importance"] >= s.approval_min
        ]
        events = [
            (eid, e)
            for eid, e, new in zip(
                state.get("event_ids", []), digest["events"], state.get("event_new", [])
            )
            if eid is not None and new and e["urgency"] >= s.approval_min
        ]
        if not notes and not events:
            return {}
        items = {"notes": [i for i, _ in notes], "events": [i for i, _ in events]}
        items = {k: v for k, v in items.items() if v}
        lines = [
            f"Zdarzenie #{i} ★{e['urgency']} {e['event_type']}, {e['location'] or 'brak lokalizacji'}: {e['description']}"
            for i, e in events
        ]
        lines += [
            f"Nota #{i} ★{n['importance']} {n['title']}: {n['detail']}"
            for i, n in notes
        ]
        title = f"Radio: {len(lines)} krytycznych pozycji do zatwierdzenia"
        task = asyncio.create_task(run_approval(items, title, "\n".join(lines)))
        background.add(task)
        task.add_done_callback(background.discard)
        await audit(
            "approve", "\n".join(lines), "wysłano prośbę o zgodę (w tle)", items, None
        )
        return {}

    async def speak(state: RadioState) -> dict:
        t0 = time.time()
        digest = state["digest"]
        top = max(
            [n["importance"] for n in digest["notes"]]
            + [e["urgency"] for e in digest["events"]],
            default=0,
        )
        if not s.speak:
            decision = "pominięto: RADIO_SPEAK=false"
        elif top < s.min_importance_to_speak:
            decision = (
                f"cisza: najwyższa ważność {top} < próg {s.min_importance_to_speak}"
            )
        else:
            decision = (
                f"czytam na głos (ważność {top} ≥ próg {s.min_importance_to_speak})"
            )
            try:
                await d.speaker(f"Podsumowanie radia. {digest['summary']}")
            except Exception as e:
                print(f"[tts] pominięto: {e}", file=sys.stderr)
                decision = f"błąd TTS: {type(e).__name__}: {e}"
        await audit(
            "speak",
            digest["summary"],
            decision,
            {"min_importance": s.min_importance_to_speak},
            t0,
        )
        return {"digest": None}

    def route_after_speak(state: RadioState) -> Literal["capture", "__end__"]:
        return END if state.get("eof") else "capture"

    g = StateGraph(RadioState)
    g.add_node("capture", capture)
    g.add_node("transcribe", transcribe)
    g.add_node("summarize", summarize)
    g.add_node("save_notes", save_notes)
    g.add_node("save_events", save_events)
    g.add_node("curate_ui", curate_ui)
    g.add_node("approve", approve)
    g.add_node("speak", speak)
    g.add_edge(START, "capture")
    g.add_edge("capture", "transcribe")
    g.add_conditional_edges("transcribe", route_after_transcribe)
    g.add_edge("summarize", "save_notes")
    g.add_edge("save_notes", "save_events")
    g.add_edge("save_events", "curate_ui")
    g.add_edge("curate_ui", "approve")
    g.add_edge("approve", "speak")
    g.add_conditional_edges("speak", route_after_speak)
    # Pętla nasłuchu jest nieskończona z założenia -> wysoki limit rekurencji.
    return g.compile().with_config({"recursion_limit": 1_000_000})


ANALYZER_PROMPT = """Jesteś asystentem słuchającym radia w imieniu użytkownika.
Dostajesz fragment transkrypcji (automatyczny, bywa niedokładny) i poprzednie podsumowanie.
Zainteresowania użytkownika: {interests}.
Zadanie: napisz zwięzłe podsumowanie nowych treści i wyciągnij notatki tylko z rzeczy
istotnych dla użytkownika. Pomiń reklamy, jingle i zapowiedzi bez treści. Nie powtarzaj
informacji z poprzedniego podsumowania. Niczego nie dopowiadaj ponad transkrypcję.
Jeśli nic ważnego nie padło, zwróć krótkie podsumowanie i pustą listę notatek.

Dodatkowo wypełnij pole `events`: każde zdarzenie kryzysowe lub alarmowe (pożar, wypadek, zagrożenie,
poszkodowani, awaria, ostrzeżenie służb) jako osobny rekord: typ, lokalizacja, liczba poszkodowanych,
pilność 1-5. Pole `evidence` ma być DOSŁOWNYM krótkim cytatem z transkrypcji. Lokalizację i liczby podawaj
tylko, jeśli padły w transkrypcji (inaczej puste/null). Nie wymyślaj zdarzeń; zwykłe wiadomości
i reklamy nie są zdarzeniami. To samo zdarzenie opisane dwa razy w oknie zapisz raz.

Każda linia transkrypcji zaczyna się od numeru segmentu w formie [#id GG:MM]. W polu `segment_ids`
(w notatkach i zdarzeniach) podaj numery segmentów, z których pochodzi informacja. Nie wymyślaj numerów."""


def _production_deps(radio_url: str | None = None):
    """Buduje wszystkie zależności w osobnym wątku, bez IO w pętli zdarzeń."""
    import dataclasses
    import os

    from radio_agent.io import (
        AudioSource,
        ProxyTranscriber,
        Transcriber,
        make_speaker,
    )
    from radio_agent.offline import describe_stack

    from shared_models import get_model

    s = Settings.from_env()
    if radio_url:
        s = dataclasses.replace(s, radio_url=radio_url)
    if s.offline:
        for c in describe_stack(s):
            if not c.local:
                print(
                    f"[offline] UWAGA: {c.name} = {c.backend} wymaga sieci",
                    file=sys.stderr,
                )
    structured = get_model(
        "RADIO_SUMMARY_MODEL", fallback_env="MODEL"
    ).with_structured_output(Digest)
    if s.stt_model:
        stt = ProxyTranscriber(
            os.environ["LLM_BASE_URL"],
            os.environ["LLM_API_KEY"],
            s.stt_model,
            s.language,
        )
    else:
        stt = Transcriber(s.whisper_model, s.language)

    async def analyze(transcript: str, previous: str) -> Digest:
        return await structured.ainvoke(
            [
                ("system", ANALYZER_PROMPT.format(interests=s.interests)),
                (
                    "human",
                    f"Poprzednie podsumowanie:\n{previous or '(brak)'}\n\nNowa transkrypcja:\n{transcript}",
                ),
            ]
        )

    store = Store(s.db_path)
    ui_curator = None
    if s.ui_curator_enabled:
        from radio_agent.ui_agent import build_ui_curator

        ui_curator = build_ui_curator(store, s.interests)

    return Deps(
        settings=s,
        store=store,
        source=AudioSource(s.radio_url, s.chunk_seconds),
        transcriber=stt,
        analyzer=analyze,
        speaker=make_speaker(s),
        model_name=os.environ.get("RADIO_SUMMARY_MODEL") or os.environ.get("MODEL", ""),
        ui_curator=ui_curator,
    )


async def make_graph():
    """Asynchroniczna fabryka dla langgraph.json."""
    import asyncio

    deps = await asyncio.to_thread(_production_deps)
    return build_radio_graph(deps)
