"""Tylko-do-odczytu dostęp do plików z procedurami (sandbox w KB_DIR, bez wychodzenia poza katalog)."""

import base64
import os
from pathlib import Path

from radio_tools.common import ROOT, audited, norm

MAX_BYTES = 20_000
MAX_IMG = 1_500_000
MIME = {".svg": "image/svg+xml", ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".gif": "image/gif"}


def _kb() -> Path:
    return Path(os.environ.get("KB_DIR", ROOT / "radio_tools" / "kb")).resolve()


def _safe(rel: str) -> Path:
    p = (_kb() / rel).resolve()
    if not p.is_relative_to(_kb()):
        raise PermissionError("Ścieżka poza katalogiem procedur.")
    return p


def kb_list_files(wzorzec: str = "") -> list[dict]:
    """Lista plików z procedurami (ścieżka względna, rozmiar). wzorzec: fragment nazwy (bez ogonków, bez wielkości liter)."""
    base = _kb()
    w = norm(wzorzec)
    return [
        {"plik": p.relative_to(base).as_posix(), "rozmiar_b": p.stat().st_size}
        for p in sorted(base.rglob("*"))
        if p.is_file() and w in norm(p.relative_to(base).as_posix())
    ]


def kb_read_file(plik: str, od_linii: int = 1, do_linii: int = 200) -> dict:
    """Czyta plik z procedurami (tylko odczyt), z numerami linii do cytowania: [plik:linie]. Max ~20 KB na wywołanie."""
    p = _safe(plik)
    if not p.is_file():
        raise FileNotFoundError(plik)
    lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
    od, do = max(1, od_linii), min(len(lines), max(od_linii, do_linii))
    text = "\n".join(f"{i}: {lines[i - 1]}" for i in range(od, do + 1))
    return {"plik": plik, "linie": f"{od}-{do}", "z_linii": len(lines), "tresc": text[:MAX_BYTES], "obcieto": len(text) > MAX_BYTES, "cytat": f"[{plik}:{od}-{do}]"}



def kb_list_illustrations(wzorzec: str = "") -> list[dict]:
    """Lista rysunków (instrukcji rysunkowych) dostępnych w bazie: SVG/PNG/JPG/WEBP/GIF. wzorzec: fragment nazwy."""
    base, w = _kb(), norm(wzorzec)
    return [
        {"plik": p.relative_to(base).as_posix(), "rozmiar_b": p.stat().st_size}
        for p in sorted(base.rglob("*"))
        if p.is_file() and p.suffix.lower() in MIME and w in norm(p.relative_to(base).as_posix())
    ]


def kb_get_illustration(plik: str) -> dict:
    """Zwraca base64 dla klienta obsługującego natywne obrazy; w czacie tekstowym użyj kb_search i jego linku markdown."""
    data, mime = read_illustration(plik)
    b64 = base64.b64encode(data).decode()
    return {
        "plik": plik,
        "mime": mime,
        "rozmiar_b": len(data),
        "base64": b64,
        "data_uri": f"data:{mime};base64,{b64}",
    }


def read_illustration(plik: str) -> tuple[bytes, str]:
    """Odczytuje bezpieczny plik ilustracji do lokalnego panelu UI."""
    p = _safe(plik)
    if p.suffix.lower() not in MIME or not p.is_file():
        raise FileNotFoundError(plik)
    if p.stat().st_size > MAX_IMG:
        raise ValueError("Rysunek za duży (max 1,5 MB).")
    return p.read_bytes(), MIME[p.suffix.lower()]


TOOLS = [kb_list_files, kb_read_file, kb_list_illustrations, kb_get_illustration]
TOOLS = [audited("files")(_f) for _f in TOOLS]  # audyt każdego wywołania
