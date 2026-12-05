"""Offline baza procedur pierwszej pomocy (RAG bez embeddingów): SQLite FTS5 + ranking bm25.

Zasady:
- odpowiedź ZAWSZE pochodzi z bazy; brak trafienia = jawne "brak procedury w bazie" (nigdy zgadywanie),
- każda procedura ma numer i źródło do cytowania: [procedura #id, FirstAidQA],
- baza jest osobnym plikiem (procedures.db): to dane referencyjne, które można wczytać ponownie
  (scripts/ingest_procedures.py), więc nie powiększają bazy z łańcuchem audytu ani kopii zapasowych,
- wczytanie zbioru wymaga sieci (jednorazowo); samo wyszukiwanie działa w pełni offline.
"""

import csv
import json
import re
import sqlite3
import time
from collections.abc import Iterable
from pathlib import Path

from radio_agent.events import norm

DISCLAIMER = (
    "Procedury pochodzą ze zbioru pomocniczego (syntetyczne Q&A, po angielsku) i nie zastępują służb ratunkowych: "
    "w zagrożeniu życia dzwoń 112."
)
NO_PROCEDURE = "Brak procedury w bazie dla tego zapytania."

SCHEMA = """
CREATE TABLE IF NOT EXISTS procedures (
    id INTEGER PRIMARY KEY, source TEXT NOT NULL, title TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS procedure_sources (
    source TEXT PRIMARY KEY, url TEXT DEFAULT '', license TEXT DEFAULT '', language TEXT DEFAULT '',
    description TEXT DEFAULT '', count INTEGER DEFAULT 0, ingested_at REAL);
"""
FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS procedures_fts USING fts5(
    title, text, content='procedures', content_rowid='id', tokenize='porter unicode61 remove_diacritics 2');
