import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("RADIO_DATA_DIR", str(tmp_path))
    import importlib

    import radio_tools.common as common

    importlib.reload(common)
    import radio_tools

    for m in ("crisis_tools", "radio_db", "kb_rag", "blackbox", "files", "graph", "procedures", "ui", "ui.__main__"):
        sys.modules.pop(f"radio_tools.{m}", None)
        if hasattr(radio_tools, m):
            delattr(radio_tools, m)  # inaczej `from radio_tools import m` zwróci stary moduł
    yield tmp_path


def test_fuel_runtime():
    from radio_tools.crisis_tools import fuel_runtime

    r = fuel_runtime(100, 5, 10)
    assert r["godziny"] == 18.0 and r["hh_mm"] == "18h 00min"
    with pytest.raises(ValueError):
        fuel_runtime(10, 0)


def test_water_distance_dedupe():
    from radio_tools.crisis_tools import dedupe_events, distance, water_needs

    assert water_needs(200, 3)["litry"] == 9000.0
    assert water_needs(200, 3, "przetrwanie")["litry"] == 1800.0
    d = distance(52.2297, 21.0122, 50.0647, 19.9450)  # Warszawa-Kraków
    assert 250 < d["km"] < 260
    r = dedupe_events(
        ["Pożar na ulicy Targowej w Pradze, dwie osoby poszkodowane", "pozar ul. Targowa Praga, 2 poszkodowanych", "Brak prądu w Ursusie"]
    )
    assert r["unikalne"] == 2 and r["duplikaty"] == 1


def _seed(path):
    c = sqlite3.connect(path)
    c.executescript(
        "CREATE TABLE segments (id INTEGER PRIMARY KEY, ts REAL, text TEXT);"
        "CREATE TABLE digests (id INTEGER PRIMARY KEY, ts REAL, summary TEXT);"
        "CREATE TABLE notes (id INTEGER PRIMARY KEY, ts REAL, title TEXT, detail TEXT, importance INTEGER, category TEXT);"
    )
    now = time.time()
    c.executemany("INSERT INTO segments(ts,text) VALUES (?,?)", [(now - 60, "Zgłoszenie: Praga, wypadek"), (now - 120, "Pożar w Pradze"), (now - 7200, "Praga stary"), (now - 30, "Ursus bez prądu")])
    c.commit()
    c.close()


def test_radio_db(env):
    _seed(env / "radio.db")
    from radio_tools import radio_db as r

    assert r.db_schema()["notes"] == ["id", "ts", "title", "detail", "importance", "category"]
    assert r.count_reports(["Praga", "Pradze"], 60)["liczba"] == 2
    assert r.sql_select("SELECT COUNT(*) AS n FROM segments")["rows"][0]["n"] == 4
    for bad in ("DELETE FROM segments", "SELECT 1; DROP TABLE notes", "INSERT INTO notes(title) VALUES ('x')", "PRAGMA writable_schema=1", "ATTACH DATABASE 'x.db' AS x"):
        with pytest.raises(ValueError):
            r.sql_select(bad)
    assert r.sql_select("WITH t AS (SELECT 1 AS a) SELECT * FROM t")["rows"] == [{"a": 1}]
    assert r.add_note("Test", "d", 3)["zapisano"]
    with pytest.raises(ValueError):
        r.add_note("x", "d", 9)
    assert r.sql_select("SELECT title FROM notes")["rows"][0]["title"] == "Test"


def test_audit_chain(env):
    from radio_tools import common
    from radio_tools.crisis_tools import fuel_runtime  # noqa: F401
    import radio_tools.crisis_tools as ct

    wrapped = common.audited("t")(ct.fuel_runtime)
    wrapped(litry=10, zuzycie_l_h=2)
    wrapped(litry=20, zuzycie_l_h=2)
    assert common.verify_audit_chain() == {"ok": True, "entries": 2}
    lines = (env / "audit.jsonl").read_text().splitlines()
    e = json.loads(lines[0])
    e["ok"] = False
    lines[0] = json.dumps(e)
    (env / "audit.jsonl").write_text("\n".join(lines) + "\n")
    assert common.verify_audit_chain()["ok"] is False
    (env / "audit.jsonl").write_text('{"hash":"broken"}\n')
    assert common.verify_audit_chain() == {"ok": False, "broken_at": 0}


