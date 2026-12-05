from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8")

# Allow running both as `python security_agent/agent.py` and `python -m security_agent.agent`
AGENT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = AGENT_DIR.parent
if str(AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(AGENT_DIR))

import ollama  # noqa: E402
from tools import TOOL_SCHEMAS, SecurityAgentToolbox  # noqa: E402

DEFAULT_MODEL = "gemma4:e2b"

SYSTEM_PROMPT = """Jesteś autonomicznym agentem nasłuchu radiowego odpowiedzialnym za bezpieczeństwo.
Twoim zadaniem jest przeanalizować transkrypcję nagrania z mikrofonu/radia i ocenić, czy zawiera ona WAŻNY KOMUNIKAT Z PERSPEKTYWY BEZPIECZEŃSTWA.

Za ważne komunikaty bezpieczeństwa uznawaj m.in.:
- zagrożenia życia lub zdrowia, wypadki, pilną potrzebę pomocy medycznej,
- pożar, dym, wybuch, wyciek gazu/chemikaliów, ewakuację, alarmy,
- włamanie, kradzież, nieautoryzowany dostęp, podejrzane osoby lub paczki, przemoc, groźby,
- awarie krytycznej infrastruktury (prąd, woda, serwerownia, systemy alarmowe),
- incydenty cyberbezpieczeństwa (atak, ransomware, wyciek danych, ujawnienie haseł/kluczy dostępu),
- ostrzeżenia służb lub komunikaty kryzysowe.
- ostrzeżenia charakterystyczne dla sytuacji kryzysowych, np. rozdystrybuowanie wody, żywności, leków, środków ochrony osobistej, ewakuacja, alarmy.

Za NIEISTOTNE dla bezpieczeństwa uznawaj zwykłe rozmowy codzienne, testy mikrofonu (np. "test", "rozpoczynam nagranie"), pozdrowienia, notatki niezwiązane z zagrożeniem.

Zasady działania agenta:
1. Przeanalizuj dokładnie treść transkrypcji.
2. Jeśli uznasz, że nagranie ZAWIERA ważny komunikat bezpieczeństwa:
   - obowiązkowo wywołaj narzędzie `append_security_note`, aby dopisać zdarzenie do pliku `notatki.txt`.
   - (opcjonalnie możesz najpierw sprawdzić wcześniejsze wpisy przez `read_notes`).
3. Jeśli nagranie NIE ZAWIERA ważnego komunikatu bezpieczeństwa:
   - NIE wywołuj `append_security_note`.
4. Na końcu zawsze odpowiedz po polsku w 2-4 zwięzłych zdaniach:
   - jasno stwierdź, czy wykryto ważny komunikat bezpieczeństwa,
   - uzasadnij swoją ocenę,
   - jeśli zapisałeś wpis w `notatki.txt`, potwierdź to w odpowiedzi."""


def emit_status(message: str, json_mode: bool) -> None:
    if json_mode:
        print(f"STATUS:{message}", file=sys.stderr, flush=True)
    else:
        print(f"[Agent] {message}", flush=True)


def check_ollama(model: str = DEFAULT_MODEL, notes_path: Path | None = None) -> dict[str, Any]:
    target_notes = notes_path or (PROJECT_ROOT / "notatki.txt")
    try:
        listing = ollama.list()
        installed_models = [m.model for m in listing.models]
        model_available = any(
            m == model or m.startswith(f"{model}:") for m in installed_models
        )
        return {
            "ok": model_available,
            "ollamaRunning": True,
            "model": model,
            "modelAvailable": model_available,
            "installedModels": installed_models,
            "notesPath": str(target_notes),
            "error": (
                None
                if model_available
                else f"Model '{model}' nie jest zainstalowany w Ollama. Dostępne: {', '.join(installed_models) or 'brak'}."
            ),
        }
    except Exception as exc:
        return {
            "ok": False,
            "ollamaRunning": False,
            "model": model,
            "modelAvailable": False,
            "installedModels": [],
            "notesPath": str(target_notes),
            "error": f"Nie można połączyć z serwerem Ollama: {exc}",
        }


