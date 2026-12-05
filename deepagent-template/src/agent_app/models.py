"""Modele. Gdy ustawiono LLM_BASE_URL, idą przez proxy LiteLLM (API OpenAI)."""

import os
from pathlib import Path

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def get_model(env_var: str = "MODEL", fallback_env: str | None = None):
    name = os.environ.get(env_var) or (fallback_env and os.environ.get(fallback_env))
    if not name:
        raise RuntimeError(f"Ustaw {env_var} w .env")

    base_url = os.environ.get("LLM_BASE_URL")
    if base_url:
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=name,
            base_url=base_url,
            api_key=os.environ["LLM_API_KEY"],
            timeout=120,
            max_retries=2,
        )
    return init_chat_model(name, timeout=120, max_retries=2)


model = get_model("MODEL")
strong_model = get_model("STRONG_MODEL", fallback_env="MODEL")