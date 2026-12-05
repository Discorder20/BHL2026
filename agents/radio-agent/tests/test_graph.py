import asyncio

from radio_agent.config import Settings
from radio_agent.graph import Deps, Digest, Note, build_radio_graph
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
        return Digest(summary=f"podsumowanie {len(calls)}", notes=[Note(title="Burza", detail="Ostrzeżenie", importance=5)])

    async def speaker(text):
        spoken.append(text)

    base = Settings.from_env()
    s = Settings(**{**base.__dict__, "summary_interval_s": 0, "speak": True, "db_path": tmp_path / "r.db"})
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
    s = Settings(**{**base.__dict__, "summary_interval_s": 10_000, "db_path": tmp_path / "r.db"})
    g = build_radio_graph(Deps(s, Store(s.db_path), FakeSource(4), FakeSTT(), analyzer, speaker))
    asyncio.run(g.ainvoke({}))

    assert len(calls) == 1 and calls[0].count("fragment") == 4  # jedno podsumowanie na koniec (flush)
