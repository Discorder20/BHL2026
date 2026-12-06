from llm_models import build_model_list


def test_per_version_dict_overrides_group_defaults():
    groups = {
        "whisper": {
            "versions": [
                {"model": "whisper-large-v3", "order": 1},
                {"model": "whisper-large-v3-turbo", "order": 2},
            ],
            "default_litellm_params": {"rpm": 20},
        },
    }

    result = build_model_list(api_keys=["k"], groups=groups)

    assert len(result) == 2
    large = next(e for e in result if e["litellm_params"]["model"] == "whisper-large-v3")
    turbo = next(e for e in result if e["litellm_params"]["model"] == "whisper-large-v3-turbo")

    assert large["litellm_params"]["order"] == 1
    assert large["litellm_params"]["rpm"] == 20
    assert turbo["litellm_params"]["order"] == 2
    assert turbo["litellm_params"]["rpm"] == 20


def test_build_model_list_merges_multiple_groups_for_client():
    result = build_model_list(api_keys=["k"])

    model_names = {entry["model_name"] for entry in result}
    assert {"gemini-flash", "gemini-flash-lite", "whisper"}.issubset(model_names)
