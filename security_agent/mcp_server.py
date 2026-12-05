from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdin, "reconfigure"):
    sys.stdin.reconfigure(encoding="utf-8")
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

AGENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = Path(os.environ.get("RADIO_PROJECT_DIR") or AGENT_DIR.parent).resolve()
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from agent import DEFAULT_MODEL, check_ollama, run_security_agent  # noqa: E402
from tools import SecurityAgentToolbox  # noqa: E402

MODEL_NAME = os.environ.get("OLLAMA_MODEL", DEFAULT_MODEL)
NOTES_PATH = PROJECT_ROOT / "notatki.txt"
TRANSCRIPT_PATH = PROJECT_ROOT / "transkrypcja.txt"
SNAPSHOTS_DIR = PROJECT_ROOT / "snapshots"
QUEUE_PATH = SNAPSHOTS_DIR / "queue.json"

mcp = FastMCP("radio-security-agent")


@mcp.tool()
def analyze_security_transcript(text: str = "", file_path: str = "") -> str:
    """
    Uruchamia autonomicznego agenta bezpieczeństwa (Ollama gemma4:e2b) na podanym tekście
    lub pliku transkrypcji (domyślnie transkrypcja.txt). Jeśli wykryje ważny komunikat
    bezpieczeństwa, automatycznie dopisuje zdarzenie do pliku notatki.txt.
    """
    source_text = (text or "").strip()
    if not source_text:
        target_file = Path(file_path) if file_path.strip() else TRANSCRIPT_PATH
        if not target_file.exists():
            return json.dumps(
                {"ok": False, "error": f"Nie znaleziono pliku transkrypcji: {target_file}"},
                ensure_ascii=False,
            )
        source_text = target_file.read_text(encoding="utf-8")

    result = run_security_agent(
        transcript=source_text,
        notes_path=NOTES_PATH,
        model=MODEL_NAME,
        json_mode=True,
    )
    return json.dumps(result, ensure_ascii=False, indent=2)


@mcp.tool()
def read_latest_transcript() -> str:
    """Odczytuje najnowszą transkrypcję nagrania z pliku transkrypcja.txt."""
    if not TRANSCRIPT_PATH.exists():
        return "Plik transkrypcja.txt jeszcze nie istnieje."
    content = TRANSCRIPT_PATH.read_text(encoding="utf-8").strip()
    return content or "Plik transkrypcja.txt jest pusty."


@mcp.tool()
def read_security_notes() -> str:
    """Odczytuje zapisane incydenty bezpieczeństwa z pliku notatki.txt."""
    toolbox = SecurityAgentToolbox(notes_path=NOTES_PATH, snapshots_dir=SNAPSHOTS_DIR)
    return toolbox.execute("read_notes", {})


@mcp.tool()
def append_security_note(
    severity: str,
    category: str,
    summary: str,
    quote: str = "",
) -> str:
    """
    Dopisuje nowy wpis bezpieczeństwa do pliku notatki.txt.
    severity: NISKI | SREDNI | WYSOKI | KRYTYCZNY.
    """
    toolbox = SecurityAgentToolbox(notes_path=NOTES_PATH, snapshots_dir=SNAPSHOTS_DIR)
    return toolbox.execute(
        "append_security_note",
        {
            "severity": severity,
            "category": category,
            "summary": summary,
            "quote": quote,
        },
    )


@mcp.tool()
def capture_webpage_snapshot(url: str, wait_seconds: int = 12) -> str:
    """
    Pobiera snapshot offline strony (HTML + CSS) po 10-15 sekundach ładowania
    i zapisuje go w folderze snapshots/.
    """
    toolbox = SecurityAgentToolbox(
        notes_path=NOTES_PATH,
        snapshots_dir=SNAPSHOTS_DIR,
        default_wait_seconds=max(10, min(15, int(wait_seconds))),
    )
    return toolbox.execute(
        "capture_webpage_snapshot",
        {"url": url, "wait_seconds": max(10, min(15, int(wait_seconds)))},
    )


@mcp.tool()
def list_saved_snapshots() -> str:
    """Zwraca listę zapisanych snapshotów offline z folderu snapshots/."""
    toolbox = SecurityAgentToolbox(notes_path=NOTES_PATH, snapshots_dir=SNAPSHOTS_DIR)
    return toolbox.execute("list_saved_snapshots", {})


@mcp.tool()
def manage_link_queue(action: str = "list", url: str = "") -> str:
    """
    Zarządza kolejką linków aplikacji radiowej (snapshots/queue.json).
    action: 'list' | 'add' | 'remove'.
    """
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    queue = []
    if QUEUE_PATH.exists():
        try:
            raw = json.loads(QUEUE_PATH.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                queue = raw
        except Exception:
            queue = []

    act = (action or "list").strip().lower()
    if act == "list":
        if not queue:
            return "Kolejka linków jest pusta."
        return json.dumps(queue, ensure_ascii=False, indent=2)

    cleaned = (url or "").strip()
    if not cleaned:
        return f"Błąd: akcja '{act}' wymaga podania adresu URL."
    if not cleaned.lower().startswith(("http://", "https://")):
        cleaned = "https://" + cleaned

    if act == "add":
        queue.append(
            {
                "id": str(uuid.uuid4()),
                "url": cleaned,
                "status": "pending",
                "addedAt": datetime.now().isoformat(),
                "snapshotPath": None,
                "title": None,
                "error": None,
            }
        )
        QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
        return f"Dodano link do kolejki: {cleaned}"

    if act == "remove":
        before = len(queue)
        queue = [
            item
            for item in queue
            if str(item.get("url", "")).rstrip("/").lower() != cleaned.rstrip("/").lower()
        ]
        QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
        return f"Usunięto {before - len(queue)} wpis(y) dla: {cleaned}"

    return f"Nieznana akcja: {action}. Dozwolone: list, add, remove."


@mcp.tool()
def check_agent_status() -> str:
    """Sprawdza status Ollama, modelu gemma4:e2b oraz plików projektu radiowego."""
    report = check_ollama(model=MODEL_NAME, notes_path=NOTES_PATH)
    report["transcriptExists"] = TRANSCRIPT_PATH.exists()
    report["notesExists"] = NOTES_PATH.exists()
    report["snapshotsDir"] = str(SNAPSHOTS_DIR)
    return json.dumps(report, ensure_ascii=False, indent=2)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
