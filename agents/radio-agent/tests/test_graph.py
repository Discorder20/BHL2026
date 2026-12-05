import asyncio

from radio_agent.config import Settings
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