def test_kb(env, monkeypatch):
    monkeypatch.setenv("KB_DIR", str(Path(__file__).resolve().parents[1] / "radio_tools" / "kb"))
    monkeypatch.setenv("KB_INDEX", str(env / "kb.db"))
    from radio_tools import kb_rag as kb

    r = kb.kb_search("jak wykonać resuscytację dorosłego, tempo uciśnięć")
    assert r["found"] and r["wyniki"][0]["cytat"] == "[pierwsza_pomoc.md#Resuscytacja krążeniowo-oddechowa dorosłego]"
    assert kb.kb_search("jak naprawić silnik rakietowy")["found"] is False
    cit = r["wyniki"][0]["cytat"]
    assert kb.verify_citations(f"Uciskaj 30:2 {cit}")["ok"]
    assert not kb.verify_citations("Uciskaj 30:2")["ok"]
    assert kb.verify_citations("x [nieistnieje.md#nic]")["nieistniejace"] == ["[nieistnieje.md#nic]"]
    assert kb.kb_search("czad w agregacie garaż")["wyniki"][0]["cytat"].startswith("[zasilanie_awaryjne.md#")


def test_get_tools(env, monkeypatch):
    monkeypatch.setenv("KB_DIR", str(Path(__file__).resolve().parents[1] / "radio_tools" / "kb"))
    monkeypatch.setenv("KB_INDEX", str(env / "kb.db"))
    import radio_tools

    tools = {t.name: t for t in radio_tools.get_tools()}
    assert {"fuel_runtime", "sql_select", "kb_search", "verify_citations"} <= set(tools)
    assert not {"add_note", "merge_entities", "restore_backup"} & set(tools)
    assert tools["fuel_runtime"].invoke({"litry": 100, "zuzycie_l_h": 5})["godziny"] == 18.0
    assert "Sphere" in tools["water_needs"].invoke({"osoby": 1, "dni": 1})["zrodlo_normy"]
    assert tools["fuel_runtime"].description.startswith("Ile godzin")


def test_backup_and_audit(env):
    _seed(env / "radio.db")
    from radio_tools import blackbox as bb, common

    bb.BACKUP_DIR = env / "backups"
    common.audit("t", "x", {}, "ok")
    r = bb.backup_snapshot("test")
    assert (env / "backups" / r["plik"]).exists() and len(r["sha256"]) == 64
    c = sqlite3.connect(env / "backups" / r["plik"])
    assert c.execute("SELECT COUNT(*) FROM segments").fetchone()[0] == 4
    assert bb.list_backups()[0]["plik"] == r["plik"]
    assert bb.verify_audit()["ok"] and bb.audit_tail(5)[0]["tool"] == "x"
    with pytest.raises(PermissionError):
        bb.restore_backup(r["plik"])
    sqlite3.connect(env / "radio.db").execute("DELETE FROM segments").connection.commit()
    out = bb.restore_backup(r["plik"], potwierdzam=True)
    assert sqlite3.connect(env / "radio.db").execute("SELECT COUNT(*) FROM segments").fetchone()[0] == 4
    assert out["kopia_poprzedniego_stanu"] != r["plik"]
    with pytest.raises(FileNotFoundError):
        bb.restore_backup("../../etc/passwd", potwierdzam=True)


def test_auto_backup_on_critical_note(env):
    _seed(env / "radio.db")
    from radio_tools import blackbox as bb, radio_db

    bb.BACKUP_DIR = env / "backups"
    bb._last_auto = 0
    radio_db.add_note("Krytyczne", "d", 5)
    assert len(bb.list_backups()) == 1
    radio_db.add_note("Znowu", "d", 5)  # w oknie 5 min — bez nowej kopii
    assert len(bb.list_backups()) == 1


def test_files_sandbox(env, monkeypatch):
    monkeypatch.setenv("KB_DIR", str(Path(__file__).resolve().parents[1] / "radio_tools" / "kb"))
    from radio_tools import files

    assert {f["plik"] for f in files.kb_list_files("pomoc")} == {"pierwsza_pomoc.md"}
    r = files.kb_read_file("pierwsza_pomoc.md", 1, 5)
    assert r["cytat"] == "[pierwsza_pomoc.md:1-5]" and r["tresc"].startswith("1: #")
    for bad in ("../common.py", "/etc/passwd", "../../tests/test_radio_tools.py"):
        with pytest.raises((PermissionError, FileNotFoundError)):
            files.kb_read_file(bad)


