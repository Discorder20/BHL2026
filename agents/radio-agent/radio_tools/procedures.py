"""Procedury krok po kroku z rysunkami rysowanymi przez UI (scena = lista prymitywów, patrz ui/draw.js).

Treść i sceny pochodzą z zatwierdzonej bazy (`kb/procedures/*.json`), a nie z modelu — agent tylko wybiera procedurę
i steruje krokiem. Każda procedura wskazuje cytat `zrodlo` ([plik#sekcja]) i jest weryfikowana względem bazy wiedzy.
"""

import json
import os
import time
from pathlib import Path

from radio_tools import kb_rag
from radio_tools.common import DATA, ROOT, audited, norm

UI_URL = os.environ.get("UI_URL", "http://127.0.0.1:8765")


def _dir() -> Path:
    return Path(os.environ.get("KB_DIR", ROOT / "radio_tools" / "kb")) / "procedures"


def _state_path() -> Path:
    p = Path(os.environ.get("UI_STATE", DATA / "ui" / "state.json"))
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load() -> dict[str, dict]:
    out = {}
    for f in sorted(_dir().glob("*.json")):
        p = json.loads(f.read_text(encoding="utf-8"))
        out[p["id"]] = p
    return out


def _cite_ok(zrodlo: str) -> bool:
    file, _, section = zrodlo.partition("#")
    return kb_rag.has_chunk(file, section)


def _read_state() -> dict:
    try:
        return json.loads(_state_path().read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _write_state(st: dict) -> None:
    st["wersja"] = time.time()
    tmp = _state_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    tmp.replace(_state_path())  # atomowo — UI nigdy nie czyta połowy pliku


def _step_view(st: dict) -> dict:
    n = st["krok"]
    k = st["kroki"][n - 1]
    return {"procedura": st["tytul"], "krok": n, "z": len(st["kroki"]), "tytul": k["tytul"], "tekst": k["tekst"], "nastepny": st["kroki"][n]["tytul"] if n < len(st["kroki"]) else None, "cytat": f"[{st['zrodlo']}]"}


def list_procedures(wzorzec: str = "") -> list[dict]:
    """Procedury z rysunkowymi krokami dostępne w bazie (id, tytuł, liczba kroków). wzorzec: fragment tytułu/id."""
    w = norm(wzorzec)
    return [{"id": p["id"], "tytul": p["tytul"], "kroki": len(p["kroki"])} for p in _load().values() if w in norm(p["id"] + " " + p["tytul"])]


def show_procedure(id: str, krok: int = 1) -> dict:
    """Pokazuje procedurę w panelu UI, który RYSUJE kolejne kroki (ikony, strzałki, rytm). Zwraca też tekst kroków do odpowiedzi w czacie.

    Procedury są z zatwierdzonej bazy; w odpowiedzi podaj pole `cytat`. Jeśli `cytat_ok` jest false — nie polegaj na procedurze.
    """
    procs = _load()
    if id not in procs:
        raise KeyError(f"Nie ma procedury '{id}'. Dostępne: {', '.join(procs) or '(brak)'}")
    p = procs[id]
    krok = max(1, min(krok, len(p["kroki"])))
    ok = _cite_ok(p["zrodlo"])
    _write_state({"id": id, "tytul": p["tytul"], "zrodlo": p["zrodlo"], "cytat_ok": ok, "krok": krok, "kroki": p["kroki"]})
    return {
        "ui": UI_URL,
        "cytat": f"[{p['zrodlo']}]",
        "cytat_ok": ok,
        "kroki": [f"{i}. {k['tytul']} — {k['tekst']}" for i, k in enumerate(p["kroki"], 1)],
        "aktualny_krok": krok,
    }


def set_step(krok: int) -> dict:
    """Przełącza panel UI na wskazany krok bieżącej procedury (np. 'dalej' = bieżący+1) i zwraca jego opis."""
    st = _read_state()
    if not st.get("kroki"):
        raise ValueError("Najpierw wywołaj show_procedure.")
    st["krok"] = max(1, min(int(krok), len(st["kroki"])))
    _write_state(st)
    return _step_view(st)


def current_step() -> dict:
    """Na którym kroku jest teraz operator (UI zapisuje kliknięcia ←/→) — do odpowiedzi 'co dalej?'."""
    st = _read_state()
    if not st.get("kroki"):
        raise ValueError("Żadna procedura nie jest teraz pokazana.")
    return _step_view(st)


TOOLS = [list_procedures, show_procedure, set_step, current_step]
TOOLS = [audited("procedures")(_f) for _f in TOOLS]
