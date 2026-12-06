"""
Konwersja MODEL_GROUPS na format oczekiwany przez litellm.Router.

Ten moduł nie wymaga zainstalowanego litellm do budowy `model_list`;
litellm jest importowany leniwie dopiero w `build_router`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .keys import MissingApiKeysError, load_api_key_names, load_api_keys, provider_of
from .registry import MODEL_GROUPS

ApiKeys = list[str] | dict[str, list[str]] | None


def _normalize_version(version: str | dict) -> tuple[str, dict]:
    """
    Zamienia element `versions` na (model, per_version_params).
    String -> (model, {}). Dict -> (dict["model"], reszta kluczy).
    """
    if isinstance(version, str):
        return version, {}

    version = dict(version)  # kopia, żeby nie mutować registry
    model = version.pop("model")
    return model, version


def build_model_list(
    api_keys: ApiKeys = None,
    groups: dict[str, dict] | None = None,
    weight: int = 1,
    *,
    environ: Mapping[str, str] | None = None,
    skip_missing: bool = False,
    as_env_refs: bool = False,
) -> list[dict]:
    """
    Generuje `model_list` gotowe do przekazania do litellm.Router.

    Iteruje po WSZYSTKICH podanych grupach naraz — to jest metoda
    scalająca (merge) różne rodziny modeli (np. gemini + whisper) w
    jedną listę gotową dla klienta / Routera.

    Każda wersja modelu w każdej grupie jest powielona dla każdego
    klucza API jej providera — pozwala to Routerowi na load balancing
    pomiędzy kluczami. Parametry łączone są w kolejności:
    weight (domyślny) -> default_litellm_params grupy -> parametry
    per-wersja (najwyższy priorytet, mogą nadpisać cokolwiek wcześniej,
    np. "order" ustalający priorytet fallbacku w Routerze).

    Args:
        api_keys: skąd wziąć klucze:
            - None (domyślnie): ze zmiennych środowiskowych
              `{PROVIDER}_API_KEY{N}` (provider wynika z prefiksu modelu,
              np. "gemini/..." -> GEMINI_API_KEY1, GEMINI_API_KEY2...),
            - dict {"gemini": [...], "groq": [...]}: per provider
              (brakujący provider jest dociągany ze środowiska),
            - lista: te same klucze dla wszystkich modeli (stare
              zachowanie; sensowne tylko przy jednym providerze).
        groups: opcjonalnie własny podzbiór MODEL_GROUPS (np. tylko
            jedna grupa). Domyślnie używane jest całe MODEL_GROUPS.
        weight: domyślna waga load balancingu, nadpisywana przez
            default_litellm_params/per-wersję jeśli tam zdefiniowana.
        environ: własne środowisko zamiast os.environ (np. w testach).
        skip_missing: pomiń modele providerów bez kluczy zamiast rzucać
            MissingApiKeysError.
        as_env_refs: zamiast wartości kluczy wstaw odwołania
            "os.environ/NAZWA_ZMIENNEJ" (format LiteLLM proxy) — config
            nie zawiera wtedy sekretów. Tylko z kluczami ze środowiska
            (api_keys=None).

    Returns:
        Lista dictów w formacie litellm.Router(model_list=...).

    Example:
        >>> from llm_models import build_model_list
        >>> from litellm import Router
        >>> router = Router(model_list=build_model_list())  # klucze z env
    """
    if as_env_refs and api_keys is not None:
        raise ValueError("as_env_refs działa tylko z kluczami ze środowiska (api_keys=None).")

    groups = groups if groups is not None else MODEL_GROUPS
    model_list: list[dict] = []
    keys_cache: dict[str, list[str] | None] = {}

    def keys_for(provider: str) -> list[str] | None:
        if provider not in keys_cache:
            if isinstance(api_keys, list):
                keys_cache[provider] = api_keys
            elif isinstance(api_keys, dict) and api_keys.get(provider):
                keys_cache[provider] = api_keys[provider]
            else:
                try:
                    if as_env_refs:
                        names = load_api_key_names(provider, environ)
                        keys_cache[provider] = [f"os.environ/{n}" for n in names]
                    else:
                        keys_cache[provider] = load_api_keys(provider, environ)
                except MissingApiKeysError:
                    if not skip_missing:
                        raise
                    keys_cache[provider] = None
        return keys_cache[provider]

    for model_name, group_config in groups.items():
        versions = group_config["versions"]
        default_params = group_config.get("default_litellm_params", {})

        for raw_version in versions:
            model, version_params = _normalize_version(raw_version)
            keys = keys_for(provider_of(model))
            if not keys:
                continue

            for key in keys:
                model_list.append(
                    {
                        "model_name": model_name,
                        "litellm_params": {
                            "model": model,
                            "api_key": key,
                            "weight": weight,
                            **default_params,
                            **version_params,
                        },
                    }
                )

    return model_list


def build_router(
    api_keys: ApiKeys = None,
    groups: dict[str, dict] | None = None,
    weight: int = 1,
    *,
    environ: Mapping[str, str] | None = None,
    skip_missing: bool = False,
    **router_kwargs: Any,
):
    """
    Tworzy litellm.Router z model_list zbudowanego z rejestru.

    Wymaga extras `litellm`.

    Args:
        api_keys, groups, weight, environ, skip_missing: jak w
            `build_model_list` (domyślnie klucze ze zmiennych środowiska).
        **router_kwargs: dodatkowe argumenty Routera, np. num_retries=3,
            routing_strategy="simple-shuffle", fallbacks=[...].
    """
    from litellm import Router

    model_list = build_model_list(
        api_keys=api_keys,
        groups=groups,
        weight=weight,
        environ=environ,
        skip_missing=skip_missing,
    )
    return Router(model_list=model_list, **router_kwargs)


_SHARED_ROUTER = None


def get_shared_router():
    """
    Leniwy, współdzielony w procesie Router zbudowany z całego rejestru
    i kluczy ze zmiennych środowiskowych. Providerzy bez kluczy są
    pomijani. Dzięki jednemu Routerowi kilka modeli dzieli stan limitów
    (rpm/tpm) i cooldownów kluczy.
    """
    global _SHARED_ROUTER
    if _SHARED_ROUTER is None:
        _SHARED_ROUTER = build_router(skip_missing=True)
    return _SHARED_ROUTER


def clear_shared_router() -> None:
    """Czyści cache współdzielonego Routera (np. w testach)."""
    global _SHARED_ROUTER
    _SHARED_ROUTER = None
