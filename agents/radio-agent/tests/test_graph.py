import asyncio

from radio_agent.config import Settings
from radio_agent.events import Event
from radio_agent.graph import (
    Deps,
    Digest,
    Note,
    build_radio_graph,
    filter_transcript_segment,
)
from radio_agent.store import Store


class FakeSource:
    def __init__(self, n):
        self.left = n

    async def read(self):
        if self.left == 0:
            return None
        self.left -= 1
        return b"\x00\x00" * 10


class FakeSTT:
    def __init__(self):
        self.i = 0

    def transcribe(self, pcm):
        self.i += 1
        return f"fragment {self.i}"


def test_graph_loops_summarizes_saves_speaks(tmp_path):
    spoken, calls = [], []

    async def analyzer(transcript, previous):
        calls.append(transcript)
        return Digest(
            summary=f"podsumowanie {len(calls)}",
            notes=[Note(title="Burza", detail="Ostrzeżenie", importance=5)],
        )

    async def speaker(text):
        spoken.append(text)

    base = Settings.from_env()
    s = Settings(
        **{
            **base.__dict__,
            "summary_interval_s": 0,
            "speak": True,
            "db_path": tmp_path / "r.db",
        }
    )
    store = Store(s.db_path)
    g = build_radio_graph(Deps(s, store, FakeSource(3), FakeSTT(), analyzer, speaker))

    final = asyncio.run(g.ainvoke({}))

    assert len(calls) == 3  # interwał 0 -> podsumowanie po każdej porcji
    assert len(spoken) == 3 and spoken[0].startswith("Podsumowanie radia")
    assert len(final["notes"]) == 3 and final["buffer"] == []
    assert len(store.recent_notes()) == 3 and len(store.tail(10)) == 3


def test_interval_batches_segments(tmp_path):
    calls = []

    async def analyzer(transcript, previous):
        calls.append(transcript)
        return Digest(summary="s", notes=[])

    async def speaker(text):
        raise AssertionError("brak ważnych notatek -> cisza")

    base = Settings.from_env()
    s = Settings(
        **{**base.__dict__, "summary_interval_s": 10_000, "db_path": tmp_path / "r.db"}
    )
    g = build_radio_graph(
        Deps(s, Store(s.db_path), FakeSource(4), FakeSTT(), analyzer, speaker)
    )
    asyncio.run(g.ainvoke({}))

    assert (
        len(calls) == 1 and calls[0].count("fragment") == 4
    )  # jedno podsumowanie na koniec (flush)


def test_graph_curates_screen_after_saving_events(tmp_path):
    screens = []

    async def analyzer(transcript, previous):
        return Digest(summary="ważny komunikat", notes=[])

    async def speaker(text):
        return None

    async def curate(instruction):
        screens.append(instruction)
        return {
            "headline": "Ważny komunikat",
            "mood": "active",
            "blocks": [{"kind": "summary_brief"}],
        }

    base = Settings.from_env()
    s = Settings(
        **{
            **base.__dict__,
            "summary_interval_s": 0,
            "speak": False,
            "db_path": tmp_path / "ui.db",
        }
    )
    store = Store(s.db_path)
    graph = build_radio_graph(
        Deps(
            s,
            store,
            FakeSource(1),
            FakeSTT(),
            analyzer,
            speaker,
            ui_curator=curate,
        )
    )

    asyncio.run(graph.ainvoke({}))

    assert screens == [""]
    assert any(row["node"] == "curate_ui" for row in store.recent_audit(20))


def test_filter_transcript_segment_removes_hallucinations():
    assert filter_transcript_segment("") == ""
    assert filter_transcript_segment("   ") == ""
    assert filter_transcript_segment("Dziękuję za oglądanie.") == ""
    assert filter_transcript_segment("Do zobaczenia!") == ""
    assert filter_transcript_segment("ciałko ciało ciało") == "ciałko ciało ciało"
    assert filter_transcript_segment("ha ha ha") == ""
    assert (
        filter_transcript_segment("  Ostrzeżenie   dla mieszkańców  ")
        == "Ostrzeżenie dla mieszkańców"
    )


def test_speaker_runs_only_at_configured_importance(tmp_path):
    spoken = []

    async def analyzer(transcript, previous):
        return Digest(
            summary="s", notes=[Note(title="Pogoda", detail="Deszcz", importance=2)]
        )

    async def speaker(text):
        spoken.append(text)

    base = Settings.from_env()
    s = Settings(
        **{
            **base.__dict__,
            "summary_interval_s": 0,
            "speak": True,
            "min_importance_to_speak": 3,
            "db_path": tmp_path / "low.db",
        }
    )
    g = build_radio_graph(
        Deps(s, Store(s.db_path), FakeSource(1), FakeSTT(), analyzer, speaker)
    )

    asyncio.run(g.ainvoke({}))
    assert spoken == []


