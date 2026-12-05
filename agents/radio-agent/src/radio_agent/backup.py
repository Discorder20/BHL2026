"""Kopia zapasowa bazy SQLite: spójna (Connection.backup), sprawdzona i z rotacją.

Wywołuj przez asyncio.to_thread (blokujące IO). Błąd kopii nigdy nie powinien zatrzymać nasłuchu.
"""

import shutil
import sqlite3
import threading
import time
from pathlib import Path

PREFIX = "radio-"
TABLES = ("segments", "digests", "notes", "events", "audit")


_last_ms = 0
_lock = threading.Lock()


def _stamp() -> str:
    """YYYYmmdd-HHMMSS-mmm, ściśle rosnące w procesie: porządek alfabetyczny nazw = chronologiczny (rotacja)."""
    global _last_ms
    with _lock:
        ms = max(int(time.time() * 1000), _last_ms + 1)
        _last_ms = ms
    return (
        time.strftime("%Y%m%d-%H%M%S", time.localtime(ms / 1000)) + f"-{ms % 1000:03d}"
    )


def _counts(path: Path) -> dict:
    c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}
    finally:
        c.close()


def rotate(directory: Path, keep: int) -> int:
    """Zostawia `keep` najnowszych kopii; zwraca liczbę usuniętych."""
    files = sorted(directory.glob(f"{PREFIX}*.db"))
    old = files[: max(0, len(files) - max(1, keep))]
    for f in old:
        f.unlink(missing_ok=True)
    return len(old)


def make_backup(
    src: Path, dest_dir: Path, keep: int = 10, extra_dir: Path | None = None
) -> dict:
    """Spójna kopia `src` do `dest_dir` (+ opcjonalnie drugi katalog). Zwraca opis; ok=False przy niezgodności."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    target = dest_dir / f"{PREFIX}{_stamp()}.db"
    while target.exists():  # np. zegar cofnięty ręcznie
        target = dest_dir / f"{PREFIX}{_stamp()}.db"
    tmp = target.with_suffix(".tmp")
    s = sqlite3.connect(src)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    integrity = sqlite3.connect(tmp)
    try:
        check = integrity.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        integrity.close()
    copied = _counts(tmp)
    tmp.rename(target)  # kopia pojawia się pod docelową nazwą dopiero po sprawdzeniu
    # Licznik źródła może urosnąć w trakcie kopii: kopia ma nie mieć WIĘCEJ niż źródło i musi być spójna.
    now = _counts(src)
    ok = check == "ok" and all(copied[t] <= now[t] for t in TABLES)
    info = {
        "ok": ok,
        "path": str(target),
        "integrity": check,
        "counts": copied,
        "removed": rotate(dest_dir, keep),
    }
    if extra_dir:
        try:
            extra = Path(extra_dir)
            extra.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, extra / target.name)
            info["extra"] = str(extra / target.name)
            rotate(extra, keep)
        except OSError as e:  # nośnik odłączony: kopia lokalna i tak jest
            info["extra_error"] = str(e)
    return info
