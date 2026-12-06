"""Lokalny graf wiedzy (SQLite, ta sama baza co radio.db): encje + relacje, łączenie duplikatów między komunikatami."""

import json
import os
import sqlite3
import time
from difflib import SequenceMatcher
from pathlib import Path

from radio_tools.common import DATA, audited, norm
from radio_tools.crisis_tools import _sig

TYPES = ("miejsce", "zagrożenie", "osoba", "zdarzenie", "zasób")
GRAPH_PATH = Path(os.environ.get("RADIO_GRAPH_DB", DATA / "entities.db"))
SCHEMA = """
CREATE TABLE IF NOT EXISTS entities(id INTEGER PRIMARY KEY, type TEXT, name TEXT, norm TEXT,
    aliases TEXT DEFAULT '[]', attrs TEXT DEFAULT '{}', first_ts REAL, last_ts REAL, mentions INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS links(id INTEGER PRIMARY KEY, src INTEGER, dst INTEGER, rel TEXT, ts REAL, UNIQUE(src,dst,rel));
"""


def _c() -> sqlite3.Connection:
    GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(GRAPH_PATH, timeout=5)
    c.executescript(SCHEMA)
    c.row_factory = sqlite3.Row
    return c


def _word_match(x: str, y: str) -> bool:
    """Ten sam wyraz mimo polskiej fleksji: wspólny prefiks >= max(4, krótszy-2) (Targowa/Targowej, Praga/Pragi)."""
    k = 0
    while k < min(len(x), len(y)) and x[k] == y[k]:
        k += 1
    return x == y or k >= max(4, min(len(x), len(y)) - 2)


def _same(a: str, b: str) -> bool:
    sa, sb = sorted(_sig(a)), sorted(_sig(b))
    if sa and len(sa) == len(sb) and all(_word_match(x, y) for x, y in zip(sa, sb)):
        return True
    if a == b:
        return True
    # literówki tylko dla nazw jednowyrazowych (wielowyrazowe, np. dzielnice, nie mogą się sklejać)
    return len(sa) == 1 == len(sb) and SequenceMatcher(None, a, b).ratio() >= 0.85


def _find_match(c, typ: str, name: str):
    n = norm(name)
    for r in c.execute("SELECT * FROM entities WHERE type=?", (typ,)):
        if _same(n, r["norm"]) or any(_same(n, norm(al)) for al in json.loads(r["aliases"])):
            return r
    return None


def _merge_attrs(old: dict, new: dict) -> dict:
    out = {**old, **{k: v for k, v in new.items() if v not in (None, "")}}
    if isinstance(old.get("poszkodowani"), int) and isinstance(new.get("poszkodowani"), int):
        out["poszkodowani"] = max(old["poszkodowani"], new["poszkodowani"])  # liczba poszkodowanych: wartość maksymalna
    return out


def upsert_entity(typ: str, nazwa: str, atrybuty: dict | None = None) -> dict:
    """Dodaje encję albo ŁĄCZY z istniejącą, jeśli to ta sama (te same słowa bez 'ul.', literówki, znany alias).

    typ: miejsce | zagrożenie | osoba | zdarzenie | zasób. atrybuty: dowolne pola; 'poszkodowani' zachowuje maksimum.
    """
    if typ not in TYPES or not nazwa.strip():
        raise ValueError(f"typ ∈ {TYPES}, nazwa niepusta")
    now = time.time()
    with _c() as c:
        r = _find_match(c, typ, nazwa)
        if r is None:
            cur = c.execute("INSERT INTO entities(type,name,norm,attrs,first_ts,last_ts) VALUES (?,?,?,?,?,?)", (typ, nazwa.strip(), norm(nazwa), json.dumps(atrybuty or {}, ensure_ascii=False), now, now))
            return {"id": cur.lastrowid, "nowa": True, "nazwa": nazwa.strip(), "aliasy": []}
        aliases = json.loads(r["aliases"])
        if norm(nazwa) != r["norm"] and nazwa.strip() not in aliases:
            aliases.append(nazwa.strip())
        attrs = _merge_attrs(json.loads(r["attrs"]), atrybuty or {})
        c.execute("UPDATE entities SET aliases=?, attrs=?, last_ts=?, mentions=mentions+1 WHERE id=?", (json.dumps(aliases, ensure_ascii=False), json.dumps(attrs, ensure_ascii=False), now, r["id"]))
        return {"id": r["id"], "nowa": False, "nazwa": r["name"], "aliasy": aliases, "wzmianek": r["mentions"] + 1}


def link_entities(id_zrodlo: int, id_cel: int, relacja: str) -> dict:
    """Łączy dwie encje relacją (np. 'w', 'rodzaj', 'dotyczy'). Powtórzenie tej samej relacji jest ignorowane."""
    with _c() as c:
        c.execute("INSERT OR IGNORE INTO links(src,dst,rel,ts) VALUES (?,?,?,?)", (id_zrodlo, id_cel, relacja, time.time()))
    return {"ok": True}


