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
from tools import SNAPSHOT_TOOL_SCHEMAS, TOOL_SCHEMAS, SecurityAgentToolbox  # noqa: E402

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

SNAPSHOT_SYSTEM_PROMPT = """Jesteś autonomicznym agentem archiwizacji offline w aplikacji radiowej.
Właśnie powróciło połączenie Wi-Fi. Twoim zadaniem jest pobrać kompletne snapshoty offline (HTML z CSS) dla KAŻDEGO adresu URL z kolejki, zanim połączenie znowu zniknie.

Zasady działania:
1. Dla KAŻDEGO podanego adresu URL wywołaj narzędzie `capture_webpage_snapshot` z parametrem `url` oraz `wait_seconds` ustawionym zgodnie z zaleceniem (10-15 sekund).
2. Nie pomijaj żadnego linku z kolejki.
3. Po pobraniu wszystkich linków napisz krótkie podsumowanie po polsku (2-4 zdania): ile stron zapisano w folderze snapshots oraz czy wystąpiły jakieś błędy."""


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
            "mode": "security",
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
        "mode": "security",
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


def _normalize_url(url: str) -> str:
    cleaned = url.strip()
    if cleaned and not cleaned.lower().startswith(("http://", "https://")):
        cleaned = "https://" + cleaned
    return cleaned


