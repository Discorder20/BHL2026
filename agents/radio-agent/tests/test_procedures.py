"""Baza procedur (RAG offline). Dane poniżej to WYŁĄCZNIE dane testowe, nie treść medyczna."""

import asyncio
import json
import subprocess
import sys

import pytest
from radio_agent.procedures import (
    NO_PROCEDURE,
    ProcedureStore,
    format_procedures,
    normalize_row,
    read_rows,
    translate_query,
)
from test_acp import AGENT_DIR, make_agent, text_block

ROWS = [
    {
        "question": "What should I do for a burn on the hand?",
        "answer": "TESTBURN cool the burn under running water.",
    },
    {
        "question": "How to help a choking adult?",
        "answer": "TESTCHOKE give back blows and abdominal thrusts.",
    },
    {
        "question": "How to stop severe bleeding?",
        "answer": "TESTBLEED apply direct pressure to the wound.",
    },
    {
        "question": "What to do in heat stroke?",
        "answer": "TESTHEAT move the person to shade and cool them.",
    },
]


@pytest.fixture
def ps(tmp_path):
    s = ProcedureStore(tmp_path / "p.db")
    s.replace_source(
        "TestSet", ROWS, url="https://example.test/ds", license="mit", language="en"
    )
    return s


def test_replace_source_is_idempotent_and_dedups(tmp_path):
    s = ProcedureStore(tmp_path / "p.db")
    rows = ROWS + [
        ROWS[0],
        {"question": "", "answer": ""},
        {"question": "tylko pytanie"},
    ]
    assert s.replace_source("A", rows) == 4
    assert s.replace_source("A", rows) == 4  # ponowny ingest nie dubluje
    assert s.count() == 4
    s.replace_source("B", ROWS[:1])
    assert s.count() == 5 and [x["source"] for x in s.sources()] == ["A", "B"]
    assert s.sources()[0]["count"] == 4


def test_search_ranks_relevant_procedure_first_and_cites(ps):
    r = ps.search("burns hand", limit=2)
    assert r and "TESTBURN" in r[0]["text"]
    assert r[0]["citation"] == f"[procedura #{r[0]['id']}, TestSet]"
    assert "TESTCHOKE" in ps.search("choking adult")[0]["text"]
    assert "TESTBLEED" in ps.search("bleeding")[0]["text"]


def test_search_stemming_and_no_guessing(ps):
    assert "TESTBURN" in ps.search("burned hands")[0]["text"]  # stemming (porter)
    assert (
        ps.search("volcano eruption lava") == []
    )  # brak procedury = pusta lista, nigdy zgadywanie
    assert ps.search("") == [] and ps.search("the and of") == []
    assert (
        ps.search('"; DROP TABLE procedures; --') == []
    )  # znaki specjalne FTS nie psują zapytania
    assert ps.count() == 4


def test_like_fallback_when_fts_missing(ps):
    ps.fts = False
    r = ps.search("burn hand")
    assert r and "TESTBURN" in r[0]["text"]
    assert ps.search("volcano lava") == []


def test_get_by_id(ps):
    first = ps.search("choking")[0]
    assert ps.get(first["id"])["title"] == first["title"]
    assert ps.get(9999) is None


def test_translate_query():
    assert translate_query("poparzenie ręki") == "burn"
    assert (
        translate_query("pożar w okolicy", "pożar")
        == "burns fire smoke inhalation fire"
    )
    assert (
        translate_query("zawalenie budynku", passthrough=False) == ""
    )  # "zawal=" tylko dokładna forma: nie myli z zawałem
    assert translate_query("zawał") == "heart attack"
    assert (
        translate_query("burn on hand") == "burn on hand"
    )  # po angielsku przechodzi bez zmian
    assert translate_query("", "inne") == ""


def test_normalize_row_column_variants():
    assert normalize_row({"Question": " A  b ", "Answer": "c\nd"}) == {
        "title": "A b",
        "text": "c d",
    }
    assert normalize_row({"instruction": "q", "output": "o"}) == {
        "title": "q",
        "text": "o",
    }
    assert normalize_row({"text": "x" * 200})["title"] == "x" * 80
    assert normalize_row({"question": "q"}) is None


def test_read_rows_formats(tmp_path):
    (tmp_path / "a.csv").write_text("question,answer\nq1,a1\nq2,a2\n", encoding="utf-8")
    (tmp_path / "a.jsonl").write_text(
        '{"question":"q","answer":"a"}\n\n{"question":"q2","answer":"a2"}\n',
        encoding="utf-8",
    )
    (tmp_path / "a.json").write_text(
        json.dumps({"train": [{"question": "q", "answer": "a"}]}), encoding="utf-8"
    )
    assert len(read_rows(tmp_path / "a.csv")) == 2
    assert len(read_rows(tmp_path / "a.jsonl")) == 2
    assert len(read_rows(tmp_path / "a.json")) == 1
    with pytest.raises(ValueError):
        read_rows(tmp_path / "a.xlsx")


def test_format_procedures():
    assert NO_PROCEDURE in format_procedures([], "x") and "112" in format_procedures(
        [], "x"
    )


