"""Konfiguracja z agents/.env (zmienne RADIO_*)."""

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

AGENT_DIR = Path(__file__).resolve().parents[2]  # agents/radio-agent
load_dotenv(AGENT_DIR.parent / ".env")


@dataclass(frozen=True)
class Settings:
    radio_url: str
    whisper_model: str
    stt_model: str  # alias whisper na LiteLLM proxy; puste = lokalny faster-whisper
    language: str
    chunk_seconds: int
    summary_interval_s: int
    speak: bool
    tts_voice: str
    min_importance_to_speak: int
    interests: str
    db_path: Path

    @classmethod
    def from_env(cls) -> "Settings":
        e = os.environ.get
        return cls(
            radio_url=e("RADIO_URL", ""),  # URL streamu albo ścieżka do pliku audio
            whisper_model=e("RADIO_WHISPER_MODEL", "small"),
            stt_model=e("RADIO_STT_MODEL", ""),
            language=e("RADIO_LANGUAGE", "pl"),
            chunk_seconds=int(e("RADIO_CHUNK_SECONDS", "30")),
            summary_interval_s=int(e("RADIO_SUMMARY_MINUTES", "5")) * 60,
            speak=e("RADIO_SPEAK", "true").lower() == "true",
            tts_voice=e("RADIO_TTS_VOICE", "pl-PL-ZofiaNeural"),
            min_importance_to_speak=int(e("RADIO_MIN_IMPORTANCE_TO_SPEAK", "3")),
            interests=e(
                "RADIO_INTERESTS",
                "wiadomości, ostrzeżenia, pogoda, ruch drogowy, ważne ogłoszenia",
            ),
            db_path=Path(e("RADIO_DB", str(AGENT_DIR / "data" / "radio.db"))),
        )