def run_security_agent(
    transcript: str,
    notes_path: Path,
    model: str = DEFAULT_MODEL,
    max_steps: int = 6,
    json_mode: bool = False,
) -> dict[str, Any]:
    cleaned_transcript = (transcript or "").strip()
    if not cleaned_transcript:
        notes_content = (
            notes_path.read_text(encoding="utf-8") if notes_path.exists() else ""
        )
        return {
            "ok": True,
            "model": model,
            "isSecurityRelevant": False,
            "noteAdded": False,
            "severity": "BRAK",
            "category": None,
            "verdict": "Transkrypcja jest pusta — brak treści do analizy bezpieczeństwa.",
            "toolCalls": [],
            "steps": 0,
            "notesPath": str(notes_path),
            "notesContent": notes_content,
        }

    toolbox = SecurityAgentToolbox(notes_path=notes_path)
    tool_trace: list[dict[str, Any]] = []

    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "Przeanalizuj poniższą transkrypcję nagrania pod kątem bezpieczeństwa. "
                "Jeśli zawiera ważny komunikat bezpieczeństwa, użyj narzędzia `append_security_note`.\n\n"
                f"TRANSKRYPCJA:\n\"\"\"\n{cleaned_transcript}\n\"\"\""
            ),
        },
    ]

    final_verdict = ""
    steps_executed = 0

    emit_status(f"Agent ({model}) analizuje nagranie pod kątem bezpieczeństwa...", json_mode)

    for step in range(1, max_steps + 1):
        steps_executed = step
        response = ollama.chat(
            model=model,
            messages=messages,
            tools=TOOL_SCHEMAS,
            options={"temperature": 0.15},
        )

        msg = response.message
        assistant_entry: dict[str, Any] = {
            "role": "assistant",
            "content": msg.content or "",
        }
        if msg.tool_calls:
            assistant_entry["tool_calls"] = [
                {
                    "function": {
                        "name": tc.function.name,
                        "arguments": dict(tc.function.arguments or {}),
                    }
                }
                for tc in msg.tool_calls
            ]
        messages.append(assistant_entry)

        if not msg.tool_calls:
            final_verdict = (msg.content or "").strip()
            break

        for tc in msg.tool_calls:
            fn_name = tc.function.name
            fn_args = dict(tc.function.arguments or {})
            emit_status(f"Agent wywołuje narzędzie: {fn_name}...", json_mode)
            tool_result = toolbox.execute(fn_name, fn_args)
            tool_trace.append(
                {
                    "step": step,
                    "name": fn_name,
                    "arguments": fn_args,
                    "result": tool_result,
                }
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_name": fn_name,
                    "content": tool_result,
                }
            )

        emit_status(f"Agent ({model}) przygotowuje końcową ocenę...", json_mode)

    if not final_verdict:
        if toolbox.note_added:
            last = toolbox.added_entries[-1]
            final_verdict = (
                f"Wykryto ważny komunikat bezpieczeństwa [{last['severity']} / {last['category']}]: "
                f"{last['summary']} Zdarzenie zostało dopisane do pliku notatki.txt."
            )
        else:
            final_verdict = (
                "Nie wykryto ważnych komunikatów z perspektywy bezpieczeństwa. "
                "Nie dodano wpisu do pliku notatki.txt."
            )

    notes_content = notes_path.read_text(encoding="utf-8") if notes_path.exists() else ""
    last_entry = toolbox.added_entries[-1] if toolbox.added_entries else None

    return {
        "ok": True,
        "model": model,
        "isSecurityRelevant": toolbox.note_added,
        "noteAdded": toolbox.note_added,
        "severity": last_entry["severity"] if last_entry else "BRAK",
        "category": last_entry["category"] if last_entry else None,
        "addedEntries": toolbox.added_entries,
        "verdict": final_verdict,
        "toolCalls": tool_trace,
        "steps": steps_executed,
        "notesPath": str(notes_path),
        "notesContent": notes_content,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Autonomiczny agent bezpieczeństwa (Ollama gemma4:e2b) analizujący transkrypcje."
    )
    parser.add_argument(
        "--text",
        type=str,
        default=None,
        help="Bezpośredni tekst transkrypcji do analizy.",
    )
    parser.add_argument(
        "--input",
        type=Path,
        default=PROJECT_ROOT / "transkrypcja.txt",
        help="Plik z transkrypcją (domyślnie transkrypcja.txt w katalogu głównym).",
    )
    parser.add_argument(
        "--notes",
        type=Path,
        default=PROJECT_ROOT / "notatki.txt",
        help="Ścieżka do pliku notatki.txt (domyślnie notatki.txt w katalogu głównym).",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=DEFAULT_MODEL,
        help=f"Model Ollama (domyślnie {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Zwróć wynik jako JSON na stdout.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Sprawdź połączenie z Ollama i dostępność modelu gemma4:e2b.",
    )

    args = parser.parse_args()

    if args.check:
        report = check_ollama(model=args.model, notes_path=args.notes)
        print(json.dumps(report, ensure_ascii=False))
        return

    try:
        if args.text is not None:
            transcript = args.text
        else:
            if not args.input.exists():
                raise FileNotFoundError(f"Nie znaleziono pliku transkrypcji: {args.input}")
            transcript = args.input.read_text(encoding="utf-8")

        result = run_security_agent(
            transcript=transcript,
            notes_path=args.notes,
            model=args.model,
            json_mode=args.json,
        )

        if args.json:
            print(json.dumps(result, ensure_ascii=False))
        else:
            print("\n=== OCENA AGENTA BEZPIECZEŃSTWA ===")
            print(result["verdict"])
            if result["toolCalls"]:
                print("\nWywołane narzędzia:")
                for tc in result["toolCalls"]:
                    print(f" - {tc['name']}({tc['arguments']}) -> {tc['result']}")
            print(f"\nWpis w notatki.txt: {'TAK' if result['noteAdded'] else 'NIE'}")
    except Exception as exc:
        if args.json:
            print(
                json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
                flush=True,
            )
            sys.exit(1)
        raise


if __name__ == "__main__":
    main()