def test_ingest_script_then_command(tmp_path):
    csv_path = tmp_path / "FirstAidQA.csv"
    csv_path.write_text(
        "question,answer\n"
        + "\n".join(f'"{r["question"]}","{r["answer"]}"' for r in ROWS),
        encoding="utf-8",
    )
    db = tmp_path / "p.db"
    out = subprocess.run(
        [sys.executable, str(AGENT_DIR / "scripts" / "ingest_procedures.py"), "--file", str(csv_path), "--db", str(db),
         "--license", "mit"],
        capture_output=True, text=True, cwd=str(AGENT_DIR),
        env={**__import__("os").environ, "PYTHONPATH": str(AGENT_DIR.parent)},
    )  # fmt: skip
    assert out.returncode == 0, out.stderr
    assert "Wczytano 4 procedur" in out.stdout
    assert ProcedureStore(db).sources()[0]["source"] == "FirstAidQA"


# --- komenda /procedura w ACP ------------------------------------------------------------------
def _run(agent, text):
    asyncio.run(agent.prompt([text_block(text)], "s1"))
    return [
        u.content.text
        for _, u in agent._conn.updates
        if u.session_update == "agent_message_chunk"
    ][-1]


def _agent_with_data(tmp_path, load=True):
    agent, store = make_agent(tmp_path, procedures_db=tmp_path / "p.db")
    if load:
        ProcedureStore(tmp_path / "p.db").replace_source("FirstAidQA", ROWS, license="")
    agent._sessions["s1"] = []
    return agent, store


def test_procedura_empty_db_and_usage(tmp_path):
    agent, _ = _agent_with_data(tmp_path, load=False)
    assert "pusta" in _run(agent, "/procedura poparzenie")
    assert "Użycie" in _run(agent, "/procedura")


def test_procedura_by_phrase_shows_citation_and_license(tmp_path):
    agent, _ = _agent_with_data(tmp_path)
    out = _run(agent, "/procedura poparzenie ręki")
    assert "TESTBURN" in out and "[procedura #1, FirstAidQA]" in out
    assert "licencja: nieustalona" in out and "112" in out


def test_procedura_by_event_id(tmp_path):
    agent, store = _agent_with_data(tmp_path)
    eid, _ = store.upsert_event(
        {"event_type": "pożar", "location": "ul. Krótka 4", "urgency": 5, "description": "Pożar kamienicy, ranni z poparzeniami.",
         "evidence": "pożar kamienicy", "casualties": 2, "verified": 1}
    )  # fmt: skip
    out = _run(agent, f"/procedura #{eid}")
    assert "TESTBURN" in out and "[procedura #" in out
    assert "Nie ma zdarzenia #99" in _run(agent, "/procedura 99")


def test_procedura_event_type_without_seed_asks_for_phrase(tmp_path):
    agent, store = _agent_with_data(tmp_path)
    eid, _ = store.upsert_event(
        {"event_type": "inne", "location": "", "urgency": 2, "description": "Komunikat o zmianie rozkładu.",
         "evidence": "komunikat", "casualties": None, "verified": 1}
    )  # fmt: skip
    assert "podaj frazę" in _run(agent, f"/procedura {eid}")


def test_procedura_no_match_says_so(tmp_path):
    agent, _ = _agent_with_data(tmp_path)
    out = _run(agent, "/procedura volcano lava")
    assert NO_PROCEDURE in out and "TEST" not in out


def _scripted_model(script):
    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.outputs import ChatGeneration, ChatResult

    class Scripted(BaseChatModel):
        script: list
        i: int = 0
        seen: list = []

        @property
        def _llm_type(self):
            return "scripted"

        def bind_tools(self, *a, **k):
            return self

        def _generate(self, messages, stop=None, run_manager=None, **kw):
            self.seen.append(messages)
            msg = self.script[self.i]
            self.i += 1
            return ChatResult(generations=[ChatGeneration(message=msg)])

    return Scripted(script=script)


@pytest.mark.parametrize("query,expect_found", [("burn hand", 1), ("volcano lava", 0)])
def test_find_procedure_tool_in_production_agent(
    tmp_path, monkeypatch, query, expect_found
):
    """Prawdziwy create_agent z _production_deps (atrapa tylko modelu LLM): narzędzie find_procedure + prompt."""
    import types

    from langchain_core.messages import AIMessage

    ProcedureStore(tmp_path / "p.db").replace_source("FirstAidQA", ROWS)
    monkeypatch.setenv("RADIO_DB", str(tmp_path / "r.db"))
    monkeypatch.setenv("RADIO_PROCEDURES_DB", str(tmp_path / "p.db"))
    model = _scripted_model(
        [
            AIMessage(
                content="",
                tool_calls=[
                    {"id": "c1", "name": "find_procedure", "args": {"query": query}}
                ],
            ),
            AIMessage(content="gotowe"),
        ]
    )
    monkeypatch.setitem(
        sys.modules,
        "shared_models",
        types.SimpleNamespace(get_model=lambda name: model),
    )
    from radio_agent.agent import _production_deps

    chat = _production_deps()
    out = asyncio.run(
        chat.ainvoke({"messages": [("user", "co robić przy poparzeniu?")]})
    )
    tool_msg = next(m for m in out["messages"] if m.type == "tool")
    payload = json.loads(tool_msg.content)
    assert payload["found"] == expect_found
    if expect_found:
        assert (
            payload["results"][0]["citation"].startswith("[procedura #")
            and "TESTBURN" in payload["results"][0]["text"]
        )
    else:
        assert payload["results"] == [] and NO_PROCEDURE in payload["note"]
    system = model.seen[0][0].content
    assert "find_procedure" in system and "brak procedury w bazie" in system
