"""Narzędzia `kb-rag`: offline baza wiedzy z cytatami [plik#sekcja]. SQLite FTS5 (BM25), zero pobieranych modeli.

Ochrona przed halucynacjami:
  1) kb_search zwraca TYLKO fragmenty z bazy + gotowy cytat; brak trafień => found=false (agent ma nie improwizować),
  2) verify_citations odrzuca odpowiedź, w której brakuje cytatów lub cytat nie istnieje w bazie.
"""

import csv
import json
import os
import re
import sqlite3
from pathlib import Path
from urllib.parse import quote

from radio_tools.common import DATA, ROOT, audited, norm, tokens

KB_DIR = Path(os.environ.get("KB_DIR", ROOT / "radio_tools" / "kb"))
INDEX = Path(os.environ.get("KB_INDEX", DATA / "kb.db"))
EXTS = {".md", ".txt", ".csv", ".jsonl"}
IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
IMG_EXT = {".svg", ".png", ".jpg", ".jpeg", ".webp", ".gif"}
_STOP = {"jak", "co", "czy", "jest", "sie", "na", "w", "z", "do", "i", "o", "po", "dla", "mam", "mozna", "co", "robic", "zrobic", "the"}


def _connect() -> sqlite3.Connection:
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(INDEX)
    c.row_factory = sqlite3.Row
    c.executescript(
        """
        CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v TEXT);
        CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, file TEXT, section TEXT, body TEXT, norm TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(norm, content='chunks', content_rowid='id', tokenize='unicode61');
        """
    )
    return c


def _chunks_md(text: str, file: str):
    stack, buf = [], []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            yield file, " > ".join(stack[1:] if len(stack) > 1 else stack) or "(wstęp)", body

    for line in text.splitlines():
        m = re.match(r"^(#{1,4})\s+(.*)", line)
        if m:
            yield from flush()
            buf.clear()
            lvl = len(m.group(1))
            stack[:] = stack[: lvl - 1] + [m.group(2).strip()]
        else:
            buf.append(line)
    yield from flush()


def _chunks_txt(text: str, file: str):
    for i, para in enumerate(p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()):
        yield file, f"akapit {i + 1}", para


def _chunks_rows(rows, file: str):
    for i, r in enumerate(rows):
        q = r.get("question") or r.get("pytanie") or r.get("instruction") or ""
        a = r.get("answer") or r.get("odpowiedz") or r.get("output") or r.get("response") or ""
        body = f"{q}\n{a}".strip() if (q or a) else " | ".join(f"{k}: {v}" for k, v in r.items())
        if body:
            yield file, f"wiersz {i + 1}", body


def _iter_chunks():
    for p in sorted(KB_DIR.rglob("*")):
        if p.suffix.lower() not in EXTS or not p.is_file():
            continue
        rel = p.relative_to(KB_DIR).as_posix()
        text = p.read_text(encoding="utf-8", errors="replace")
        if p.suffix == ".md":
            yield from _chunks_md(text, rel)
        elif p.suffix == ".txt":
            yield from _chunks_txt(text, rel)
        elif p.suffix == ".csv":
            yield from _chunks_rows(csv.DictReader(text.splitlines()), rel)
        else:
            yield from _chunks_rows(
                (json.loads(line) for line in text.splitlines() if line.strip()), rel
            )


def _signature() -> str:
    return json.dumps([(p.relative_to(KB_DIR).as_posix(), p.stat().st_mtime_ns, p.stat().st_size) for p in sorted(KB_DIR.rglob("*")) if p.is_file() and p.suffix.lower() in EXTS])


def _ensure_index(force: bool = False) -> sqlite3.Connection:
    c = _connect()
    sig = _signature()
    row = c.execute("SELECT v FROM meta WHERE k='sig'").fetchone()
    if force or not row or row["v"] != sig:
        c.execute("DELETE FROM chunks")
        c.execute("INSERT INTO fts(fts) VALUES('delete-all')")
        for file, section, body in _iter_chunks():
            n = norm(f"{file} {section} {body}")
            cur = c.execute("INSERT INTO chunks(file, section, body, norm) VALUES (?,?,?,?)", (file, section, body, n))
            c.execute("INSERT INTO fts(rowid, norm) VALUES (?,?)", (cur.lastrowid, n))
        c.execute("INSERT OR REPLACE INTO meta VALUES('sig', ?)", (sig,))
        c.commit()
    return c


