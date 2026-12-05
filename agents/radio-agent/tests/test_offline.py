from radio_agent.config import Settings
from radio_agent.offline import (
    describe_stack,
    is_local_url,
    offline_report,
    resolve_tts_backend,
)


def settings(**kw) -> Settings:
    base = Settings.from_env()
    return Settings(**{**base.__dict__, **kw})


def test_is_local_url():
    assert is_local_url("http://localhost:11434/v1")
    assert is_local_url("http://127.0.0.1:4000/v1")
    assert is_local_url("http://192.168.1.20:8000")
    assert not is_local_url("https://api.openai.com/v1")
    assert not is_local_url("")


def test_online_testing_stack_reports_remote_parts():
    s = settings(
        offline=False,
        tts_backend="auto",
        stt_model="whisper",
        radio_url="https://radio.pl/s.mp3",
    )
    comps = {
        c.name: c
        for c in describe_stack(s, {"LLM_BASE_URL": "https://proxy.example.com/v1"})
    }
    assert not comps["LLM (podsumowania, czat)"].local
    assert not comps["STT (mowa → tekst)"].local
    assert (
        comps["TTS (czytanie na głos)"].backend == "edge"
        and not comps["TTS (czytanie na głos)"].local
    )
    assert "Do pracy offline zamień" in offline_report(
        s, {"LLM_BASE_URL": "https://proxy.example.com/v1"}
    )


def test_fully_local_stack_is_ready(monkeypatch):
    monkeypatch.setattr("radio_agent.offline.shutil.which", lambda n: "/usr/bin/" + n)
    s = settings(
        offline=True,
        tts_backend="auto",
        stt_model="",
        piper_model="/m/pl.onnx",
        radio_url="/data/nagranie.mp3",
    )
    env = {"LLM_BASE_URL": "http://localhost:11434/v1"}
    assert resolve_tts_backend(s) == "piper"
    assert all(c.local for c in describe_stack(s, env))
    assert "Gotowe do pracy bez Internetu" in offline_report(s, env)


def test_tts_fallbacks(monkeypatch):
    s = settings(offline=True, tts_backend="auto", piper_model="")
    monkeypatch.setattr(
        "radio_agent.offline.shutil.which",
        lambda n: "/usr/bin/espeak-ng" if n == "espeak-ng" else None,
    )
    assert resolve_tts_backend(s) == "espeak"
    monkeypatch.setattr("radio_agent.offline.shutil.which", lambda n: None)
    assert resolve_tts_backend(s) == "none"
    assert resolve_tts_backend(settings(offline=False, tts_backend="auto")) == "edge"
    assert resolve_tts_backend(settings(offline=True, tts_backend="edge")) == "edge"
