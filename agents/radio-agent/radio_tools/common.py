"""Wspólne: ścieżki, normalizacja tekstu PL i audyt ("czarna skrzynka") z łańcuchem hashy."""

import functools
import hashlib
import json
import os
import re
import threading
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]  # agents/radio-agent
DATA = Path(os.environ.get("RADIO_DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.environ.get("RADIO_DB", DATA / "radio.db"))
AUDIT_PATH = Path(os.environ.get("AUDIT_LOG", DATA / "audit.jsonl"))
AUDIT_LOCK = threading.RLock()
GENESIS_HASH = "0" * 64

_PL = str.maketrans({"ł": "l", "Ł": "L"})


def norm(text: str) -> str:
    """lowercase + bez ogonków (NFKD nie rozkłada 'ł', stąd translate)."""
    t = unicodedata.normalize("NFKD", text.translate(_PL))
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def tokens(text: str, min_len: int = 2) -> list[str]:
    return [t for t in re.findall(r"[a-z0-9]+", norm(text)) if len(t) >= min_len]


def _last_hash() -> str:
    try:
        with open(AUDIT_PATH, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 4096))
            lines = f.read().splitlines()
    except FileNotFoundError:
        return GENESIS_HASH
    return json.loads(lines[-1])["hash"] if lines else GENESIS_HASH


def audit(server: str, tool: str, args: dict, result, ok: bool = True) -> None:
    """Dopisuje wpis do audit.jsonl; hash zależy od poprzedniego wpisu (wykrywa edycje)."""
    with AUDIT_LOCK:
        AUDIT_PATH.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.time(),
            "server": server,
            "tool": tool,
            "args": args,
            "ok": ok,
            "result": json.dumps(result, ensure_ascii=False, default=str)[:500],
            "prev": _last_hash(),
        }
        entry["hash"] = hashlib.sha256(
            json.dumps(entry, sort_keys=True, ensure_ascii=False).encode()
        ).hexdigest()
        with open(AUDIT_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def audited(server: str):
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                res = fn(*a, **kw)
            except Exception as e:  # noqa: BLE001
                audit(server, fn.__name__, kw or {"args": a}, str(e), ok=False)
                raise
            audit(server, fn.__name__, kw or {"args": a}, res)
            return res

        return wrapper

    return deco


def verify_audit_chain() -> dict:
    prev, n = GENESIS_HASH, 0
    with AUDIT_LOCK:
        try:
            with open(AUDIT_PATH, encoding="utf-8") as f:
                for line in f:
                    try:
                        entry = json.loads(line)
                        digest = entry.pop("hash")
                        expected = hashlib.sha256(
                            json.dumps(
                                entry, sort_keys=True, ensure_ascii=False
                            ).encode()
                        ).hexdigest()
                    except (KeyError, json.JSONDecodeError, TypeError):
                        return {"ok": False, "broken_at": n}
                    if entry.get("prev") != prev or expected != digest:
                        return {"ok": False, "broken_at": n}
                    prev, n = digest, n + 1
        except FileNotFoundError:
            pass
    return {"ok": True, "entries": n}
