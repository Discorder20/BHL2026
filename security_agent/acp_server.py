from __future__ import annotations

import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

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

import ollama  # noqa: E402
from tools import SNAPSHOT_TOOL_SCHEMAS, TOOL_SCHEMAS, SecurityAgentToolbox  # noqa: E402

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "gemma4:e2b")
NOTES_PATH = PROJECT_ROOT / "notatki.txt"
TRANSCRIPT_PATH = PROJECT_ROOT / "transkrypcja.txt"
SNAPSHOTS_DIR = PROJECT_ROOT / "snapshots"
QUEUE_PATH = SNAPSHOTS_DIR / "queue.json"

EXTRA_IDE_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "read_latest_transcript",
            "description": (
                "Odczytuje najnowszą transkrypcję nagrania radiowego z pliku transkrypcja.txt."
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
            "name": "manage_link_queue",
            "description": (
                "Zarządza kolejką linków do snapshotów offline (snapshots/queue.json). "
                "Obsługuje akcje: 'list', 'add' (wymaga url), 'remove' (wymaga url)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "action": {
                        "type": "string",
                        "enum": ["list", "add", "remove"],
                        "description": "Operacja na kolejce linków.",
                    },
                    "url": {
                        "type": "string",
                        "description": "Adres URL (wymagany dla add/remove).",
                    },
                },
                "required": ["action"],
            },
        },
    },
]

ALL_ACP_TOOLS: list[dict[str, Any]] = TOOL_SCHEMAS + SNAPSHOT_TOOL_SCHEMAS + EXTRA_IDE_TOOL_SCHEMAS

ACP_SYSTEM_PROMPT = """Jesteś autonomicznym agentem systemu DIORA STT-74 (Radio Transkryptor, Nasłuch Bezpieczeństwa i Archiwizacja Offline) uruchomionym przez protokół ACP w środowisku JetBrains IDE.

Masz dostęp do następujących narzędzi:
- `read_latest_transcript` — odczytuje plik `transkrypcja.txt` z najnowszym nagraniem z mikrofonu.
- `read_notes` — odczytuje dziennik zdarzeń bezpieczeństwa `notatki.txt`.
- `append_security_note` — zapisuje ważny komunikat bezpieczeństwa (zagrożenia, pożar, włamanie, cyberatak, awaria, ewakuacja itp.) do `notatki.txt`. NIE wywołuj dla bezpiecznych tekstów.
- `get_current_time` — zwraca aktualny czas lokalny.
- `capture_webpage_snapshot` — pobiera snapshot offline (HTML+CSS) podanego adresu URL do folderu `snapshots/`.
- `list_saved_snapshots` — wyświetla listę zapisanych stron offline.
- `manage_link_queue` — odczytuje, dodaje lub usuwa linki w kolejce `snapshots/queue.json`.

Zawsze odpowiadaj zwięźle i konkretnie w języku użytkownika (domyślnie po polsku). Gdy użytkownik prosi o analizę nagrania, najpierw odczytaj `transkrypcja.txt` (jeśli nie podał tekstu bezpośrednio) i jeśli wykryjesz zagrożenie bezpieczeństwa, zapisz je w `notatki.txt`."""


def log_err(msg: str) -> None:
    print(f"[radio-acp] {msg}", file=sys.stderr, flush=True)


