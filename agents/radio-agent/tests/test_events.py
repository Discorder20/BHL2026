"""Deduplikacja zdarzeń i dziennik audytowy (czysty Python + SQLite, bez sieci i LLM)."""

import sqlite3
import time

from radio_agent.events import (
    clean_segment_ids,
    locate_segments,
    locations_similar,
    normalize_type,
    verify_evidence,
)
from radio_agent.store import Store


def ev(**kw):
    base = {
        "event_type": "pożar",
        "location": "Marszałkowska 10",
        "casualties": None,
        "urgency": 3,
        "description": "Pożar w budynku",
        "evidence": "pożar na Marszałkowskiej",
    }
    return {**base, **kw}


def test_normalize_type_maps_free_text_to_known_types():
    assert normalize_type("Pożar") == "pożar"
    assert normalize_type("pozar w budynku") == "pożar"
    assert normalize_type("coś zupełnie innego") == "inne"
    assert normalize_type("") == "inne"


def test_locations_similar_handles_polish_inflection_and_house_numbers():
    assert locations_similar("ul. Marszałkowska 10", "Marszałkowskiej 10")
    assert not locations_similar("Marszałkowska 10", "Marszałkowska 12")
    assert not locations_similar("Marszałkowska 10", "Puławska 10")
    assert not locations_similar("", "Marszałkowska")


def test_verify_evidence_tolerates_stt_noise_but_rejects_invented_quotes():
    transcript = "[12:01] uwaga pożar na ulicy Marszałkowskiej, dwie osoby poszkodowane"
    assert verify_evidence("pożar na ulicy Marszałkowskiej", transcript)
    assert verify_evidence(
        "pożar na ulicy Marszałkowskiej dwie osoby ranne", transcript
    )  # 5/6 słów
    assert not verify_evidence("wybuch gazu w centrum handlowym", transcript)
    assert not verify_evidence("", transcript)


def test_upsert_event_deduplicates_and_counts(tmp_path):
    s = Store(tmp_path / "e.db")
    id1, new1 = s.upsert_event(ev(verified=True))
    id2, new2 = s.upsert_event(
        ev(
            location="Marszałkowskiej 10",
            casualties=2,
            urgency=5,
            description="Ranni",
            verified=False,
        )
    )
    assert (new1, new2) == (True, False) and id1 == id2
    [e] = s.recent_events()
    assert e["count"] == 2 and e["urgency"] == 5 and e["casualties"] == 2
    assert e["description"] == "Ranni"  # wyższa pilność nadpisuje opis
    assert e["verified"] == 1  # raz potwierdzone zostaje potwierdzone
    assert len(s.event_reports(id1)) == 2


def test_upsert_event_keeps_different_place_type_and_old_events_separate(tmp_path):
    s = Store(tmp_path / "e.db")
    a, _ = s.upsert_event(ev())
    b, nb = s.upsert_event(ev(location="Puławska 5"))
    c, nc = s.upsert_event(ev(event_type="wypadek"))
    old, _ = s.upsert_event(ev(location="Okęcie 1"), ts=time.time() - 7 * 3600)
    again, n_again = s.upsert_event(
        ev(location="Okęcie 1")
    )  # poza oknem 6 h -> nowe zdarzenie
    assert nb and nc and n_again and len({a, b, c, old, again}) == 5


def test_event_without_location_dedups_by_description(tmp_path):
    s = Store(tmp_path / "e.db")
    a, _ = s.upsert_event(
        ev(location="", description="Awaria zasilania w całym mieście")
    )
    b, nb = s.upsert_event(
        ev(
            location="",
            event_type="pożar",
            description="Awaria zasilania w całym mieście!",
        )
    )
    assert a == b and not nb


def test_audit_chain_verifies_and_detects_tampering(tmp_path):
    s = Store(tmp_path / "a.db")
    for i in range(5):
        s.add_audit(
            "summarize", f"wejście {i}", "model-x", {"k": i}, f"decyzja {i}", 12
        )
    ok, n, bad = s.verify_audit()
    assert ok and n == 5 and bad is None
    assert s.recent_audit(2)[-1]["decision"] == "decyzja 4"

    with sqlite3.connect(s.path) as c:  # ktoś „poprawia” historię
        c.execute("UPDATE audit SET decision = 'sfałszowane' WHERE id = 3")
    ok, n, bad = s.verify_audit()
    assert not ok and bad == 3