def _images(file: str, body: str) -> list[dict]:
    """Rysunki z `![opis](ścieżka)` w sekcji — tylko istniejące pliki wewnątrz KB_DIR (reszta jest pomijana)."""
    root, out = KB_DIR.resolve(), []
    for alt, src in IMG_RE.findall(body):
        p = ((root / file).parent / src).resolve()
        if p.is_file() and p.is_relative_to(root) and p.suffix.lower() in IMG_EXT:
            rel = p.relative_to(root).as_posix()
            base_url = os.environ.get(
                "KB_ILLUSTRATION_URL", "http://127.0.0.1:8765/illustrations"
            ).rstrip("/")
            out.append(
                {
                    "plik": rel,
                    "opis": alt,
                    "markdown": f"![{alt}]({base_url}/{quote(rel, safe='/')})",
                }
            )
    return out


def kb_reindex() -> dict:
    """Wymusza przebudowę indeksu (po dodaniu plików do KB_DIR; zwykle dzieje się automatycznie)."""
    c = _ensure_index(force=True)
    n = c.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    return {"fragmenty": n, "katalog": str(KB_DIR)}


def kb_search(pytanie: str, k: int = 4, min_pokrycie: float = 0.5) -> dict:
    """Szuka w lokalnej bazie wiedzy (procedury, pierwsza pomoc, instrukcje).

    Zwraca fragmenty z polem `cytat` ("[plik#sekcja]"), które MUSISZ przepisać w odpowiedzi.
    Jeśli fragment ma pole `rysunki`, dołącz dokładne pole `markdown` do odpowiedzi czatu; link prowadzi do lokalnego panelu.
    Nie wklejaj base64 ani data URI do odpowiedzi tekstowej. Rysunku nie ma — nie wymyślaj go.
    found=false => w bazie nie ma odpowiedzi; nie podawaj procedury z pamięci modelu.
    min_pokrycie: jaka część istotnych słów pytania musi wystąpić we fragmencie (0..1).
    """
    q = [t for t in tokens(pytanie) if t not in _STOP]
    if not q:
        return {"found": False, "komunikat": "Puste pytanie."}
    c = _ensure_index()
    # prefiksy ~ tolerancja na polską fleksję (pożar/pożaru/pożarze)
    match = " OR ".join(f"{t[:max(4, len(t) - 2)]}*" if len(t) > 5 else t for t in q)
    cand = c.execute("SELECT c.*, bm25(fts) AS s FROM fts JOIN chunks c ON c.id = fts.rowid WHERE fts MATCH ? ORDER BY s LIMIT 30", (match,)).fetchall()

    def covered(t: str, text: str) -> bool:
        stem = t[: max(4, len(t) - 2)] if len(t) > 5 else t
        return stem in text

    scored = []
    for r in cand:
        cov = sum(covered(t, r["norm"]) for t in q) / len(q)
        if cov >= min_pokrycie:
            scored.append((cov, -r["s"], r))
    scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
    if not scored:
        return {"found": False, "komunikat": "Brak w bazie wiedzy. Powiedz operatorowi, że źródła nie ma; nie zgaduj."}
    return {
        "found": True,
        "wyniki": [
            {
                "cytat": f"[{r['file']}#{r['section']}]",
                "pokrycie": round(cov, 2),
                "fragment": IMG_RE.sub(lambda m: f"[rysunek: {m.group(1)}]", r["body"])[:1200],
                **({"rysunki": imgs} if (imgs := _images(r["file"], r["body"])) else {}),
            }
            for cov, _, r in scored[: max(1, min(k, 10))]
        ],
    }


def has_chunk(file: str, section: str) -> bool:
    """Czy cytat [plik#sekcja] istnieje w bazie (używane też przez procedury)."""
    return _ensure_index().execute("SELECT 1 FROM chunks WHERE file=? AND section=?", (file.strip(), section.strip())).fetchone() is not None


def verify_citations(odpowiedz: str) -> dict:
    """Sprawdza, czy odpowiedź zawiera cytaty [plik#sekcja] i czy każdy istnieje w bazie. ok=false => odrzuć/popraw odpowiedź."""
    found = re.findall(r"\[([^\[\]#]+)#([^\[\]]+)\]", odpowiedz)
    if not found:
        return {"ok": False, "powod": "Brak cytatów [plik#sekcja]."}
    c = _ensure_index()
    bad = [f"[{f}#{s}]" for f, s in found if not c.execute("SELECT 1 FROM chunks WHERE file=? AND section=?", (f.strip(), s.strip())).fetchone()]
    return {"ok": not bad, "cytaty": len(found), "nieistniejace": bad}


TOOLS = [kb_search, verify_citations, kb_reindex]
TOOLS = [audited("kb-rag")(_f) for _f in TOOLS]  # audyt każdego wywołania