def test_stt_error_does_not_stop_loop(tmp_path):
    class BrokenSTT:
        def transcribe(self, pcm):
            raise RuntimeError("STT niedostępny")

    async def analyzer(transcript, previous):
        return Digest(summary="powinno zostać pominięte", notes=[])

    base = Settings.from_env()
    s = Settings(
        **{
            **base.__dict__,
            "summary_interval_s": 0,
            "db_path": tmp_path / "stt.db",
        }
    )
    g = build_radio_graph(
        Deps(
            s,
            Store(s.db_path),
            FakeSource(2),
            BrokenSTT(),
            analyzer,
            lambda text: asyncio.sleep(0),
        )
    )

    final = asyncio.run(g.ainvoke({"window_start": 1}))
    assert final["buffer"] == []


def test_lazy_factory_has_no_io_at_build(monkeypatch, tmp_path):
    import radio_agent.graph as graph_module

    calls = []

    def fake_production_deps():
        calls.append("to_thread")
        settings = Settings(
            radio_url=str(tmp_path / "missing.mp3"),
            whisper_model="small",
            stt_model="",
            language="pl",
            chunk_seconds=30,
            summary_interval_s=300,
            speak=False,
            tts_voice="pl-PL-ZofiaNeural",
            min_importance_to_speak=3,
            interests="wiadomości",
            db_path=tmp_path / "lazy.db",
        )
        return Deps(
            settings=settings,
            store=Store(settings.db_path),
            source=FakeSource(0),
            transcriber=FakeSTT(),
            analyzer=lambda *_: None,
            speaker=lambda *_: None,
        )

    monkeypatch.setattr(graph_module, "_production_deps", fake_production_deps)
    graph = asyncio.run(graph_module.make_graph())

    assert graph is not None
    assert calls == ["to_thread"]


def test_audio_source_file_signals_eof_without_restarting_ffmpeg():
    """Regresja: po ostatniej krótkiej porcji pliku następny read() ma zwrócić None, nie restartować ffmpeg."""
    from radio_agent.io import AudioSource

    async def run():
        src = AudioSource("nagranie.mp3", chunk_seconds=1)  # 1 s = 32000 B
        starts = []

        async def fake_start():
            starts.append(1)
            reader = asyncio.StreamReader()
            reader.feed_data(
                b"\x01" * 32000 + b"\x02" * 500
            )  # pełna porcja + krótka końcówka
            reader.feed_eof()
            src._proc = type("P", (), {"stdout": reader, "returncode": 0})()

        src._start = fake_start
        return [await src.read() for _ in range(4)], starts

    chunks, starts = asyncio.run(run())
    assert [len(c) if c else None for c in chunks] == [32000, 500, None, None]
    assert starts == [1]  # ffmpeg uruchomiony dokładnie raz


def test_graph_extracts_dedups_events_and_writes_audit(tmp_path):
    """Dwa okna z tym samym pożarem -> jedno zdarzenie z licznikiem 2; każdy węzeł zostawia ślad w audycie."""
    calls = []

    async def analyzer(transcript, previous):
        calls.append(transcript)
        return Digest(
            summary="s",
            notes=[],
            events=[
                Event(
                    event_type="pożar",
                    location="Marszałkowska 10",
                    casualties=1,
                    urgency=4,
                    description="Pożar w budynku",
                    evidence="fragment 1",
                ),
                Event(
                    event_type="pożar",
                    location="Marszałkowska 10",
                    urgency=2,
                    description="Dym",
                    evidence="wymyślony cytat którego nie ma",
                ),
            ],
        )

    spoken = []

    async def speaker(text):
        spoken.append(text)

    base = Settings.from_env()
    s = Settings(
        **{
            **base.__dict__,
            "summary_interval_s": 0,
            "speak": True,
            "db_path": tmp_path / "ev.db",
        }
    )
    store = Store(s.db_path)
    g = build_radio_graph(
        Deps(
            s,
            store,
            FakeSource(2),
            FakeSTT(),
            analyzer,
            speaker,
            model_name="test-model",
        )
    )
    asyncio.run(g.ainvoke({}))

    [e] = store.recent_events()
    assert (
        e["count"] == 4 and e["urgency"] == 4 and e["casualties"] == 1
    )  # 2 okna x 2 zgłoszenia
    assert e["verified"] == 1  # pierwszy cytat jest w transkrypcji
    assert len(spoken) == 2  # pilność 4 >= próg 3 -> czyta mimo braku notatek

    nodes = {r["node"] for r in store.recent_audit(500)}
    assert {
        "capture",
        "transcribe",
        "summarize",
        "save_notes",
        "save_events",
        "speak",
    } <= nodes
    assert store.verify_audit()[0]
    summ = [r for r in store.recent_audit(500) if r["node"] == "summarize"][0]
    assert (
        summ["model"] == "test-model"
        and "zdarzeń: 2 (z potwierdzonym cytatem: 1)" in summ["decision"]
    )


def test_audit_failure_does_not_stop_loop(tmp_path):
    async def analyzer(transcript, previous):
        return Digest(summary="s", notes=[])

    base = Settings.from_env()
    s = Settings(
        **{**base.__dict__, "summary_interval_s": 0, "db_path": tmp_path / "x.db"}
    )
    store = Store(s.db_path)

    def broken(*a, **k):
        raise RuntimeError("dysk pełny")

    store.add_audit = broken
    g = build_radio_graph(
        Deps(s, store, FakeSource(2), FakeSTT(), analyzer, lambda t: asyncio.sleep(0))
    )
    asyncio.run(g.ainvoke({}))
    assert len(store.tail(10)) == 2  # pętla przeszła mimo awarii audytu