def write_jsonrpc(payload: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def send_result(req_id: Any, result: dict[str, Any]) -> None:
    write_jsonrpc({"jsonrpc": "2.0", "id": req_id, "result": result})


def send_error(req_id: Any, code: int, message: str) -> None:
    write_jsonrpc(
        {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": code, "message": message},
        }
    )


def send_session_update(session_id: str, update: dict[str, Any]) -> None:
    write_jsonrpc(
        {
            "jsonrpc": "2.0",
            "method": "session/update",
            "params": {
                "sessionId": session_id,
                "update": update,
            },
        }
    )


def _manage_link_queue(action: str, url: str = "") -> str:
    SNAPSHOTS_DIR.mkdir(parents=True, exist_ok=True)
    queue: list[dict[str, Any]] = []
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
            return "Kolejka linków (snapshots/queue.json) jest pusta."
        return "\n".join(
            f"- [{item.get('status', 'pending')}] {item.get('url', '')}"
            for item in queue
        )

    cleaned_url = (url or "").strip()
    if not cleaned_url:
        return f"Błąd: akcja '{act}' wymaga podania parametru 'url'."
    if not cleaned_url.lower().startswith(("http://", "https://")):
        cleaned_url = "https://" + cleaned_url

    if act == "add":
        if any(
            str(item.get("url", "")).rstrip("/").lower() == cleaned_url.rstrip("/").lower()
            and item.get("status") == "pending"
            for item in queue
        ):
            return f"Link {cleaned_url} znajduje się już w kolejce oczekujących."
        queue.append(
            {
                "id": str(uuid.uuid4()),
                "url": cleaned_url,
                "status": "pending",
                "addedAt": datetime.now().isoformat(),
                "snapshotPath": None,
                "title": None,
                "error": None,
            }
        )
        QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
        return f"Dodano link do kolejki snapshotów offline: {cleaned_url}"

    if act == "remove":
        before = len(queue)
        queue = [
            item
            for item in queue
            if str(item.get("url", "")).rstrip("/").lower() != cleaned_url.rstrip("/").lower()
        ]
        QUEUE_PATH.write_text(json.dumps(queue, ensure_ascii=False, indent=2), encoding="utf-8")
        removed = before - len(queue)
        return (
            f"Usunięto {removed} wpis(y) dla adresu {cleaned_url}."
            if removed
            else f"Nie znaleziono adresu {cleaned_url} w kolejce."
        )

    return f"Nieznana akcja '{action}'. Użyj 'list', 'add' lub 'remove'."


def execute_acp_tool(toolbox: SecurityAgentToolbox, name: str, args: dict[str, Any]) -> str:
    if name == "read_latest_transcript":
        if not TRANSCRIPT_PATH.exists():
            return "Plik transkrypcja.txt jeszcze nie istnieje."
        content = TRANSCRIPT_PATH.read_text(encoding="utf-8").strip()
        return content or "Plik transkrypcja.txt jest pusty."
    if name == "manage_link_queue":
        return _manage_link_queue(
            action=str(args.get("action", "list")),
            url=str(args.get("url", "")),
        )
    return toolbox.execute(name, args)


def extract_prompt_text(prompt_blocks: Any) -> str:
    if isinstance(prompt_blocks, str):
        return prompt_blocks.strip()
    if not isinstance(prompt_blocks, list):
        return ""
    parts: list[str] = []
    for block in prompt_blocks:
        if not isinstance(block, dict):
            continue
        btype = block.get("type")
        if btype == "text" and isinstance(block.get("text"), str):
            parts.append(block["text"])
        elif btype == "resource":
            res = block.get("resource") or {}
            uri = res.get("uri", "")
            text = res.get("text", "")
            if text:
                parts.append(f"[Załącznik: {uri}]\n{text}")
    return "\n\n".join(p.strip() for p in parts if p and p.strip())


class RadioACPServer:
    def __init__(self, model: str = DEFAULT_MODEL) -> None:
        self.model = model
        self.sessions: dict[str, dict[str, Any]] = {}

    def handle_message(self, msg: dict[str, Any]) -> None:
        req_id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}

        if not method:
            return

        try:
            if method == "initialize":
                self._handle_initialize(req_id, params)
            elif method == "authenticate":
                if req_id is not None:
                    send_result(req_id, {})
            elif method == "session/new":
                self._handle_session_new(req_id, params)
            elif method == "session/prompt":
                self._handle_session_prompt(req_id, params)
            elif method == "session/cancel":
                sid = params.get("sessionId")
                if sid in self.sessions:
                    self.sessions[sid]["cancelled"] = True
                if req_id is not None:
                    send_result(req_id, {})
            else:
                if req_id is not None:
                    send_error(req_id, -32601, f"Method not found: {method}")
        except Exception as exc:
            log_err(f"Error handling {method}: {exc}")
            if req_id is not None:
                send_error(req_id, -32603, str(exc))

    def _handle_initialize(self, req_id: Any, params: dict[str, Any]) -> None:
        client_ver = params.get("protocolVersion", 1)
        negotiated = 1 if isinstance(client_ver, int) else 1
        send_result(
            req_id,
            {
                "protocolVersion": negotiated,
                "agentInfo": {
                    "name": "radio-security-agent",
                    "title": f"Radio Security & Snapshot Agent ({self.model})",
                    "version": "1.0.0",
                },
                "agentCapabilities": {
                    "loadSession": False,
                    "promptCapabilities": {
                        "embeddedContext": True,
                        "image": False,
                        "audio": False,
                    },
                },
                "authMethods": [],
            },
        )

    def _handle_session_new(self, req_id: Any, params: dict[str, Any]) -> None:
        session_id = f"sess_{uuid.uuid4().hex[:12]}"
        self.sessions[session_id] = {
            "cwd": params.get("cwd") or str(PROJECT_ROOT),
            "cancelled": False,
            "messages": [{"role": "system", "content": ACP_SYSTEM_PROMPT}],
        }
        send_result(req_id, {"sessionId": session_id})

    def _handle_session_prompt(self, req_id: Any, params: dict[str, Any]) -> None:
        session_id = params.get("sessionId")
        if not session_id or session_id not in self.sessions:
            send_error(req_id, -32602, f"Unknown sessionId: {session_id}")
            return

        session = self.sessions[session_id]
        session["cancelled"] = False
        user_text = extract_prompt_text(params.get("prompt"))
        if not user_text:
            send_session_update(
                session_id,
                {
                    "sessionUpdate": "agent_message_chunk",
                    "content": {"type": "text", "text": "Brak treści zapytania."},
                },
            )
            send_result(req_id, {"stopReason": "end_turn"})
            return

        session["messages"].append({"role": "user", "content": user_text})
        toolbox = SecurityAgentToolbox(
            notes_path=NOTES_PATH,
            snapshots_dir=SNAPSHOTS_DIR,
            default_wait_seconds=12,
        )

        final_text = ""
        max_steps = 8

        for _step in range(max_steps):
            if session.get("cancelled"):
                send_result(req_id, {"stopReason": "cancelled"})
                return

            response = ollama.chat(
                model=self.model,
                messages=session["messages"],
                tools=ALL_ACP_TOOLS,
                options={"temperature": 0.15},
            )
            msg = response.message

            assistant_record: dict[str, Any] = {
                "role": "assistant",
                "content": msg.content or "",
            }
            if msg.tool_calls:
                assistant_record["tool_calls"] = [
                    {
                        "function": {
                            "name": tc.function.name,
                            "arguments": dict(tc.function.arguments or {}),
                        }
                    }
                    for tc in msg.tool_calls
                ]
            session["messages"].append(assistant_record)

            if not msg.tool_calls:
                final_text = (msg.content or "").strip()
                break

            for tc in msg.tool_calls:
                fn_name = tc.function.name
                fn_args = dict(tc.function.arguments or {})
                tool_call_id = f"tc_{uuid.uuid4().hex[:10]}"

                send_session_update(
                    session_id,
                    {
                        "sessionUpdate": "tool_call",
                        "toolCallId": tool_call_id,
                        "title": f"{fn_name}",
                        "kind": "execute",
                        "status": "in_progress",
                        "rawInput": fn_args,
                    },
                )

                tool_output = execute_acp_tool(toolbox, fn_name, fn_args)

                send_session_update(
                    session_id,
                    {
                        "sessionUpdate": "tool_call_update",
                        "toolCallId": tool_call_id,
                        "status": "completed",
                        "rawOutput": tool_output,
                    },
                )

                session["messages"].append(
                    {
                        "role": "tool",
                        "tool_name": fn_name,
                        "content": tool_output,
                    }
                )

        if not final_text:
            final_text = "Operacja zakończona."

        send_session_update(
            session_id,
            {
                "sessionUpdate": "agent_message_chunk",
                "content": {"type": "text", "text": final_text},
            },
        )
        send_result(req_id, {"stopReason": "end_turn"})

    def run_forever(self) -> None:
        log_err(f"Starting Radio ACP server (model={self.model}, project={PROJECT_ROOT})")
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError as exc:
                log_err(f"Invalid JSON on stdin: {exc}")
                send_error(None, -32700, f"Parse error: {exc}")
                continue
            if isinstance(msg, dict):
                self.handle_message(msg)


def main() -> None:
    server = RadioACPServer(model=DEFAULT_MODEL)
    server.run_forever()


if __name__ == "__main__":
    main()