"""

_EN_STOP = {
    "the", "and", "for", "with", "what", "how", "should", "can", "does", "someone", "person", "that", "this",
    "are", "was", "has", "have", "from", "into", "when", "you", "your", "his", "her", "they", "them", "need",
    "help", "do", "if", "is", "to", "of", "in", "on", "a", "an", "it", "be", "or", "my", "i",
}  # fmt: skip

# Kolumny spotykane w zbiorach Q&A (pierwsza pasująca wygrywa).
_TITLE_COLS = ("question", "instruction", "prompt", "title", "query", "input")
_TEXT_COLS = ("answer", "response", "output", "text", "content", "completion")

# Zasiewy zapytań dla typów zdarzeń (po angielsku, bo zbiór jest angielski). Typy bez wpisu (awaria
# infrastruktury, inne) nie dostają automatycznej procedury: operator podaje frazę sam.
TYPE_QUERIES = {
    "pożar": "burns fire smoke inhalation",
    "wypadek": "bleeding fracture injury trauma",
    "zagrożenie chemiczne": "poisoning chemical exposure toxic fumes",
    "powódź": "drowning flood hypothermia",
    "pomoc medyczna": "unconscious cardiac arrest CPR choking",
    "zagrożenie bezpieczeństwa": "blast injury wound bleeding",
    "pogoda": "heat stroke hypothermia frostbite",
}

# Polskie rdzenie (po norm(): bez diakrytyków) -> angielskie odpowiedniki. Domyślnie dopasowanie po prefiksie;
# klucz z "=" na końcu = tylko dokładna forma (tam, gdzie prefiks łapałby inne słowa: "zawalenie budynku", "okolica").
PL_EN = {
    "popar": "burn", "oparz": "burn", "oparen": "burn", "ogien": "fire", "ogni": "fire", "pozar": "fire",
    "dym": "smoke", "zatru": "poisoning", "czad": "carbon monoxide", "krwot": "bleeding", "krwaw": "bleeding",
    "rana=": "wound", "rany=": "wound", "rane=": "wound", "ranie=": "wound", "rann": "wound",
    "zlaman": "fracture", "zlama": "fracture", "uraz": "injury", "wypad": "injury", "utoni": "drowning",
    "tonie=": "drowning", "tona=": "drowning", "powodz": "flood", "wychlodz": "hypothermia", "odmroz": "frostbite",
    "udar": "stroke", "upal": "heat stroke", "zawal=": "heart attack", "zawalu=": "heart attack",
    "reanim": "CPR cardiac arrest", "nieprzytom": "unconscious", "zadlaw": "choking", "duszen": "choking",
    "chemi": "chemical", "wybuch": "blast", "porazen": "electric shock", "prad=": "electric shock",
    "pradem=": "electric shock", "ukaszen": "bite", "uczul": "allergic reaction", "padaczk": "seizure",
    "drgawk": "seizure", "cukrzyc": "diabetes",
}  # fmt: skip


def _pl_en(tok: str) -> str | None:
    for key, en in PL_EN.items():
        if (tok == key[:-1]) if key.endswith("=") else tok.startswith(key):
            return en
    return None


def _fts_query(text: str) -> str:
    """Zamienia swobodny tekst na zapytanie FTS5 (OR po słowach, bez słów pustych i znaków specjalnych)."""
    words = [
        w
        for w in re.findall(r"[a-z0-9]+", norm(text))
        if len(w) >= 3 and w not in _EN_STOP
    ]
    seen, uniq = set(), []
    for w in words:
        if w not in seen:
            seen.add(w)
            uniq.append(w)
    return " OR ".join(f'"{w}"' for w in uniq[:12])


def translate_query(text: str, event_type: str = "", passthrough: bool = True) -> str:
    """Polska fraza/opis zdarzenia -> angielskie zapytanie (słowniczek rdzeni + zasiew z typu zdarzenia).

    Słowa spoza słowniczka zostają bez zmian tylko przy passthrough=True (fraza operatora, który może pisać
    po angielsku); opisy zdarzeń są po polsku, więc tam passthrough=False.
    """
    out: list[str] = [TYPE_QUERIES[event_type]] if event_type in TYPE_QUERIES else []
    translated: list[str] = []
    passthrough_words: list[str] = []
    for raw in re.findall(r"\w+", (text or "").casefold()):
        en = _pl_en(norm(raw))
        if en:
            translated.append(en)
        elif raw.isascii() and raw.isalpha() and raw not in passthrough_words:
            passthrough_words.append(raw)
    # Słowa spoza słowniczka przepuszczamy tylko, gdy nic z tekstu nie zostało przetłumaczone (operator pisze
    # po angielsku); inaczej polskie słowa ("okolicy", "dziecka") byłyby szumem w zapytaniu.
    out += translated or (passthrough_words if passthrough else [])
    return " ".join(out)


def clean(s: object) -> str:
    return " ".join(str(s or "").split())


def normalize_row(raw: dict) -> dict | None:
    """Wiersz zbioru (dowolne nazwy kolumn Q&A) -> {title, text}; None, jeśli brak treści."""
    low = {str(k).strip().lower(): v for k, v in raw.items()}
    title = next((clean(low[c]) for c in _TITLE_COLS if clean(low.get(c))), "")
    text = next(
        (
            clean(low[c])
            for c in _TEXT_COLS
            if clean(low.get(c)) and clean(low.get(c)) != title
        ),
        "",
    )
    if not text:
        return None
    return {"title": title or text[:80], "text": text}


def read_rows(path: Path) -> list[dict]:
    """Czyta CSV / JSON / JSONL (stdlib). Parquet i Hugging Face obsługuje skrypt ingest (opcjonalne zależności)."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    if suffix == ".jsonl":
        with path.open(encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):  # {"data": [...]} / {"train": [...]}
            data = next((v for v in data.values() if isinstance(v, list)), [])
        return list(data)
    raise ValueError(
        f"Nieobsługiwany format pliku: {suffix} (użyj .csv, .json, .jsonl)"
    )


