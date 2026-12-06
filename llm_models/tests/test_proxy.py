import json

import pytest

from llm_models import MissingApiKeysError, build_model_list, build_proxy_config, load_api_key_names
from llm_models.proxy import main

ENV = {
    "GEMINI_API_KEY1": "secret-g1",
    "GEMINI_API_KEY2": "secret-g2",
    "GROQ_API_KEY1": "secret-q1",
}


def test_load_api_key_names_matches_values_order():
    env = {"GEMINI_API_KEY10": "c", "GEMINI_API_KEY2": "b", "GEMINI_API_KEY": "a", "GEMINI_API_KEY3": "b"}
    # GEMINI_API_KEY3 ma tę samą wartość co KEY2 -> duplikat pominięty
    assert load_api_key_names("gemini", env) == ["GEMINI_API_KEY", "GEMINI_API_KEY2", "GEMINI_API_KEY10"]


def test_load_api_key_names_missing():
    with pytest.raises(MissingApiKeysError):
        load_api_key_names("gemini", {})


def test_as_env_refs_uses_references_not_values():
    result = build_model_list(environ=ENV, as_env_refs=True)
    keys = {e["litellm_params"]["api_key"] for e in result}
    assert keys == {"os.environ/GEMINI_API_KEY1", "os.environ/GEMINI_API_KEY2", "os.environ/GROQ_API_KEY1"}


def test_as_env_refs_rejects_explicit_keys():
    with pytest.raises(ValueError):
        build_model_list(api_keys=["k"], as_env_refs=True)


def test_proxy_config_contains_no_secrets():
    dumped = json.dumps(build_proxy_config(environ=ENV))
    for secret in ("secret-g1", "secret-g2", "secret-q1"):
        assert secret not in dumped
    assert "os.environ/GEMINI_API_KEY1" in dumped


def test_proxy_config_fallbacks_and_defaults():
    cfg = build_proxy_config(environ=ENV)
    settings = cfg["router_settings"]
    assert settings["num_retries"] == 3
    assert settings["fallbacks"] == [{"gemini-flash": ["gemini-flash-lite"]}]


def test_proxy_config_skips_missing_provider_and_fallback_to_unavailable():
    cfg = build_proxy_config(environ={"GROQ_API_KEY1": "q"})
    assert {e["model_name"] for e in cfg["model_list"]} == {"whisper"}
    assert "fallbacks" not in cfg["router_settings"]


def test_router_settings_override():
    cfg = build_proxy_config(environ=ENV, router_settings={"num_retries": 7, "fallbacks": []})
    assert cfg["router_settings"]["num_retries"] == 7
    assert cfg["router_settings"]["fallbacks"] == []


def test_cli_print_config(monkeypatch, capsys):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    assert main(["--print-config"]) == 0
    out = capsys.readouterr().out
    assert "os.environ/GEMINI_API_KEY1" in out
    assert "secret-g1" not in out


def test_cli_without_keys_exits(monkeypatch):
    for name in list(ENV) + ["GEMINI_API_KEY", "GROQ_API_KEY"]:
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit):
        main(["--print-config"])


def test_cli_requires_master_key(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("LITELLM_MASTER_KEY", raising=False)
    with pytest.raises(SystemExit, match="LITELLM_MASTER_KEY"):
        main([])


def test_cli_no_auth_only_on_localhost(monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    with pytest.raises(SystemExit, match="127.0.0.1"):
        main(["--no-auth", "--host", "0.0.0.0"])
