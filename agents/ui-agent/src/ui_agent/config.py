"""Configuration for the UI agent."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    db_path: Path
    interests: str

    @classmethod
    def from_env(cls) -> "Settings":
        default_db = Path(__file__).resolve().parents[3] / "radio-agent" / "data" / "radio.db"
        db_path = Path(os.environ.get("RADIO_DB", str(default_db))).expanduser()
        return cls(
            db_path=db_path,
            interests=os.environ.get("RADIO_INTERESTS", ""),
        )