def run_snapshot_agent(
    urls: list[str],
    notes_path: Path,
    snapshots_dir: Path,
    model: str = DEFAULT_MODEL,
    wait_seconds: int = 12,
    bridge_url: str | None = None,
    bridge_token: str | None = None,
    json_mode: bool = False,
) -> dict[str, Any]:
    cleaned_urls = []
    seen = set()
    for raw in urls:
        norm = _normalize_url(raw)
        if norm and norm not in seen:
            seen.add(norm)
            cleaned_urls.append(norm)

    if not cleaned_urls:
        return {
            "ok": True,
            "mode": "snapshots",
            "model": model,
            "verdict": "Kolejka linków jest pusta — brak stron do pobrania.",
            "captured": [],
            "failed": [],
            "toolCalls": [],
            "steps": 0,
            "snapshotsDir": str(snapshots_dir),
        }

    wait_sec = max(10, min(15, int(wait_seconds)))
    toolbox = SecurityAgentToolbox(
        notes_path=notes_path,
        snapshots_dir=snapshots_dir,
        bridge_url=bridge_url,
        bridge_token=bridge_token,
        default_wait_seconds=wait_sec,
    )
    tool_trace: list[dict[str, Any]] = []
    attempted_urls: set[str] = set()

    url_list_text = "\n".join(f"{idx + 1}. {u}" for idx, u in enumerate(cleaned_urls))
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SNAPSHOT_SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Wi-Fi właśnie wróciło! Pobierz kompletne snapshoty offline (HTML + CSS) "
                f"dla wszystkich poniższych adresów z kolejki, używając wait_seconds={wait_sec}:\n\n"
                f"{url_list_text}"
            ),
        },
    ]

    max_steps = max(8, len(cleaned_urls) * 2 + 4)
    final_verdict = ""
    steps_executed = 0
    nudged_once = False

    emit_status(
        f"Wi-Fi wróciło! Agent ({model}) uruchamia pobieranie {len(cleaned_urls)} snapshotów...",
        json_mode,
    )

    for step in range(1, max_steps + 1):
        steps_executed = step
        response = ollama.chat(
            model=model,
            messages=messages,
            tools=SNAPSHOT_TOOL_SCHEMAS,
            options={"temperature": 0.1},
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
            remaining = [u for u in cleaned_urls if u not in attempted_urls]
            if remaining and not nudged_once:
                nudged_once = True
                rem_text = "\n".join(f"- {u}" for u in remaining)
                messages.append(
                    {
                        "role": "user",
                        "content": (
                            f"Nie pobrałeś jeszcze wszystkich linków z kolejki. "
                            f"Wywołaj `capture_webpage_snapshot` (wait_seconds={wait_sec}) dla pozostałych adresów:\n{rem_text}"
                        ),
                    }
                )
                continue
            final_verdict = (msg.content or "").strip()
            break

        for tc in msg.tool_calls:
            fn_name = tc.function.name
            fn_args = dict(tc.function.arguments or {})
            if fn_name == "capture_webpage_snapshot":
                target_url = _normalize_url(str(fn_args.get("url", "")))
                if target_url in attempted_urls:
                    tool_result = f"Adres {target_url} był już pobrany w tej sesji."
                else:
                    attempted_urls.add(target_url)
                    fn_args["url"] = target_url
                    fn_args["wait_seconds"] = wait_sec
                    emit_status(
                        f"Agent pobiera snapshot ({wait_sec}s ładowania): {target_url}",
                        json_mode,
                    )
                    tool_result = toolbox.execute(fn_name, fn_args)
            else:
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

    # Safety net: guarantee no queued link is silently dropped if the small 2B model stopped early
    for missing_url in cleaned_urls:
        if missing_url not in attempted_urls:
            attempted_urls.add(missing_url)
            emit_status(
                f"Agent dokańcza pobieranie snapshotu ({wait_sec}s): {missing_url}",
                json_mode,
            )
            args = {"url": missing_url, "wait_seconds": wait_sec}
            tool_result = toolbox.execute("capture_webpage_snapshot", args)
            tool_trace.append(
                {
                    "step": steps_executed + 1,
                    "name": "capture_webpage_snapshot",
                    "arguments": args,
                    "result": tool_result,
                }
            )

    if not final_verdict:
        ok_count = len(toolbox.captured_snapshots)
        fail_count = len(toolbox.failed_snapshots)
        final_verdict = (
            f"Agent zakończył archiwizację offline po powrocie Wi-Fi: "
            f"zapisano {ok_count} z {len(cleaned_urls)} stron w folderze snapshots"
            + (f" (błędy: {fail_count})." if fail_count else ".")
        )

    return {
        "ok": True,
        "mode": "snapshots",
        "model": model,
        "verdict": final_verdict,
        "captured": toolbox.captured_snapshots,
        "failed": toolbox.failed_snapshots,
        "toolCalls": tool_trace,
        "steps": steps_executed,
        "snapshotsDir": str(snapshots_dir),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Autonomiczny agent bezpieczeństwa i snapshotów offline (Ollama gemma4:e2b)."
    )
    parser.add_argument(
        "--mode",
        choices=["security", "snapshots"],
        default="security",
        help="Tryb pracy agenta: security (analiza transkrypcji) lub snapshots (pobieranie stron).",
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
        help="Plik z transkrypcją (tryb security) lub plik JSON z listą URL-i (tryb snapshots).",
    )
    parser.add_argument(
        "--notes",
        type=Path,
        default=PROJECT_ROOT / "notatki.txt",
        help="Ścieżka do pliku notatki.txt.",
    )
    parser.add_argument(
        "--snapshots-dir",
        type=Path,
        default=PROJECT_ROOT / "snapshots",
        help="Folder docelowy dla zapisanych snapshotów offline.",
    )
    parser.add_argument(
        "--wait-seconds",
        type=int,
        default=12,
        help="Czas oczekiwania po załadowaniu strony w sekundach (10-15, domyślnie 12).",
    )
    parser.add_argument(
        "--bridge-url",
        type=str,
        default=None,
        help="Wewnętrzny adres lokalnego silnika snapshotów Electrona.",
    )
    parser.add_argument(
        "--bridge-token",
        type=str,
        default=None,
        help="Token autoryzacyjny dla lokalnego mostka snapshotów.",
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
        if args.mode == "snapshots":
            if not args.input.exists():
                raise FileNotFoundError(f"Nie znaleziono pliku z kolejką linków: {args.input}")
            raw_payload = json.loads(args.input.read_text(encoding="utf-8"))
            if isinstance(raw_payload, list):
                urls = [
                    item["url"] if isinstance(item, dict) else str(item)
                    for item in raw_payload
                ]
            elif isinstance(raw_payload, dict) and isinstance(raw_payload.get("urls"), list):
                urls = [str(u) for u in raw_payload["urls"]]
            else:
                urls = []

            result = run_snapshot_agent(
                urls=urls,
                notes_path=args.notes,
                snapshots_dir=args.snapshots_dir,
                model=args.model,
                wait_seconds=args.wait_seconds,
                bridge_url=args.bridge_url,
                bridge_token=args.bridge_token,
                json_mode=args.json,
            )
        else:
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
            print("\n=== WYNIK AGENTA ===")
            print(result["verdict"])
            if result.get("toolCalls"):
                print("\nWywołane narzędzia:")
                for tc in result["toolCalls"]:
                    print(f" - {tc['name']}({tc['arguments']}) -> {tc['result']}")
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