def test_graph_merges_duplicates(env):
    from radio_tools import graph as g

    a = g.report_event("ul. Targowa", "pożar", 2, "radio 10:01")
    b = g.report_event("Targowa", "pożar", 5, "radio 10:03")
    c = g.report_event("Targowej", "pożar", 0, "radio 10:04")   # fleksja: łapie podobieństwo znaków
    d = g.report_event("Ursus", "brak prądu", 0)
    assert g.report_event("Praga Południe", "pożar")["nowe"] and g.report_event("Praga Północ", "pożar")["nowe"]  # różne dzielnice nie sklejają się
    assert a["nowe"] and not b["nowe"] and not c["nowe"] and d["nowe"]
    assert c["zgloszen"] == 3 and c["poszkodowani_max"] == 5
    ev = g.get_entity(a["zdarzenie_id"])
    assert {r["rel"] for r in ev["relacje"]} == {"w", "rodzaj"}
    assert len(g.find_entities("targow", "miejsce")) == 1
    x, y = g.upsert_entity("miejsce", "Praga Północ")["id"], g.upsert_entity("miejsce", "Praga Pn.")["id"]
    assert x != y
    g.merge_entities(x, y)
    assert "Praga Pn." in g.get_entity(x)["aliasy"] and len(g.find_entities("praga", "miejsce")) == 2


def test_illustrations(env, monkeypatch, tmp_path):
    import shutil

    kb = tmp_path / "kb"
    shutil.copytree(Path(__file__).resolve().parents[1] / "radio_tools" / "kb", kb)
    (kb / "zepsute.md").write_text("# T\n\n## Wyciek gazu\nZakręć zawór gazu i wywietrz.\n\n![brak pliku](img/nie_ma.svg)\n![ucieczka](../../etc/passwd)\n")
    monkeypatch.setenv("KB_DIR", str(kb))
    monkeypatch.setenv("KB_INDEX", str(env / "kb.db"))
    from radio_tools import files
    from radio_tools import kb_rag as k

    r = k.kb_search("uciskanie klatki piersiowej resuscytacja")["wyniki"][0]
    assert r["cytat"].startswith("[pierwsza_pomoc.md#Resuscytacja") and r["rysunki"][0]["plik"] == "img/cpr_uciskanie.svg"
    assert r["rysunki"][0]["markdown"].startswith(
        "![Układ rąk"
    ) and "(http://127.0.0.1:8765/illustrations/" in r["rysunki"][0]["markdown"]
    assert "[rysunek: Układ rąk" in r["fragment"] and "![" not in r["fragment"]
    assert (kb / r["rysunki"][0]["plik"]).is_file()
    # sekcja bez rysunków / z nieistniejącymi lub niebezpiecznymi — brak pola `rysunki`
    assert "rysunki" not in k.kb_search("wyciek gazu zawór")["wyniki"][0]
    assert {i["plik"] for i in files.kb_list_illustrations("agregat")} == {"img/agregat_na_zewnatrz.svg"}
    g = files.kb_get_illustration("img/pozycja_boczna.svg")
    assert g["mime"] == "image/svg+xml" and g["data_uri"].startswith("data:image/svg+xml;base64,")
    import base64

    assert base64.b64decode(g["base64"]).startswith(b"<svg")
    with pytest.raises((PermissionError, FileNotFoundError)):
        files.kb_get_illustration("../common.py")


def _kb_env(env, monkeypatch):
    monkeypatch.setenv("KB_DIR", str(Path(__file__).resolve().parents[1] / "radio_tools" / "kb"))
    monkeypatch.setenv("KB_INDEX", str(env / "kb.db"))


