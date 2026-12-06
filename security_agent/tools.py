from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlparse

import httpx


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


SNAPSHOT_TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "capture_webpage_snapshot",
            "description": (
                "Ładuje stronę internetową pod podanym adresem URL, czeka 10-15 sekund "
                "na pełne wyrenderowanie HTML, CSS i zasobów, a następnie zapisuje "
                "kompletny snapshot offline (HTML + CSS) w folderze snapshots."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Pełny adres URL strony do zapisania (np. https://example.com).",
                    },
                    "wait_seconds": {
                        "type": "integer",
                        "description": "Czas oczekiwania po załadowaniu strony w sekundach (zalecane 10-15).",
                    },
                },
                "required": ["url"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_saved_snapshots",
            "description": "Zwraca listę już zapisanych snapshotów offline w folderze snapshots.",
            "parameters": {
                "type": "object",
                "properties": {},
                "required": [],
            },
        },
    },
]


def _slugify_url(url: str) -> str:
    parsed = urlparse(url)
    host = (parsed.netloc or "strona").replace("www.", "")
    path_part = parsed.path.strip("/").replace("/", "_")
    raw = f"{host}_{path_part}" if path_part else host
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw).strip("-_")
    return (slug[:60] or "strona").lower()


def _find_local_browser() -> str | None:
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path_str in candidates:
        if Path(path_str).exists():
            return path_str
    for cmd in ("msedge", "chrome", "chromium", "google-chrome"):
        found = shutil.which(cmd)
        if found:
            return found
    return None


def _inline_external_stylesheets(html: str, base_url: str, timeout: float = 12.0) -> str:
    """Fallback CSS inliner when capturing via headless CLI without Electron savePage."""
    link_pattern = re.compile(
        r"<link\b[^>]*rel=[\"']?stylesheet[\"']?[^>]*>", re.IGNORECASE
    )
    href_pattern = re.compile(r"href=[\"']([^\"']+)[\"']", re.IGNORECASE)

    def replace_link(match: re.Match[str]) -> str:
        tag = match.group(0)
        href_m = href_pattern.search(tag)
        if not href_m:
            return tag
        css_url = urljoin(base_url, href_m.group(1))
        try:
            resp = httpx.get(
                css_url,
                timeout=timeout,
                follow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            )
            if resp.status_code == 200 and resp.text:
                return f"<style data-inlined-from=\"{css_url}\">\n{resp.text}\n</style>"
        except Exception:
            pass
        return tag

    return link_pattern.sub(replace_link, html)


