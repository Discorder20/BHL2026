"""Narzędzia "Czarnej Skrzynki": wgląd w dziennik audytowy + wersjonowane kopie zapasowe radio.db.

Samo logowanie wywołań robi `common.audited` (JSONL z łańcuchem hashy SHA-256) — tu są narzędzia operatorskie.
"""

import hashlib
import json
import shutil
import sqlite3
import time
from datetime import datetime
from pathlib import Path

from radio_tools.common import (
    AUDIT_LOCK,
    AUDIT_PATH,
    DATA,
    DB_PATH,
    audited,
    verify_audit_chain,
)

BACKUP_DIR = DATA / "radio_tools_backups"
KEEP = 20  # ile ostatnich kopii trzymać
_last_auto = 0.0


def _dir() -> Path:
    d = Path(BACKUP_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def audit_tail(n: int = 20) -> list[dict]:
    """Ostatnie n wpisów dziennika audytowego (decyzje, wywołania narzędzi, argumenty, wynik; najnowsze na końcu)."""
    with AUDIT_LOCK:
        try:
            lines = Path(AUDIT_PATH).read_text(encoding="utf-8").splitlines()[
                -max(1, min(n, 200)) :
            ]
        except FileNotFoundError:
            return []
    return [{k: e[k] for k in ("ts", "server", "tool", "args", "ok", "result")} for e in map(json.loads, lines)]


def verify_audit() -> dict:
    """Sprawdza integralność łańcucha hashy dziennika. ok=false + broken_at => log został zmodyfikowany."""
    return verify_audit_chain()


def backup_snapshot(powod: str = "ręczna") -> dict:
    """Spójna kopia radio.db (SQLite backup API, bezpieczna przy trwającym zapisie) + kopia audit.jsonl; wersjonowana znacznikiem czasu.

    Trzyma ostatnie 20 kopii. powod: np. 'przed zmianą', 'cykliczna'.
    """
    if not Path(DB_PATH).exists():
        raise FileNotFoundError("Brak radio.db — nie ma czego kopiować.")
    d = _dir()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    name, i = f"radio-{stamp}.db", 1
    while (d / name).exists():
        name, i = f"radio-{stamp}-{i}.db", i + 1
    dst = d / name
    src = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    out = sqlite3.connect(dst)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    if Path(AUDIT_PATH).exists():
        shutil.copy2(AUDIT_PATH, d / name.replace(".db", ".audit.jsonl"))
    (d / name.replace(".db", ".meta.json")).write_text(json.dumps({"powod": powod, "sha256": _sha(dst), "ts": time.time()}))
    for old in sorted(d.glob("radio-*.db"))[:-KEEP]:
        for ext in (".db", ".audit.jsonl", ".meta.json"):
            (d / old.name.replace(".db", ext)).unlink(missing_ok=True)
    return {"plik": name, "rozmiar_b": dst.stat().st_size, "sha256": _sha(dst), "powod": powod}


def maybe_backup(powod: str, min_interval_s: int = 300) -> dict | None:
    """Kopia 'przed krytyczną zmianą', ale nie częściej niż co min_interval_s (nie zasypuje dysku)."""
    global _last_auto
    if time.time() - _last_auto < min_interval_s or not Path(DB_PATH).exists():
        return None
    _last_auto = time.time()
    return backup_snapshot(powod)


def list_backups() -> list[dict]:
    """Dostępne kopie zapasowe (najnowsze pierwsze), z sumą kontrolną i powodem."""
    out = []
    for p in sorted(_dir().glob("radio-*.db"), reverse=True):
        meta = p.with_suffix("").with_suffix(".meta.json")
        m = json.loads(meta.read_text()) if meta.exists() else {}
        out.append({"plik": p.name, "rozmiar_b": p.stat().st_size, "powod": m.get("powod", ""), "sha256": m.get("sha256", "")})
    return out


def restore_backup(plik: str, potwierdzam: bool = False) -> dict:
    """Przywraca radio.db z kopii. WYMAGA potwierdzam=true od operatora; przed nadpisaniem robi kopię 'przed przywróceniem'."""
    if not potwierdzam:
        raise PermissionError("Przywracanie nadpisuje bazę. Zapytaj operatora i wywołaj ponownie z potwierdzam=true.")
    src = _dir() / Path(plik).name  # bez ścieżek względnych
    if not src.exists():
        raise FileNotFoundError(plik)
    meta = src.with_suffix("").with_suffix(".meta.json")
    if meta.exists() and json.loads(meta.read_text()).get("sha256") != _sha(src):
        raise ValueError("Suma kontrolna kopii się nie zgadza — kopia uszkodzona.")
    pre = backup_snapshot("przed przywróceniem")
    shutil.copy2(src, DB_PATH)
    return {"przywrocono": src.name, "kopia_poprzedniego_stanu": pre["plik"]}


TOOLS = [audit_tail, verify_audit, backup_snapshot, list_backups, restore_backup]
TOOLS = [audited("blackbox")(_f) for _f in TOOLS]  # audyt każdego wywołania
