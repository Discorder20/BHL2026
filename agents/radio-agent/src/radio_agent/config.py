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
    offline: bool = (
        False  # RADIO_OFFLINE: wybieraj lokalne backendy i ostrzegaj o reszcie
    )
    tts_backend: str = "auto"  # auto | edge | piper | espeak | none
    piper_model: str = ""  # ścieżka do modelu .onnx dla Pipera
    approval: bool = (
        True  # RADIO_APPROVAL: prośba o zgodę operatora (ACP) dla pozycji krytycznych
    )
    approval_min: int = (
        5  # RADIO_APPROVAL_MIN: od jakiej ważności/pilności prosić o zgodę
    )
    approval_timeout_s: int = (
        60  # RADIO_APPROVAL_TIMEOUT_S: brak odpowiedzi = "timeout" (dane zostają)
    )
    backup_dir: Path = AGENT_DIR / "data" / "backups"  # RADIO_BACKUP_LOCAL_DIR
    backup_extra_dir: str = (
        ""  # RADIO_BACKUP_DIR: drugi katalog (np. zewnętrzny nośnik)
    )
    backup_keep: int = 10  # RADIO_BACKUP_KEEP: ile ostatnich kopii zostawić
    backup_interval_min: int = (
        15  # RADIO_BACKUP_INTERVAL_MIN: 0 = bez kopii cyklicznych
    )
    procedures_db: Path = (
        AGENT_DIR / "data" / "procedures.db"
    )  # RADIO_PROCEDURES_DB: baza procedur (RAG offline)
    dashboard_host: str = "127.0.0.1"
    dashboard_port: int = 8765
    dashboard_refresh_s: int = 5
    ui_curator_enabled: bool = True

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
            offline=e("RADIO_OFFLINE", "false").lower() == "true",
            tts_backend=e("RADIO_TTS", "auto").lower(),
            piper_model=e("RADIO_PIPER_MODEL", ""),
            approval=e("RADIO_APPROVAL", "true").lower() == "true",
            approval_min=int(e("RADIO_APPROVAL_MIN", "5")),
            approval_timeout_s=int(e("RADIO_APPROVAL_TIMEOUT_S", "60")),
            backup_dir=Path(
                e("RADIO_BACKUP_LOCAL_DIR", str(AGENT_DIR / "data" / "backups"))
            ),
            backup_extra_dir=e("RADIO_BACKUP_DIR", ""),
            backup_keep=int(e("RADIO_BACKUP_KEEP", "10")),
            backup_interval_min=int(e("RADIO_BACKUP_INTERVAL_MIN", "15")),
            procedures_db=Path(
                e("RADIO_PROCEDURES_DB", str(AGENT_DIR / "data" / "procedures.db"))
            ),
            dashboard_host=e("RADIO_DASHBOARD_HOST", "127.0.0.1"),
            dashboard_port=int(e("RADIO_DASHBOARD_PORT", "8765")),
            dashboard_refresh_s=int(e("RADIO_DASHBOARD_REFRESH", "5")),
            ui_curator_enabled=e("RADIO_UI_CURATOR", "true").lower() == "true",
        )
