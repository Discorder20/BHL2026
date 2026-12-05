from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_notes",
            "description": (
                "Odczytuje aktualną zawartość pliku notatki.txt, aby sprawdzić wcześniej "
                "zapisane incydenty bezpieczeństwa i uniknąć duplikatów."
            ),
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_current_time",
            "description": "Zwraca aktualną lokalną datę i godzinę systemu.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "append_security_note",
            "description": (
                "Dopisuje wpis o ważnym wydarzeniu bezpieczeństwa do pliku notatki.txt. "
                "Wywołaj to narzędzie TYLKO wtedy, gdy nagranie zawiera istotny komunikat "
                "z perspektywy bezpieczeństwa (np. pożar, wypadek, ewakuacja, włamanie, "
                "groźba, awaria infrastruktury, wyciek danych/haseł, atak cybernetyczny, "
                "zagrożenie zdrowia lub życia, podejrzana aktywność). "
                "NIE wywołuj tego narzędzia dla zwykłych, bezpiecznych rozmów lub testów."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "severity": {
                        "type": "string",
                        "enum": ["NISKI", "SREDNI", "WYSOKI", "KRYTYCZNY"],
                        "description": "Poziom ważności / zagrożenia zdarzenia.",
                    },
                    "category": {
                        "type": "string",
                        "description": (
                            "Krótka kategoria zdarzenia, np. Pożar/Ewakuacja, "
                            "Włamanie/Intruz, Cyberbezpieczeństwo, Zagrożenie medyczne, "
                            "Awaria infrastruktury, Zagrożenie fizyczne, Podejrzana aktywność."
                        ),
                    },
                    "summary": {
                        "type": "string",
                        "description": "Zwięzły opis zdarzenia bezpieczeństwa po polsku.",
                    },
                    "quote": {
                        "type": "string",
                        "description": "Kluczowy fragment (cytat) z transkrypcji potwierdzający zdarzenie.",
                    },
                },
                "required": ["severity", "category", "summary", "quote"],
            },
        },
    },
]


class SecurityAgentToolbox:
    """Executes tool calls made by the Ollama security agent and records actions."""

    def __init__(self, notes_path: Path) -> None:
        self.notes_path = notes_path
        self.note_added: bool = False
        self.added_entries: list[dict[str, str]] = []

    def execute(self, name: str, arguments: dict[str, Any] | None) -> str:
        args = arguments or {}
        if name == "read_notes":
            return self._read_notes()
        if name == "get_current_time":
            return self._get_current_time()
        if name == "append_security_note":
            return self._append_security_note(
                severity=str(args.get("severity", "SREDNI")).upper().strip(),
                category=str(args.get("category", "Bezpieczeństwo")).strip(),
                summary=str(args.get("summary", "")).strip(),
                quote=str(args.get("quote", "")).strip(),
            )
        return f"Błąd: nieznane narzędzie '{name}'."

    def _get_current_time(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _read_notes(self) -> str:
        if not self.notes_path.exists():
            return "Plik notatki.txt jeszcze nie istnieje (brak wcześniejszych wpisów)."
        content = self.notes_path.read_text(encoding="utf-8").strip()
        if not content:
            return "Plik notatki.txt jest pusty."
        # Return last 3000 chars so context stays focused for small models
        if len(content) > 3000:
            return "...[wcześniejsze wpisy pominięto]...\n" + content[-3000:]
        return content

    def _append_security_note(
        self,
        severity: str,
        category: str,
        summary: str,
        quote: str,
    ) -> str:
        valid_severities = {"NISKI", "SREDNI", "WYSOKI", "KRYTYCZNY"}
        if severity not in valid_severities:
            severity = "SREDNI"
        if not summary:
            return "Błąd: pole 'summary' nie może być puste."

        timestamp = self._get_current_time()
        entry_lines = [
            f"[{timestamp}] [{severity}] [{category}]",
            f"Opis: {summary}",
        ]
        if quote:
            entry_lines.append(f"Cytat: \"{quote}\"")
        entry_lines.append("-" * 56)
        formatted_entry = "\n".join(entry_lines) + "\n"

        self.notes_path.parent.mkdir(parents=True, exist_ok=True)
        with self.notes_path.open("a", encoding="utf-8") as fh:
            fh.write(formatted_entry)

        self.note_added = True
        self.added_entries.append(
            {
                "timestamp": timestamp,
                "severity": severity,
                "category": category,
                "summary": summary,
                "quote": quote,
            }
        )

        return (
            f"Zapisano wpis bezpieczeństwa w {self.notes_path.name} "
            f"(czas: {timestamp}, poziom: {severity}, kategoria: {category})."
        )
