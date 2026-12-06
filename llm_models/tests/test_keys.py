import pytest

from llm_models import MODEL_GROUPS, MissingApiKeysError, build_model_list, load_api_keys
from llm_models.keys import provider_of


def test_load_api_keys_orders_numerically_and_skips_noise():
    env = {
        "GEMINI_API_KEY10": "k10",
        "GEMINI_API_KEY2": "k2",
        "GEMINI_API_KEY1": "k1",
        "GEMINI_API_KEY": "base",
        "GEMINI_API_KEY3": "  ",          # pusta
        "GEMINI_API_KEY_X": "nope",       # zła nazwa
        "OTHER_GEMINI_API_KEY1": "nope",  # zły prefiks
        "GROQ_API_KEY1": "g1",
    }
    assert load_api_keys("gemini", env) == ["base", "k1", "k2", "k10"]
    assert load_api_keys("GROQ", env) == ["g1"]


def test_load_api_keys_missing_raises():
    with pytest.raises(MissingApiKeysError, match="GEMINI_API_KEY1"):
        load_api_keys("gemini", {})


def test_provider_of():
    assert provider_of("gemini/gemini-3.6-flash") == "gemini"
    assert provider_of("groq/whisper-large-v3") == "groq"
    assert provider_of("gpt-4o") == "openai"


def test_build_model_list_uses_keys_per_provider_from_env():
    env = {"GEMINI_API_KEY1": "g1", "GEMINI_API_KEY2": "g2", "GROQ_API_KEY1": "q1"}
    result = build_model_list(environ=env)

    for entry in result:
        params = entry["litellm_params"]
        if params["model"].startswith("groq/"):
            assert params["api_key"] == "q1"
        else:
            assert params["api_key"] in {"g1", "g2"}

    flash = [e for e in result if e["model_name"] == "gemini-flash"]
    assert len(flash) == 2 * 2  # 2 wersje x 2 klucze


def test_build_model_list_missing_provider_raises_or_skips():
    env = {"GEMINI_API_KEY1": "g1"}
    with pytest.raises(MissingApiKeysError, match="groq"):
        build_model_list(environ=env)

    result = build_model_list(environ=env, skip_missing=True)
    names = {e["model_name"] for e in result}
    assert {"gemini-flash", "gemini-flash-lite", "gemma-4"} <= names
    assert "whisper" not in names


def test_dict_api_keys_override_env():
    result = build_model_list(
        api_keys={"gemini": ["x"], "groq": ["y"]},
        groups=MODEL_GROUPS,
        environ={},
    )
    assert {e["litellm_params"]["api_key"] for e in result} == {"x", "y"}
