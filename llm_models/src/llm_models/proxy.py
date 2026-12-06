"""
Konfiguracja i uruchomienie LiteLLM proxy z rejestru modeli.

Proxy wystawia grupy z MODEL_GROUPS jako modele zgodne z API OpenAI
(np. `model="gemini-flash"`), z rotacją kluczy, ponowieniami, cooldownem
i fallbackami. Dzięki temu narzędzia, które umieją tylko "własny endpoint
OpenAI" (np. GPT Researcher), korzystają z całego Twojego Routera.

Wygenerowany config NIE zawiera sekretów — klucze są odwołaniami
`os.environ/GEMINI_API_KEY1` i proxy czyta je z własnego środowiska.

Wymaga extras `proxy`: pip install "llm-models[proxy]"

Użycie:
    doppler run -- uv run llm-models-proxy --port 4000

Proxy wymaga klucza głównego: ustaw LITELLM_MASTER_KEY (wartość zaczynająca
się od "sk-"). Klienci podają go jako api_key (np. OPENAI_API_KEY).
Tylko do lokalnych testów można użyć --no-auth (wyłącznie z hostem 127.0.0.1).
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .litellm_export import build_model_list
from .registry import MODEL_GROUPS

DEFAULT_ROUTER_SETTINGS: dict[str, Any] = {
    "num_retries": 3,
    "allowed_fails": 2,
    "cooldown_time": 30,
}


def build_proxy_config(
    groups: dict[str, dict] | None = None,
    weight: int = 1,
    *,
    environ: Mapping[str, str] | None = None,
    skip_missing: bool = True,
    router_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """
    Buduje słownik konfiguracji LiteLLM proxy (gotowy do zapisu jako YAML).

    - `model_list`: jak `build_model_list`, ale klucze jako odwołania
      `os.environ/NAZWA` (bez sekretów w configu),
    - `router_settings`: domyślne retry/cooldown + fallbacki z pól
      `fallback_to` w rejestrze (tylko do grup obecnych w model_list).

    Args:
        groups: podzbiór MODEL_GROUPS (domyślnie całość).
        weight: domyślna waga load balancingu.
        environ: własne środowisko zamiast os.environ.
        skip_missing: pomiń providerów bez kluczy (domyślnie tak).
        router_settings: nadpisuje/uzupełnia domyślne ustawienia Routera.
    """
    groups = groups if groups is not None else MODEL_GROUPS
    model_list = build_model_list(
        groups=groups,
        weight=weight,
        environ=environ,
        skip_missing=skip_missing,
        as_env_refs=True,
    )
    available = {entry["model_name"] for entry in model_list}

    fallbacks = [
        {name: [cfg["fallback_to"]]}
        for name, cfg in groups.items()
        if name in available
        and cfg.get("fallback_to") in available
        and cfg["fallback_to"] != name
    ]

    settings = dict(DEFAULT_ROUTER_SETTINGS)
    if fallbacks:
        settings["fallbacks"] = fallbacks
    settings.update(router_settings or {})

    return {"model_list": model_list, "router_settings": settings}


def write_proxy_config(path: str | Path, **kwargs: Any) -> Path:
    """Zapisuje `build_proxy_config(**kwargs)` jako YAML (wymaga pyyaml)."""
    import yaml

    path = Path(path)
    path.write_text(
        yaml.safe_dump(build_proxy_config(**kwargs), sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return path


def _find_litellm() -> str:
    """Szuka polecenia `litellm` obok interpretera (to samo venv), potem w PATH."""
    local = Path(sys.executable).parent / "litellm"
    if local.exists():
        return str(local)
    found = shutil.which("litellm")
    if found:
        return found
    raise SystemExit(
        "Nie znaleziono polecenia `litellm`. Zainstaluj: pip install 'llm-models[proxy]'"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """
    CLI: `llm-models-proxy [--host H] [--port P] [--print-config] [-- dodatkowe opcje litellm]`.
    """
    parser = argparse.ArgumentParser(
        prog="llm-models-proxy",
        description="Uruchamia LiteLLM proxy zbudowane z rejestru llm_models "
        "(klucze z PROVIDER_API_KEY{N}).",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=4000)
    parser.add_argument(
        "--print-config",
        action="store_true",
        help="wypisz wygenerowany config YAML i zakończ (nie uruchamia proxy)",
    )
    parser.add_argument(
        "--no-auth",
        action="store_true",
        help="uruchom bez klucza głównego (tylko lokalnie, host 127.0.0.1)",
    )
    args, extra = parser.parse_known_args(argv)
    extra = [a for a in extra if a != "--"]

    import yaml

    config = build_proxy_config()
    if not config["model_list"]:
        raise SystemExit(
            "Brak kluczy API w środowisku (np. GEMINI_API_KEY1) — nie ma czego wystawić."
        )
    text = yaml.safe_dump(config, sort_keys=False, allow_unicode=True)

    if args.print_config:
        print(text)
        return 0

    env = dict(os.environ)
    if args.no_auth:
        if args.host not in ("127.0.0.1", "localhost"):
            raise SystemExit("--no-auth jest dozwolone tylko z --host 127.0.0.1.")
        env["LITELLM_DANGEROUSLY_PERMIT_WEAK_OR_UNSET_MASTER_KEY"] = "true"
    elif not env.get("LITELLM_MASTER_KEY"):
        raise SystemExit(
            "Ustaw LITELLM_MASTER_KEY (np. sk-<losowy ciąg>, najlepiej w Dopplerze) — "
            "to klucz, który klienci podają jako api_key. "
            "Do lokalnych testów możesz użyć --no-auth."
        )

    with tempfile.TemporaryDirectory() as tmp:
        config_path = Path(tmp) / "litellm_config.yaml"
        config_path.write_text(text, encoding="utf-8")
        cmd = [
            _find_litellm(),
            "--config", str(config_path),
            "--host", args.host,
            "--port", str(args.port),
            *extra,
        ]
        return subprocess.call(cmd, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
