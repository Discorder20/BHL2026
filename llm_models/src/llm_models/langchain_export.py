"""
Gotowe modele dla biblioteki LangChain, oparte o litellm.Router.

Korzysta z `build_model_list` (litellm_export), więc load balancing między
kluczami API i fallbacki (np. "order" per-wersja) działają tak samo jak
w czystym Routerze — LangChain dostaje po prostu obiekt chat modelu.

Klucze API domyślnie pochodzą ze zmiennych środowiskowych
`{PROVIDER}_API_KEY{N}` (np. GEMINI_API_KEY1), patrz `llm_models.keys`.

Wymagane pakiety: `pip install "llm-models[langchain]"`
"""

from __future__ import annotations

from typing import Any

from .keys import load_api_keys, provider_of
from .litellm_export import ApiKeys, build_router, get_shared_router
from .registry import MODEL_GROUPS

try:  # nowy, dedykowany pakiet
    from langchain_litellm import ChatLiteLLMRouter
except ImportError:  # fallback na langchain-community
    from langchain_community.chat_models import ChatLiteLLMRouter


def _group_providers(group_config: dict) -> set[str]:
    providers = set()
    for version in group_config["versions"]:
        model = version if isinstance(version, str) else version["model"]
        providers.add(provider_of(model))
    return providers


def get_langchain_model(
    model_name: str,
    api_keys: ApiKeys = None,
    router: Any | None = None,
    groups: dict[str, dict] | None = None,
    router_kwargs: dict[str, Any] | None = None,
    **model_kwargs: Any,
) -> ChatLiteLLMRouter:
    """
    Zwraca gotowy chat model LangChain dla wskazanej grupy modeli.

    Skąd Router:
      - podany `router` -> użyty bez zmian,
      - podane `api_keys` lub `groups`/`router_kwargs` -> nowy Router
        tylko dla tej jednej grupy,
      - nic z powyższych -> współdzielony Router (`get_shared_router`)
        z kluczami ze zmiennych środowiskowych.

    Args:
        model_name: klucz z MODEL_GROUPS (np. "gemini-flash").
        api_keys: lista / dict per provider / None (środowisko).
        router: istniejący litellm.Router.
        groups: opcjonalny własny rejestr zamiast MODEL_GROUPS.
        router_kwargs: argumenty Routera (num_retries, fallbacks...).
        **model_kwargs: argumenty modelu LangChain, np. temperature=0,
            max_tokens=1024, streaming=True.

    Raises:
        KeyError: nieznana grupa.
        MissingApiKeysError: brak kluczy w środowisku dla providera grupy.

    Example:
        >>> llm = get_langchain_model("gemini-flash", temperature=0)
        >>> chain = prompt | llm | StrOutputParser()
    """
    effective_groups = groups if groups is not None else MODEL_GROUPS
    if model_name not in effective_groups:
        raise KeyError(
            f"Nieznana grupa modeli: {model_name!r}. "
            f"Dostępne: {sorted(effective_groups)}"
        )
    group = {model_name: effective_groups[model_name]}

    if router is None:
        if api_keys is None:
            # czytelny błąd, zanim Router pominie providera bez kluczy
            for provider in _group_providers(group[model_name]):
                load_api_keys(provider)

        if api_keys is None and groups is None and not router_kwargs:
            router = get_shared_router()
        else:
            router = build_router(
                api_keys=api_keys,
                groups=group,
                **(router_kwargs or {}),
            )

    return ChatLiteLLMRouter(router=router, model_name=model_name, **model_kwargs)


def get_langchain_models(
    api_keys: ApiKeys = None,
    groups: dict[str, dict] | None = None,
    router_kwargs: dict[str, Any] | None = None,
    **model_kwargs: Any,
) -> dict[str, ChatLiteLLMRouter]:
    """
    Zwraca słownik {nazwa_grupy: chat model} dla grup czatowych
    (pomijane są grupy z `"kind"` innym niż "chat", np. whisper),
    ze wspólnym Routerem.
    """
    effective_groups = groups if groups is not None else MODEL_GROUPS
    chat_groups = {
        name: cfg
        for name, cfg in effective_groups.items()
        if cfg.get("kind", "chat") == "chat"
    }
    router = build_router(
        api_keys=api_keys,
        groups=chat_groups,
        skip_missing=api_keys is None,
        **(router_kwargs or {}),
    )
    return {
        name: ChatLiteLLMRouter(router=router, model_name=name, **model_kwargs)
        for name in chat_groups
    }