def _approval_setup(tmp_path, approver, sources=1):
    async def analyzer(transcript, previous):
        analyzer.seen.append(transcript)
        return Digest(
            summary="s",
            notes=[
                Note(
                    title="Ewakuacja",
                    detail="Szkoła",
                    importance=5,
                    segment_ids=[1, 777],
                )
            ],
            events=[
                Event(
                    event_type="pożar",
                    location="Marszałkowska 10",
                    urgency=5,
                    description="Pożar",
                    evidence="fragment 1",
                    segment_ids=[1, 42],
                ),
                Event(
                    event_type="wypadek",
                    location="Puławska 5",
                    urgency=2,
                    description="Stłuczka",
                    evidence="fragment 1",
                ),
            ],
        )

    analyzer.seen = []
    base = Settings.from_env()
    s = Settings(**{**base.__dict__, "summary_interval_s": 0, "speak": False, "db_path": tmp_path / "ap.db",
                    "approval": True, "approval_min": 5})  # fmt: skip
    store = Store(s.db_path)
    deps = Deps(
        s,
        store,
        FakeSource(sources),
        FakeSTT(),
        analyzer,
        lambda t: asyncio.sleep(0),
        approver=approver,
    )
    return build_radio_graph(deps), store, analyzer


def test_segment_ids_are_cited_in_transcript_validated_and_derived(tmp_path):
    g, store, analyzer = _approval_setup(tmp_path, None)
    asyncio.run(g.ainvoke({}))
    assert "[#1 " in analyzer.seen[0]  # model widzi numery segmentów
    [note] = store.recent_notes()
    assert note["segment_ids"] == [1]  # 777 nie istnieje w oknie -> odrzucone
    ev_by_type = {e["event_type"]: e for e in store.recent_events()}
    assert ev_by_type["pożar"]["segment_ids"] == [1]  # 42 odrzucone
    assert ev_by_type["wypadek"]["segment_ids"] == [
        1
    ]  # model nie podał -> wyliczone z cytatu


def test_approval_runs_in_background_and_marks_only_critical_new_items(tmp_path):
    asked = []

    async def approver(title, detail):
        asked.append((title, detail))
        return "approved"

    g, store, _ = _approval_setup(tmp_path, approver)

    async def run():
        await g.ainvoke({})
        await asyncio.sleep(0.1)  # zadanie w tle kończy się po powrocie grafu

    asyncio.run(run())
    assert (
        len(asked) == 1 and "Zdarzenie #1" in asked[0][1] and "Nota #1" in asked[0][1]
    )
    assert "Stłuczka" not in asked[0][1]  # pilność 2 < próg
    assert store.recent_notes()[0]["approval"] == "approved"
    by_type = {e["event_type"]: e for e in store.recent_events()}
    assert (
        by_type["pożar"]["approval"] == "approved"
        and by_type["wypadek"]["approval"] == ""
    )
    row = [r for r in store.recent_audit(500) if r["node"] == "approval"][0]
    assert "approved" in row["decision"] and store.verify_audit()[0]


def test_rejected_approval_keeps_data(tmp_path):
    async def approver(title, detail):
        return "rejected"

    g, store, _ = _approval_setup(tmp_path, approver)

    async def run():
        await g.ainvoke({})
        await asyncio.sleep(0.1)

    asyncio.run(run())
    assert store.recent_notes()[0]["approval"] == "rejected"
    assert len(store.recent_events()) == 2  # odrzucenie nie kasuje danych


def test_waiting_for_operator_never_blocks_listening_loop(tmp_path):
    never = asyncio.Event()

    async def approver(title, detail):
        await never.wait()  # operator śpi
        return "approved"

    g, store, analyzer = _approval_setup(tmp_path, approver, sources=3)

    async def run():
        return await asyncio.wait_for(g.ainvoke({}), timeout=5)

    asyncio.run(run())
    assert len(analyzer.seen) == 3  # trzy okna przeszły mimo niezatwierdzonej prośby
    assert store.recent_notes()[0]["approval"] == ""  # brak decyzji, ale dane zapisane
    assert len(store.recent_notes()) == 3


def test_approver_error_is_recorded_and_does_not_stop_loop(tmp_path):
    async def approver(title, detail):
        raise RuntimeError("klient nie obsługuje zgód")

    g, store, _ = _approval_setup(tmp_path, approver)

    async def run():
        await g.ainvoke({})
        await asyncio.sleep(0.1)

    asyncio.run(run())
    assert store.recent_notes()[0]["approval"] == "error"


def test_no_approver_means_no_requests_and_empty_status(tmp_path):
    g, store, _ = _approval_setup(tmp_path, None)
    asyncio.run(g.ainvoke({}))
    assert store.recent_notes()[0]["approval"] == ""
    assert not [r for r in store.recent_audit(500) if r["node"] == "approve"]