class SecurityAgentToolbox:
    """Executes tool calls made by the Ollama security & snapshot agent."""

    def __init__(
        self,
        notes_path: Path,
        snapshots_dir: Path | None = None,
        bridge_url: str | None = None,
        bridge_token: str | None = None,
        default_wait_seconds: int = 12,
    ) -> None:
        self.notes_path = notes_path
        self.snapshots_dir = snapshots_dir or (notes_path.parent / "snapshots")
        self.bridge_url = bridge_url
        self.bridge_token = bridge_token
        self.default_wait_seconds = max(10, min(15, int(default_wait_seconds)))

        self.note_added: bool = False
        self.added_entries: list[dict[str, str]] = []
        self.bt_results: list[dict[str, Any]] = []
        self.captured_snapshots: list[dict[str, Any]] = []
        self.failed_snapshots: list[dict[str, Any]] = []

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
        if name == "capture_webpage_snapshot":
            raw_wait = args.get("wait_seconds", self.default_wait_seconds)
            try:
                wait_sec = max(10, min(15, int(raw_wait)))
            except Exception:
                wait_sec = self.default_wait_seconds
            return self._capture_webpage_snapshot(
                url=str(args.get("url", "")).strip(),
                wait_seconds=wait_sec,
            )
        if name == "list_saved_snapshots":
            return self._list_saved_snapshots()
        return f"Błąd: nieznane narzędzie '{name}'."

    def _get_current_time(self) -> str:
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    def _read_notes(self) -> str:
        if not self.notes_path.exists():
            return "Plik notatki.txt jeszcze nie istnieje (brak wcześniejszych wpisów)."
        content = self.notes_path.read_text(encoding="utf-8").strip()
        if not content:
            return "Plik notatki.txt jest pusty."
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

        # Immediately send offline Bluetooth push notification to Android phone
        bt_msg = ""
        try:
            from bluetooth_bridge import send_bluetooth_alert

            bt_res = send_bluetooth_alert(
                severity=severity,
                category=category,
                summary=summary,
                quote=quote,
                timestamp=timestamp,
            )
            self.bt_results.append(bt_res)
            if bt_res and bt_res.get("message"):
                bt_msg = f" Bluetooth Android: {bt_res['message']}"
        except Exception as exc:
            bt_msg = f" Bluetooth Android (błąd): {exc}"

        return (
            f"Zapisano wpis bezpieczeństwa w {self.notes_path.name} "
            f"(czas: {timestamp}, poziom: {severity}, kategoria: {category}).{bt_msg}"
        )

    def _list_saved_snapshots(self) -> str:
        if not self.snapshots_dir.exists():
            return "Folder snapshots jest pusty (brak zapisanych stron)."
        entries: list[str] = []
        for meta_file in sorted(self.snapshots_dir.glob("*/meta.json"), reverse=True):
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                entries.append(
                    f"- {meta.get('capturedAt', '?')} | {meta.get('title') or meta.get('url')} -> {meta.get('htmlPath')}"
                )
            except Exception:
                continue
        if not entries:
            return "Brak zapisanych snapshotów offline."
        return "\n".join(entries[:25])

    def _capture_webpage_snapshot(self, url: str, wait_seconds: int) -> str:
        if not url:
            return "Błąd: podano pusty adres URL."
        if not re.match(r"^https?://", url, re.IGNORECASE):
            url = "https://" + url

        # Preferred path: delegate to Electron's Chromium BrowserWindow (HTMLComplete + full JS/CSS rendering)
        if self.bridge_url:
            try:
                headers = {"Content-Type": "application/json"}
                if self.bridge_token:
                    headers["X-Radio-Token"] = self.bridge_token
                resp = httpx.post(
                    self.bridge_url,
                    json={"url": url, "waitSeconds": wait_seconds},
                    headers=headers,
                    timeout=wait_seconds + 75,
                )
                data = resp.json()
                if data.get("ok") and data.get("snapshot"):
                    snap = data["snapshot"]
                    self.captured_snapshots.append(snap)
                    return (
                        f"Zapisano kompletny snapshot offline (HTML+CSS) strony {url} "
                        f"po {wait_seconds}s ładowania. Tytuł: \"{snap.get('title') or url}\". "
                        f"Plik: {snap.get('htmlPath')}"
                    )
                err_msg = data.get("error") or f"HTTP {resp.status_code}"
                self.failed_snapshots.append({"url": url, "error": err_msg})
                return f"Błąd zapisu snapshotu dla {url}: {err_msg}"
            except Exception as exc:
                self.failed_snapshots.append({"url": url, "error": str(exc)})
                return f"Błąd połączenia z silnikiem snapshotów dla {url}: {exc}"

        # Standalone CLI fallback (headless Edge/Chrome --dump-dom + inlined CSS)
        return self._capture_snapshot_standalone(url, wait_seconds)

    def _capture_snapshot_standalone(self, url: str, wait_seconds: int) -> str:
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        folder_name = f"{stamp}_{_slugify_url(url)}"
        target_dir = self.snapshots_dir / folder_name
        target_dir.mkdir(parents=True, exist_ok=True)
        html_path = target_dir / "snapshot.html"

        try:
            browser = _find_local_browser()
            html_text = ""
            if browser:
                cmd = [
                    browser,
                    "--headless=new",
                    "--disable-gpu",
                    f"--virtual-time-budget={wait_seconds * 1000}",
                    "--dump-dom",
                    url,
                ]
                proc = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=wait_seconds + 45,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    html_text = proc.stdout

            if not html_text:
                resp = httpx.get(
                    url,
                    timeout=25.0,
                    follow_redirects=True,
                    headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
                )
                resp.raise_for_status()
                html_text = resp.text

            inlined_html = _inline_external_stylesheets(html_text, url)
            if "<base " not in inlined_html.lower():
                inlined_html = re.sub(
                    r"(<head\b[^>]*>)",
                    rf'\1\n<base href="{url}">',
                    inlined_html,
                    count=1,
                    flags=re.IGNORECASE,
                )
            html_path.write_text(inlined_html, encoding="utf-8")

            title_m = re.search(r"<title[^>]*>(.*?)</title>", inlined_html, re.IGNORECASE | re.DOTALL)
            title = re.sub(r"\s+", " ", title_m.group(1)).strip() if title_m else url

            snap_meta = {
                "id": folder_name,
                "url": url,
                "finalUrl": url,
                "title": title,
                "capturedAt": self._get_current_time(),
                "waitSeconds": wait_seconds,
                "htmlPath": str(html_path),
                "folderPath": str(target_dir),
            }
            (target_dir / "meta.json").write_text(
                json.dumps(snap_meta, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            self.captured_snapshots.append(snap_meta)
            return (
                f"Zapisano snapshot offline (HTML+CSS) strony {url} po {wait_seconds}s. "
                f"Plik: {html_path}"
            )
        except Exception as exc:
            self.failed_snapshots.append({"url": url, "error": str(exc)})
            return f"Nie udało się zapisać snapshotu dla {url}: {exc}"
