import pytest

pytest.importorskip("litellm")
pytest.importorskip("langchain_litellm")

from llm_models import MissingApiKeysError  # noqa: E402
from llm_models.litellm_export import clear_shared_router  # noqa: E402
from llm_models.langchain_export import get_langchain_model, get_langchain_models  # noqa: E402


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    clear_shared_router()
    for name in ("GEMINI_API_KEY", "GEMINI_API_KEY1", "GEMINI_API_KEY2", "GROQ_API_KEY1"):
        monkeypatch.delenv(name, raising=False)
    yield
    clear_shared_router()


def test_unknown_group_raises():
    with pytest.raises(KeyError):
        get_langchain_model("nie-istnieje", api_keys=["k"])


def test_missing_env_keys_raise_clear_error():
    with pytest.raises(MissingApiKeysError, match="GEMINI_API_KEY1"):
        get_langchain_model("gemini-flash")


def test_model_from_env_uses_shared_router(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY1", "k1")
    monkeypatch.setenv("GEMINI_API_KEY2", "k2")

    a = get_langchain_model("gemini-flash", temperature=0)
    b = get_langchain_model("gemini-flash-lite")

    assert a.model_name == "gemini-flash"
    assert a.router is b.router  # współdzielony Router


def test_explicit_keys_still_work():
    llm = get_langchain_model("gemini-flash", api_keys=["k1", "k2"], temperature=0)
    assert llm.model_name == "gemini-flash"


def test_get_langchain_models_skips_audio_groups(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY1", "k1")
    models = get_langchain_models()
    assert {"gemini-flash", "gemini-flash-lite", "gemma-4"} <= set(models)
    # grupy nie-czatowe (audio, embedding) są pomijane
    assert not {"whisper", "gemini-transcribe", "gemini-embedding"} & set(models)
