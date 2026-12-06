import os
import sqlite3
import time

os.environ.setdefault("MODEL", "google_genai:gemini-2.0-flash")
os.environ.setdefault("GOOGLE_API_KEY", "dummy")


def test_graph_builds():
    from crisis_agent.agent import graph

    assert graph is not None


def test_rag_returns_local_source_citation():
    from crisis_agent.tools.rag import search_crisis_docs

    results = search_crisis_docs.invoke({"query": "powódź ewakuacja woda"})

    assert results
    assert any(
        result.get("source", "").endswith("/powodz_i_podtopienia.md")
        and result.get("section")
        for result in results
    )


def test_radio_tool_reads_database_without_writing(tmp_path, monkeypatch):
    database = tmp_path / "radio.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY, ts REAL, title TEXT, "
            "detail TEXT, importance INTEGER, category TEXT)"
        )
        connection.execute(
            "INSERT INTO notes(ts, title, detail, importance, category) "
            "VALUES (?, ?, ?, ?, ?)",
            (time.time(), "Test alert", "Test detail", 3, "test"),
        )

    monkeypatch.setenv("RADIO_DB", str(database))
    from crisis_agent.tools.radio import get_radio_alerts

    result = get_radio_alerts.invoke({"hours": 24})

    assert result[0]["title"] == "Test alert"
    assert result[0]["source"].startswith("radio-agent:notes#")
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM notes").fetchone()[0] == 1


def test_radio_tool_reports_missing_database(tmp_path, monkeypatch):
    monkeypatch.setenv("RADIO_DB", str(tmp_path / "missing.db"))
    from crisis_agent.tools.radio import get_radio_alerts

    result = get_radio_alerts.invoke({"hours": 24})

    assert result[0]["status"] == "unavailable"


def test_transcript_search_treats_like_wildcards_literally(tmp_path, monkeypatch):
    database = tmp_path / "radio.db"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE segments (id INTEGER PRIMARY KEY, ts REAL, text TEXT)"
        )
        connection.execute(
            "INSERT INTO segments(ts, text) VALUES (?, ?)",
            (time.time(), "Poziom wody wynosi 100% normy."),
        )
        connection.execute(
            "INSERT INTO segments(ts, text) VALUES (?, ?)",
            (time.time(), "Poziom wody wynosi 1000 normy."),
        )

    monkeypatch.setenv("RADIO_DB", str(database))
    from crisis_agent.tools.radio import search_radio_transcript

    result = search_radio_transcript.invoke({"query": "100%"})

    assert len(result) == 1
    assert "100%" in result[0]["text"]