def test_audit_detects_deleted_entry(tmp_path):
    s = Store(tmp_path / "a.db")
    for i in range(4):
        s.add_audit("n", str(i))
    with sqlite3.connect(s.path) as c:
        c.execute("DELETE FROM audit WHERE id = 2")
    ok, _, bad = s.verify_audit()
    assert not ok and bad == 3


def test_audit_concurrent_writers_keep_chain_valid(tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    s = Store(tmp_path / "a.db")
    with ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda i: s.add_audit("n", str(i)), range(40)))
    assert s.verify_audit() == (True, 40, None)


def test_clean_segment_ids_drops_invented_and_duplicates():
    assert clean_segment_ids([3, 3, 99, "x", 4], {3, 4, 5}) == [3, 4]
    assert clean_segment_ids(None, {1}) == []


def test_locate_segments_finds_source_by_evidence():
    segs = [
        {"id": 1, "text": "muzyka i reklamy"},
        {"id": 2, "text": "pożar na ulicy Marszałkowskiej"},
    ]
    assert locate_segments("pożar na Marszałkowskiej", segs) == [2]
    assert locate_segments("wybuch w kopalni", segs) == []


def test_notes_and_events_keep_segment_ids_and_merge_on_dedup(tmp_path):
    s = Store(tmp_path / "s.db")
    s1, s2 = s.add_segment("pożar"), s.add_segment("pożar znowu")
    [nid] = s.add_notes(
        [{"title": "T", "detail": "D", "importance": 5, "segment_ids": [s1]}]
    )
    assert s.recent_notes()[0]["segment_ids"] == [s1] and nid == 1
    s.upsert_event(ev(segment_ids=[s1]))
    s.upsert_event(ev(segment_ids=[s1, s2]))
    [e] = s.recent_events()
    assert e["segment_ids"] == [s1, s2] and e["count"] == 2  # suma bez duplikatów
    assert [r["segment_ids"] for r in s.event_reports(e["id"])] == [[s1], [s1, s2]]
    assert [x["text"] for x in s.get_segments([s2, s1, 999])] == [
        "pożar",
        "pożar znowu",
    ]


def test_store_migrates_old_database_without_new_columns(tmp_path):
    path = tmp_path / "old.db"
    with sqlite3.connect(path) as c:  # schemat z v1: bez segment_ids i approval
        c.executescript(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY, ts REAL, title TEXT, detail TEXT, importance INTEGER, category TEXT);"
            "CREATE TABLE events (id INTEGER PRIMARY KEY, first_ts REAL, last_ts REAL, event_type TEXT, location TEXT,"
            " casualties INTEGER, urgency INTEGER, description TEXT, count INTEGER DEFAULT 1, verified INTEGER DEFAULT 0);"
            "CREATE TABLE event_reports (id INTEGER PRIMARY KEY, event_id INTEGER, ts REAL, evidence TEXT,"
            " description TEXT, verified INTEGER DEFAULT 0);"
            f"INSERT INTO notes VALUES (1, {time.time()}, 'Stara', 'nota', 4, '');"
        )
    s = Store(path)
    [n] = s.recent_notes()
    assert n["title"] == "Stara" and n["segment_ids"] == [] and n["approval"] == ""
    Store(path)  # drugie otwarcie nie wybucha (migracja idempotentna)


def test_set_approval_updates_rows_and_rejects_other_tables(tmp_path):
    import pytest

    s = Store(tmp_path / "a.db")
    [nid] = s.add_notes([{"title": "T", "detail": "D", "importance": 5}])
    eid, _ = s.upsert_event(ev())
    s.set_approval("notes", [nid], "approved")
    s.set_approval("events", [eid], "rejected")
    s.set_approval("events", [], "x")  # pusta lista = nic
    assert s.recent_notes()[0]["approval"] == "approved"
    assert s.recent_events()[0]["approval"] == "rejected"
    with pytest.raises(ValueError):
        s.set_approval("audit", [1], "approved")
