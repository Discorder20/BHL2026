"""Cały agent radiowy jako graf LangGraph (cykl):

capture → transcribe ─┬─(za wcześnie)──────────────► capture   (pętla nasłuchu)
                      └─(okno minęło / koniec)─► summarize → save_notes → speak ─┬► capture
                                                                                 └► END (koniec pliku)
"""

import operator
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field
from radio_agent.config import Settings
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


class Digest(BaseModel):
    summary: str = Field(
        description="Podsumowanie okna czasowego, 2-5 zdań, po polsku, nadaje się do przeczytania na głos"
    )
    notes: list[Note] = Field(default_factory=list)


class RadioState(TypedDict, total=False):
    audio: bytes | None  # ostatnia porcja audio (czyszczona po transkrypcji)
    eof: bool  # źródło się skończyło (tryb pliku)
    buffer: Annotated[list[dict], _buffer]  # transkrypcja od ostatniego podsumowania
    window_start: float  # początek bieżącego okna podsumowania
    digest: dict | None  # wynik summarize
    last_summary: str  # kontekst dla kolejnego podsumowania
    notes: Annotated[list[dict], operator.add]  # wszystkie notatki z sesji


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


def build_radio_graph(d: Deps):
    import asyncio

    s = d.settings

    async def capture(state: RadioState) -> dict:
        chunk = await d.source.read()
        update: dict = {"audio": chunk, "eof": chunk is None}
        if not state.get("window_start"):
            update["window_start"] = time.time()
        return update

    async def transcribe(state: RadioState) -> dict:
        pcm = state.get("audio")
        update: dict = {"audio": None}
        if pcm:
            try:
                raw_text = await asyncio.to_thread(d.transcriber.transcribe, pcm)
                text = filter_transcript_segment(raw_text)
            except Exception as e:
                print(f"[stt] pominięto segment po błędzie: {e}")
                text = ""
            if text:
                await asyncio.to_thread(d.store.add_segment, text)
                update["buffer"] = [{"ts": time.time(), "text": text}]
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
        transcript = "\n".join(
            f"[{time.strftime('%H:%M', time.localtime(seg['ts']))}] {seg['text']}"
            for seg in state["buffer"]
        )
        digest = await d.analyzer(transcript, state.get("last_summary", ""))
        return {"digest": digest.model_dump()}

    async def save_notes(state: RadioState) -> dict:
        digest = state["digest"]
        await asyncio.to_thread(d.store.add_digest, digest["summary"])
        if digest["notes"]:
            await asyncio.to_thread(d.store.add_notes, digest["notes"])
        return {
            "notes": digest["notes"],
            "last_summary": digest["summary"],
            "buffer": [RESET],
            "window_start": time.time(),
        }

    async def speak(state: RadioState) -> dict:
        digest = state["digest"]
        top = max((n["importance"] for n in digest["notes"]), default=0)
        if s.speak and top >= s.min_importance_to_speak:
            try:
                await d.speaker(f"Podsumowanie radia. {digest['summary']}")
            except Exception as e:
                print(f"[tts] pominięto: {e}")
        return {"digest": None}

    def route_after_speak(state: RadioState) -> Literal["capture", "__end__"]:
        return END if state.get("eof") else "capture"

    g = StateGraph(RadioState)
    g.add_node("capture", capture)
    g.add_node("transcribe", transcribe)
    g.add_node("summarize", summarize)
    g.add_node("save_notes", save_notes)
    g.add_node("speak", speak)
    g.add_edge(START, "capture")
    g.add_edge("capture", "transcribe")
    g.add_conditional_edges("transcribe", route_after_transcribe)
    g.add_edge("summarize", "save_notes")
    g.add_edge("save_notes", "speak")
    g.add_conditional_edges("speak", route_after_speak)
    # Pętla nasłuchu jest nieskończona z założenia -> wysoki limit rekurencji.
    return g.compile().with_config({"recursion_limit": 1_000_000})


ANALYZER_PROMPT = """Jesteś asystentem słuchającym radia w imieniu użytkownika.
Dostajesz fragment transkrypcji (automatyczny, bywa niedokładny) i poprzednie podsumowanie.
Zainteresowania użytkownika: {interests}.
Zadanie: napisz zwięzłe podsumowanie nowych treści i wyciągnij notatki tylko z rzeczy
istotnych dla użytkownika. Pomiń reklamy, jingle i zapowiedzi bez treści. Nie powtarzaj
informacji z poprzedniego podsumowania. Niczego nie dopowiadaj ponad transkrypcję.
Jeśli nic ważnego nie padło, zwróć krótkie podsumowanie i pustą listę notatek."""


def _production_deps():
    """Buduje wszystkie zależności w osobnym wątku, bez IO w pętli zdarzeń."""
    import os

    from radio_agent.io import (
        AudioSource,
        ProxyTranscriber,
        Transcriber,
        speak_edge_tts,
    )

    from shared_models import get_model

    s = Settings.from_env()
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

    return Deps(
        settings=s,
        store=Store(s.db_path),
        source=AudioSource(s.radio_url, s.chunk_seconds),
        transcriber=stt,
        analyzer=analyze,
        speaker=lambda text: speak_edge_tts(text, s.tts_voice),
    )


async def make_graph():
    """Asynchroniczna fabryka dla langgraph.json."""
    import asyncio

    deps = await asyncio.to_thread(_production_deps)
    return build_radio_graph(deps)
