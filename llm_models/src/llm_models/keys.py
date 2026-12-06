"""
Ładowanie kluczy API ze zmiennych środowiskowych (np. wstrzykniętych
przez `doppler run -- ...`).

Konwencja nazw: `{PROVIDER}_API_KEY{N}`, np. GEMINI_API_KEY1,
GEMINI_API_KEY2, GROQ_API_KEY1. Akceptowana jest też zmienna bez numeru
(GEMINI_API_KEY). Numery nie muszą być ciągłe.

Nic tu nie jest czytane przy imporcie — tylko przy wywołaniu funkcji.
"""

from __future__ import annotations

import os
import re
from collections.abc import Mapping


class MissingApiKeysError(RuntimeError):
    """Brak kluczy API dla danego providera w zmiennych środowiskowych."""


def provider_of(model: str) -> str:
    """
    Provider z nazwy modelu litellm: "gemini/gemini-3.6-flash" -> "gemini".
    Model bez prefiksu traktowany jest jak "openai" (zachowanie litellm).
    """
    return model.split("/", 1)[0].lower() if "/" in model else "openai"


def _matching_vars(provider: str, env: Mapping[str, str]) -> list[tuple[str, str]]:
    """Posortowane (nazwa, wartość) zmiennych {PROVIDER}_API_KEY{N} z niepustą wartością."""
    base = f"{provider.upper()}_API_KEY"
    pattern = re.compile(rf"^{re.escape(base)}(\d*)$")

    found: list[tuple[int, str, str]] = []
    for name, value in env.items():
        match = pattern.match(name)
        if match and value.strip():
            number = int(match.group(1)) if match.group(1) else 0
            found.append((number, name, value.strip()))

    found.sort()
    return [(name, value) for _, name, value in found]


def _missing(provider: str) -> MissingApiKeysError:
    base = f"{provider.upper()}_API_KEY"
    return MissingApiKeysError(
        f"Brak kluczy API dla providera {provider!r}: "
        f"ustaw zmienne {base}1, {base}2, ... (lub {base})."
    )


def load_api_key_names(
    provider: str,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    """
    Zwraca NAZWY zmiennych z kluczami providera (bez wartości), w tej
    samej kolejności co `load_api_keys`. Pomija zmienne z tą samą
    wartością co wcześniejsza (duplikaty).

    Raises:
        MissingApiKeysError: gdy nie znaleziono żadnego klucza.

    Example:
        >>> load_api_key_names("gemini")
        ['GEMINI_API_KEY1', 'GEMINI_API_KEY2']
    """
    env = os.environ if environ is None else environ
    seen: set[str] = set()
    names: list[str] = []
    for name, value in _matching_vars(provider, env):
        if value not in seen:
            seen.add(value)
            names.append(name)
    if not names:
        raise _missing(provider)
    return names


def load_api_keys(
    provider: str,
    environ: Mapping[str, str] | None = None,
) -> list[str]:
    """
    Zwraca listę kluczy API providera, posortowaną: najpierw zmienna bez
    numeru, potem numerowane rosnąco. Puste wartości i duplikaty są
    pomijane.

    Args:
        provider: nazwa providera, np. "gemini" (wielkość liter bez znaczenia).
        environ: opcjonalnie własne środowisko (domyślnie os.environ).

    Raises:
        MissingApiKeysError: gdy nie znaleziono żadnego klucza.

    Example:
        >>> load_api_keys("gemini")  # GEMINI_API_KEY1, GEMINI_API_KEY2, ...
        ['key-1', 'key-2']
    """
    env = os.environ if environ is None else environ
    keys = list(dict.fromkeys(value for _, value in _matching_vars(provider, env)))
    if not keys:
        raise _missing(provider)
    return keys