class ProcedureStore:
    """Procedury pierwszej pomocy: wczytywanie (jednorazowo) i wyszukiwanie offline."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._c() as c:
            c.executescript(SCHEMA)
            try:
                c.executescript(FTS_SCHEMA)
                self.fts = True
            except (
                sqlite3.OperationalError
            ):  # SQLite bez FTS5: wyszukiwanie zapasowe (LIKE)
                self.fts = False

    def _c(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path)
        c.row_factory = sqlite3.Row
        return c

    def count(self) -> int:
        with self._c() as c:
            return c.execute("SELECT COUNT(*) FROM procedures").fetchone()[0]

    def sources(self) -> list[dict]:
        with self._c() as c:
            return [
                dict(r)
                for r in c.execute("SELECT * FROM procedure_sources ORDER BY source")
            ]

    def replace_source(
        self,
        source: str,
        rows: Iterable[dict],
        url: str = "",
        license: str = "",
        language: str = "",
        description: str = "",
    ) -> int:
        """Idempotentnie podmienia wszystkie procedury danego źródła (powtórny ingest nie dubluje rekordów)."""
        seen: set[tuple[str, str]] = set()
        clean_rows = []
        for raw in rows:
            r = normalize_row(raw)
            if r and (key := (r["title"], r["text"])) not in seen:
                seen.add(key)
                clean_rows.append(r)
        with self._c() as c:
            c.execute("DELETE FROM procedures WHERE source = ?", (source,))
            c.executemany(
                "INSERT INTO procedures(source, title, text) VALUES (?, ?, ?)",
                [(source, r["title"], r["text"]) for r in clean_rows],
            )
            c.execute(
                "INSERT OR REPLACE INTO procedure_sources(source, url, license, language, description, count, ingested_at)"
                " VALUES (?,?,?,?,?,?,?)",
                (
                    source,
                    url,
                    license,
                    language,
                    description,
                    len(clean_rows),
                    time.time(),
                ),
            )
            if self.fts:
                c.execute(
                    "INSERT INTO procedures_fts(procedures_fts) VALUES('rebuild')"
                )
        return len(clean_rows)

    def get(self, procedure_id: int) -> dict | None:
        with self._c() as c:
            r = c.execute(
                "SELECT * FROM procedures WHERE id = ?", (int(procedure_id),)
            ).fetchone()
        return self._with_citation(dict(r)) if r else None

    def search(self, query: str, limit: int = 3) -> list[dict]:
        """Najlepsze procedury dla zapytania (po angielsku). Pusta lista = brak procedury w bazie."""
        limit = max(1, min(int(limit), 10))
        q = _fts_query(query)
        if not q:
            return []
        with self._c() as c:
            if self.fts:
                rows = c.execute(
                    "SELECT p.id, p.source, p.title, p.text FROM procedures_fts f JOIN procedures p ON p.id = f.rowid"
                    " WHERE procedures_fts MATCH ? ORDER BY bm25(procedures_fts, 4.0, 1.0) LIMIT ?",
                    (q, limit),
                ).fetchall()
            else:
                words = re.findall(r'"([a-z0-9]+)"', q)
                scored = []
                for r in c.execute("SELECT id, source, title, text FROM procedures"):
                    hay = norm(r["title"] + " " + r["text"])
                    score = sum(hay.count(w) for w in words)
                    if score:
                        scored.append((score, dict(r)))
                scored.sort(key=lambda t: -t[0])
                rows = [d for _, d in scored[:limit]]
        return [self._with_citation(dict(r)) for r in rows]

    @staticmethod
    def _with_citation(d: dict) -> dict:
        d["citation"] = f"[procedura #{d['id']}, {d['source']}]"
        return d


def format_procedures(
    results: list[dict], query: str, sources: list[dict] | None = None
) -> str:
    """Tekst dla operatora (komenda /procedura, bez LLM). Oryginał po angielsku, z cytatem źródła."""
    if not results:
        return (
            f"{NO_PROCEDURE} (zapytanie: {query or '—'})\nW zagrożeniu życia dzwoń 112."
        )
    lines = [f"Procedury z bazy (zapytanie: {query}):"]
    for r in results:
        lines.append(f"- {r['citation']} **{r['title']}**\n  {r['text']}")
    if sources:
        lines.append(
            "Źródło: "
            + "; ".join(
                f"{s['source']} ({s['count']} rekordów, licencja: {s['license'] or 'nieustalona'})"
                for s in sources
            )
        )
    lines.append(DISCLAIMER)
    return "\n".join(lines)