def test_procedures(env, monkeypatch):
    _kb_env(env, monkeypatch)
    from radio_tools import procedures as pr

    assert {p["id"] for p in pr.list_procedures()} == {"cpr_dorosly", "krwawienie", "pozycja_boczna"}
    assert [p["id"] for p in pr.list_procedures("krwaw")] == ["krwawienie"]
    r = pr.show_procedure("cpr_dorosly")
    assert r["cytat_ok"] and r["cytat"].startswith("[pierwsza_pomoc.md#Resuscytacja") and len(r["kroki"]) == 5
    assert pr.current_step()["krok"] == 1
    assert pr.set_step(3)["tytul"] == "Uciskaj środek klatki" and pr.current_step()["nastepny"].startswith("Rytm")
    assert pr.set_step(99)["krok"] == 5 and pr.current_step()["nastepny"] is None
    with pytest.raises(KeyError):
        pr.show_procedure("nie_ma")


def test_procedure_sources_exist_in_kb(env, monkeypatch):
    """Każda procedura w bazie musi mieć istniejący cytat źródłowy — inaczej UI pokaże 'BRAK W BAZIE'."""
    _kb_env(env, monkeypatch)
    from radio_tools import procedures as pr

    for pid in (p["id"] for p in pr.list_procedures()):
        assert pr.show_procedure(pid)["cytat_ok"], pid


def test_ui_initializes_default_procedure(env, monkeypatch):
    _kb_env(env, monkeypatch)
    monkeypatch.setenv("UI_STATE", str(env / "ui" / "state.json"))
    monkeypatch.setenv("UI_DEFAULT_PROCEDURE", "cpr_dorosly")
    from radio_tools import procedures as pr
    from radio_tools.ui.__main__ import initialize_default_procedure

    initialize_default_procedure()
    assert pr.current_step()["tytul"] == "Sprawdź reakcję i oddech"
    pr.set_step(2)
    initialize_default_procedure()
    assert pr.current_step()["krok"] == 2


def test_ui_server(env, monkeypatch):
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    _kb_env(env, monkeypatch)
    from radio_tools import procedures as pr
    from radio_tools.ui.__main__ import Handler

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}"
    try:
        get = lambda p: urllib.request.urlopen(base + p).read().decode()
        assert json.loads(get("/state.json")) == {}
        assert "Panel operatora" in get("/") and "renderScene" in get("/draw.js")
        image = urllib.request.urlopen(base + "/illustrations/img/cpr_uciskanie.svg")
        assert image.headers.get_content_type() == "image/svg+xml"
        assert image.read().lstrip().startswith(b"<svg")
        pr.show_procedure("krwawienie")
        st = json.loads(get("/state.json"))
        assert st["tytul"] == "Silne krwawienie" and st["cytat_ok"]
        ver = st["wersja"]
        req = urllib.request.Request(base + "/krok", data=json.dumps({"krok": 3}).encode(), method="POST")
        urllib.request.urlopen(req)
        st2 = json.loads(get("/state.json"))
        assert st2["krok"] == 3 and st2["wersja"] == ver  # klik w UI nie resetuje UI
        assert pr.current_step()["krok"] == 3  # agent widzi, na którym kroku jest operator
        with pytest.raises(Exception):
            urllib.request.urlopen(urllib.request.Request(base + "/krok", data=b"{bad", method="POST"))
        with pytest.raises(Exception):
            get("/../common.py")
    finally:
        srv.shutdown()


def test_draw_js_renders_all_scenes():
    import shutil
    import subprocess

    if not shutil.which("node"):
        pytest.skip("brak node")
    root = Path(__file__).resolve().parents[1] / "radio_tools"
    code = f"""
    const D=require({json.dumps(str(root / 'ui' / 'draw.js'))}),fs=require('fs'),dir={json.dumps(str(root / 'kb' / 'procedures'))}+'/';
    let n=0;
    for (const f of fs.readdirSync(dir)) {{ const p=JSON.parse(fs.readFileSync(dir+f));
      p.kroki.forEach(k => {{ k.scena.forEach(e => {{ if(!D.PRIMITIVES.includes(e.t)) throw new Error('nieznany prymityw '+e.t+' w '+p.id); }});
        const svg=D.renderScene(k.scena); if(!svg.startsWith('<svg')||svg.includes('NaN')||svg.includes('undefined')) throw new Error('zły SVG w '+p.id); n++; }}); }}
    console.log(n);"""
    out = subprocess.run(["node", "-e", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert int(out.stdout) == 14
