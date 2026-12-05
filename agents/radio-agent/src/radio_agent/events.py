"""Ustrukturyzowane zdarzenia kryzysowe: model, normalizacja i deduplikacja (czysty Python, bez sieci i LLM).

Deduplikacja jest celowo deterministyczna: działa offline, jest powtarzalna i da się ją wytłumaczyć
operatorowi (to samo zdarzenie = ten sam typ + podobna lokalizacja + okno czasowe).
"""

import re
import unicodedata
from difflib import SequenceMatcher

from pydantic import BaseModel, Field

EVENT_TYPES = (
    "pożar",
    "wypadek",
    "zagrożenie chemiczne",
    "powódź",
    "pomoc medyczna",
    "zagrożenie bezpieczeństwa",
    "awaria infrastruktury",
    "pogoda",
    "inne",
)

# Okno, w którym kolejne zgłoszenie tego samego typu i miejsca traktujemy jako to samo zdarzenie.
DEDUP_WINDOW_H = 6.0

_STOP = {
    "ul", "ulica", "ulicy", "al", "aleje", "aleja", "alei", "pl", "plac", "placu",
    "os", "osiedle", "osiedlu", "w", "na", "k", "przy", "okolicy", "okolice", "rejonie",
}  # fmt: skip


class Event(BaseModel):
    """Jedno zdarzenie wyciągnięte z transkrypcji (wersja dla modelu)."""

    event_type: str = Field(
        description="Typ zdarzenia, jeden z: " + ", ".join(EVENT_TYPES)
    )
    location: str = Field(
        default="",
        description="Miejsce (ulica, miejscowość, rejon) dokładnie jak w transkrypcji; puste, jeśli nie padło",
    )
    casualties: int | None = Field(
        default=None,
        ge=0,
        description="Liczba poszkodowanych, jeśli podano; w przeciwnym razie null",
    )
    urgency: int = Field(
        ge=1, le=5, description="1 = informacja, 5 = bezpośrednie zagrożenie życia"
    )
    description: str = Field(
        description="1-2 zdania: co się stało i co zalecono. Tylko to, co padło w transkrypcji"
    )
    evidence: str = Field(
        default="",
        description="Dosłowny krótki cytat z transkrypcji (do 15 słów), który potwierdza zdarzenie",
    )
    segment_ids: list[int] = Field(
        default_factory=list,
        description="Numery segmentów (#id z początku linii transkrypcji), z których pochodzi zdarzenie",
    )


def strip_diacritics(s: str) -> str:
    s = (s or "").replace("ł", "l").replace("Ł", "L")
    return "".join(
        c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c)
    )


def norm(s: str) -> str:
    """Małe litery, bez polskich znaków i interpunkcji, pojedyncze spacje."""
    s = strip_diacritics(s).casefold()
    return " ".join(re.sub(r"[^\w\s]", " ", s).split())


def normalize_type(raw: str) -> str:
    """Sprowadza typ podany przez model do znanej listy (lub „inne”)."""
    n = norm(raw)
    if not n:
        return "inne"
    for t in EVENT_TYPES:
        if norm(t) == n:
            return t
    for t in EVENT_TYPES:  # np. „pozar w budynku” -> „pożar”
        if norm(t) in n or n in norm(t):
            return t
    best = max(EVENT_TYPES, key=lambda t: SequenceMatcher(None, norm(t), n).ratio())
    return best if SequenceMatcher(None, norm(best), n).ratio() >= 0.75 else "inne"


def _loc_tokens(loc: str) -> list[str]:
    return [t for t in norm(loc).split() if t not in _STOP]


def location_key(loc: str) -> str:
    """Stabilny klucz lokalizacji (tokeny uporządkowane), do podglądu i diagnostyki."""
    return " ".join(sorted(_loc_tokens(loc)))


def locations_similar(a: str, b: str) -> bool:
    """Czy dwie lokalizacje to to samo miejsce.

    Polskie odmiany ("Marszałkowska"/"Marszałkowskiej") sprowadzamy do 5-literowych rdzeni,
    a różne numery domów ("10" vs "12") wykluczają zgodność.
    """
    ta, tb = _loc_tokens(a), _loc_tokens(b)
    if not ta or not tb:
        return False
    na = {t for t in ta if t.isdigit()}
    nb = {t for t in tb if t.isdigit()}
    if na and nb and na != nb:
        return False
    sa, sb = {t[:5] for t in ta}, {t[:5] for t in tb}
    return len(sa & sb) / len(sa | sb) >= 0.5


def descriptions_similar(a: str, b: str) -> bool:
    return SequenceMatcher(None, norm(a), norm(b)).ratio() >= 0.6


def same_event(new: dict, old: dict) -> bool:
    """Zasady deduplikacji: ten sam typ i (podobna lokalizacja LUB brak lokalizacji + podobny opis)."""
    if normalize_type(new["event_type"]) != old["event_type"]:
        return False
    if new.get("location") and old.get("location"):
        return locations_similar(new["location"], old["location"])
    return descriptions_similar(new.get("description", ""), old.get("description", ""))


def verify_evidence(evidence: str, transcript: str) -> bool:
    """Ograniczanie halucynacji: czy cytat dowodowy faktycznie pochodzi z transkrypcji.

    Transkrypcja bywa zniekształcona, więc wystarczy, że ≥ 80% słów cytatu występuje w tekście.
    """
    words = norm(evidence).split()
    if not words:
        return False
    have = set(norm(transcript).split())
    return sum(w in have for w in words) / len(words) >= 0.8


def clean_segment_ids(ids: list, valid: set[int]) -> list[int]:
    """Ograniczanie halucynacji: zostają tylko numery segmentów, które naprawdę były w oknie (bez duplikatów)."""
    out: list[int] = []
    for i in ids or []:
        if isinstance(i, int) and i in valid and i not in out:
            out.append(i)
    return out


def locate_segments(evidence: str, segments: list[dict]) -> list[int]:
    """Gdy model nie podał segmentów: znajdź te, w których występuje cytat dowodowy (≥ 80% słów)."""
    return [
        s["id"]
        for s in segments
        if s.get("id") is not None and verify_evidence(evidence, s["text"])
    ]