def report_event(miejsce: str, zagrozenie: str, poszkodowani: int = 0, zrodlo: str = "") -> dict:
    """Rejestruje zgłoszenie: scala miejsce, zagrożenie i samo zdarzenie z wcześniejszymi (dedup między komunikatami).

    Zwraca `zgloszen` = ile komunikatów dotyczy tego samego zdarzenia oraz maksymalną liczbę poszkodowanych.
    """
    pl = upsert_entity("miejsce", miejsce)
    hz = upsert_entity("zagrożenie", zagrozenie)
    ev = upsert_entity("zdarzenie", f"{hz['nazwa']} — {pl['nazwa']}", {"poszkodowani": int(poszkodowani), "zrodlo": zrodlo})
    link_entities(ev["id"], pl["id"], "w")
    link_entities(ev["id"], hz["id"], "rodzaj")
    e = get_entity(ev["id"])
    return {"zdarzenie_id": ev["id"], "nowe": ev["nowa"], "zgloszen": e["wzmianek"], "poszkodowani_max": e["atrybuty"].get("poszkodowani", 0), "miejsce": pl["nazwa"], "zagrozenie": hz["nazwa"]}


def find_entities(zapytanie: str = "", typ: str = "", limit: int = 20) -> list[dict]:
    """Szuka encji po fragmencie nazwy/aliasu (bez ogonków). Puste zapytanie = najnowsze."""
    q = norm(zapytanie)
    with _c() as c:
        rows = c.execute("SELECT * FROM entities WHERE (?='' OR type=?) ORDER BY last_ts DESC", (typ, typ)).fetchall()
    out = [r for r in rows if not q or q in r["norm"] or any(q in norm(a) for a in json.loads(r["aliases"]))]
    return [{"id": r["id"], "typ": r["type"], "nazwa": r["name"], "aliasy": json.loads(r["aliases"]), "wzmianek": r["mentions"], "atrybuty": json.loads(r["attrs"])} for r in out[: max(1, min(limit, 100))]]


def get_entity(id: int) -> dict:
    """Encja z atrybutami i relacjami (kto/co jest z nią powiązane)."""
    with _c() as c:
        r = c.execute("SELECT * FROM entities WHERE id=?", (id,)).fetchone()
        if r is None:
            raise KeyError(f"brak encji {id}")
        rel = c.execute(
            "SELECT l.rel, l.dst AS other, 'out' AS dir, e.type, e.name FROM links l JOIN entities e ON e.id=l.dst WHERE l.src=? "
            "UNION ALL SELECT l.rel, l.src, 'in', e.type, e.name FROM links l JOIN entities e ON e.id=l.src WHERE l.dst=?",
            (id, id),
        ).fetchall()
    return {"id": r["id"], "typ": r["type"], "nazwa": r["name"], "aliasy": json.loads(r["aliases"]), "atrybuty": json.loads(r["attrs"]), "wzmianek": r["mentions"], "relacje": [dict(x) for x in rel]}


def merge_entities(id_zostaje: int, id_znika: int) -> dict:
    """Ręczne scalenie dwóch encji tego samego typu (gdy automat ich nie połączył). Relacje i aliasy przechodzą na id_zostaje."""
    with _c() as c:
        a = c.execute("SELECT * FROM entities WHERE id=?", (id_zostaje,)).fetchone()
        b = c.execute("SELECT * FROM entities WHERE id=?", (id_znika,)).fetchone()
        if not a or not b or a["type"] != b["type"] or id_zostaje == id_znika:
            raise ValueError("Podaj dwie różne encje tego samego typu.")
        aliases = sorted(set(json.loads(a["aliases"]) + json.loads(b["aliases"]) + [b["name"]]) - {a["name"]})
        attrs = _merge_attrs(json.loads(a["attrs"]), json.loads(b["attrs"]))
        c.execute("UPDATE entities SET aliases=?, attrs=?, mentions=?, last_ts=? WHERE id=?", (json.dumps(aliases, ensure_ascii=False), json.dumps(attrs, ensure_ascii=False), a["mentions"] + b["mentions"], max(a["last_ts"], b["last_ts"]), id_zostaje))
        c.execute("UPDATE OR IGNORE links SET src=? WHERE src=?", (id_zostaje, id_znika))
        c.execute("UPDATE OR IGNORE links SET dst=? WHERE dst=?", (id_zostaje, id_znika))
        c.execute("DELETE FROM links WHERE src=? OR dst=?", (id_znika, id_znika))
        c.execute("DELETE FROM entities WHERE id=?", (id_znika,))
    return {"zostala": id_zostaje, "aliasy": aliases}


TOOLS = [report_event, upsert_entity, link_entities, find_entities, get_entity, merge_entities]
TOOLS = [audited("graph")(_f) for _f in TOOLS]  # audyt każdego wywołania
