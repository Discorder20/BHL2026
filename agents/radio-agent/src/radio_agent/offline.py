"""Tryb offline: które elementy stosu działają lokalnie, a które wymagają sieci.

Zadanie wymaga pełnej autonomii bez Internetu. Testować można na modelach przez API
(domyślnie), a `RADIO_OFFLINE=true` przełącza wybór backendów na lokalne i ostrzega o reszcie.
"""

import ipaddress
import os
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlparse

from radio_agent.config import Settings


@dataclass(frozen=True)
class Component:
    name: str
    backend: str
    local: bool
    detail: str = ""


def is_local_url(url: str) -> bool:
    """True dla localhost, pętli zwrotnej i adresów prywatnych (LAN)."""
    host = urlparse(url).hostname or ""
    if host in ("localhost", "host.docker.internal") or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def resolve_tts_backend(s: Settings) -> str:
    """edge (online) | piper | espeak | none. `auto`: offline -> lokalny, inaczej edge."""
    if s.tts_backend != "auto":
        return s.tts_backend
    if not s.offline:
        return "edge"
    if s.piper_model and shutil.which("piper"):
        return "piper"
    if shutil.which("espeak-ng"):
        return "espeak"
    return "none"


def _is_file_source(url: str) -> bool:
    return bool(url) and not url.startswith(("http://", "https://", "rtmp"))


def describe_stack(s: Settings, env: Mapping[str, str] = os.environ) -> list[Component]:
    base_url = env.get("LLM_BASE_URL", "")

    if _is_file_source(s.radio_url):
        source = Component("Źródło audio", "plik lokalny", True, s.radio_url)
    elif s.radio_url:
        source = Component(
            "Źródło audio",
            "strumień internetowy",
            False,
            "w kryzysie użyj nagrania lub wejścia liniowego",
        )
    else:
        source = Component("Źródło audio", "nie ustawiono (RADIO_URL)", False)

    if s.stt_model:
        stt = Component(
            "STT (mowa → tekst)",
            f"endpoint {s.stt_model}",
            is_local_url(base_url) if base_url else False,
            base_url or "brak LLM_BASE_URL",
        )
    else:
        stt = Component(
            "STT (mowa → tekst)",
            f"faster-whisper {s.whisper_model}",
            True,
            "lokalnie na CPU",
        )

    if base_url:
        llm = Component(
            "LLM (podsumowania, czat)",
            "OpenAI-compatible",
            is_local_url(base_url),
            base_url,
        )
    else:
        llm = Component(
            "LLM (podsumowania, czat)",
            env.get("MODEL", "nie ustawiono"),
            False,
            "API dostawcy chmurowego",
        )

    tts_backend = resolve_tts_backend(s)
    tts = Component(
        "TTS (czytanie na głos)",
        tts_backend,
        tts_backend != "edge",
        "edge-tts wymaga sieci" if tts_backend == "edge" else "",
    )

    return [
        source,
        stt,
        llm,
        tts,
        Component("Baza danych", "SQLite", True, str(s.db_path)),
        Component("Protokół agenta", "ACP po stdio", True),
    ]


def offline_report(s: Settings, env: Mapping[str, str] = os.environ) -> str:
    comps = describe_stack(s, env)
    lines = [f"Tryb: {'OFFLINE' if s.offline else 'testowy (API dozwolone)'}"]
    for c in comps:
        mark = "✔ lokalnie" if c.local else "✖ wymaga sieci"
        extra = f" ({c.detail})" if c.detail else ""
        lines.append(f"- {c.name}: {c.backend}{extra} — {mark}")
    remote = [c.name for c in comps if not c.local]
    lines.append(
        "Gotowe do pracy bez Internetu."
        if not remote
        else "Do pracy offline zamień: " + ", ".join(remote) + "."
    )
    return "\n".join(lines)
