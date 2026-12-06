# llm_models

Współdzielony rejestr modeli LLM — jedno źródło prawdy dla wszystkich
projektów, żeby nie aktualizować listy modeli ręcznie w każdym repo
osobno.

## Instalacja

Extras: `litellm` (Router), `langchain` (litellm + langchain-litellm) i
`proxy` (litellm[proxy] + pyyaml).
Sam rejestr (`MODEL_GROUPS`) nie ma żadnych zależności.

### uv (zalecane)

```bash
# przypięta wersja
uv add "llm-models[langchain] @ git+https://gitlab.com/krutkow2/llm_models.git@v0.5.0"

# bez LangChaina
uv add "llm-models[litellm] @ git+https://gitlab.com/krutkow2/llm_models.git@v0.5.0"

# repo prywatne (SSH)
uv add "llm-models[langchain] @ git+ssh://git@gitlab.com/krutkow2/llm_models.git@v0.5.0"
```

Aktualizacja po zmianach w rejestrze (przy zależności z tagiem najpierw
zmień tag w `pyproject.toml` projektu):

```bash
uv lock --upgrade-package llm-models && uv sync
```

Lokalny development (zmiany widoczne od razu, przed commitem wróć do wersji z gita):

```bash
uv add --editable ../llm_models
```

### pip

```bash
pip install "llm-models[langchain] @ git+https://gitlab.com/krutkow2/llm_models.git@v0.5.0"
```

Do developmentu biblioteki (z testami):

```bash
uv sync          # tworzy .venv, instaluje grupę dev (pytest, litellm, langchain)
```

## Klucze API (Doppler / zmienne środowiskowe)

Klucze są czytane ze zmiennych `{PROVIDER}_API_KEY{N}`, gdzie provider to
prefiks nazwy modelu w litellm (`gemini/...` → `GEMINI`, `groq/...` → `GROQ`):

```
GEMINI_API_KEY1=...
GEMINI_API_KEY2=...
GROQ_API_KEY1=...
```

Zmienna bez numeru (`GEMINI_API_KEY`) też jest akceptowana, numery nie muszą
być ciągłe. Biblioteka nie zna Dopplera — wystarczy, że wstrzyknie zmienne:

```bash
doppler run -- uv run python main.py
```

```python
from llm_models import load_api_keys, build_router, get_shared_router

load_api_keys("gemini")      # ["key1", "key2", ...]
router = build_router()      # klucze z env, wszystkie grupy
router = get_shared_router() # jeden Router na proces, providerzy bez kluczy pomijani
```

Brak kluczy daje czytelny `MissingApiKeysError` (z nazwą oczekiwanej
zmiennej). Klucze można też podać ręcznie: `api_keys={"gemini": [...], "groq": [...]}`
(per provider) albo listą (te same klucze dla wszystkich modeli).

## LiteLLM proxy (dla narzędzi z "własnym endpointem OpenAI")

Proxy wystawia grupy z rejestru jako modele zgodne z API OpenAI, z rotacją
kluczy, ponowieniami, cooldownem i fallbackami (`fallback_to` w rejestrze).
Config jest generowany z rejestru i **nie zawiera sekretów** — klucze to
odwołania `os.environ/GEMINI_API_KEY1`, które proxy czyta ze swojego środowiska.

```bash
uv add "llm-models[proxy] @ git+ssh://git@gitlab.com/krutkow2/llm_models.git@v0.5.0"

# LITELLM_MASTER_KEY (zaczyna się od "sk-") to klucz, który podają klienci
doppler run -- uv run llm-models-proxy --port 4000

uv run llm-models-proxy --print-config   # podgląd configu i koniec
uv run llm-models-proxy --no-auth        # tylko lokalne testy, host 127.0.0.1
```

Wymagane zmienne: `GEMINI_API_KEY1`... (i inne wg providerów w rejestrze)
oraz `LITELLM_MASTER_KEY`. Domyślnie nasłuchuje na 127.0.0.1:4000.
Dodatkowe opcje przekaż do litellm po `--`.

Użycie z klienta (OpenAI SDK, GPT Researcher itd.):

```
OPENAI_BASE_URL=http://localhost:4000
OPENAI_API_KEY=<wartość LITELLM_MASTER_KEY>
FAST_LLM=openai:gemini-flash-lite
SMART_LLM=openai:gemini-flash
STRATEGIC_LLM=openai:gemini-flash
```

W kodzie: `from llm_models import build_proxy_config` zwraca słownik configu;
`write_proxy_config("litellm_config.yaml")` (z `llm_models.proxy`) zapisuje YAML.

## Użycie

### Surowy rejestr

```python
from llm_models import MODEL_GROUPS

print(MODEL_GROUPS)
# {
#     "gemini-flash-lite": ["gemini/gemini-3.1-flash-lite"],
#     "gemini-flash": ["gemini/gemini-3.5-flash", ...],
# }
```

### Konfiguracja pod litellm.Router

```python
from litellm import Router
from llm_models import build_model_list

api_keys = ["key1", "key2", "key3"]

router = Router(model_list=build_model_list(api_keys))
```

Każda wersja modelu w każdej grupie zostanie powielona dla każdego
podanego klucza API, co pozwala Routerowi na load balancing pomiędzy
kluczami.

### Tylko wybrana grupa

```python
from llm_models import build_model_list, MODEL_GROUPS

only_lite = build_model_list(
    api_keys=api_keys,
    groups={"gemini-flash-lite": MODEL_GROUPS["gemini-flash-lite"]},
)
```

### Gotowy model LangChain

```python
from llm_models.langchain_export import get_langchain_model

llm = get_langchain_model("gemini-flash", temperature=0)  # klucze z env
chain = prompt | llm | StrOutputParser()
```

Wiele modeli na wspólnym Routerze:

```python
from llm_models.langchain_export import get_langchain_models

models = get_langchain_models(temperature=0)  # tylko grupy czatowe
llm = models["gemini-flash"]
```

Grupy z `"kind": "audio"` w rejestrze (np. `whisper`) są pomijane.
Wymaga extras `langchain`.

## Struktura

```
src/llm_models/
  registry.py          # MODEL_GROUPS — jedno źródło prawdy
  keys.py              # load_api_keys — klucze z env (PROVIDER_API_KEY{N})
  litellm_export.py    # build_model_list, build_router, get_shared_router
  proxy.py             # build_proxy_config + CLI llm-models-proxy
  langchain_export.py  # get_langchain_model(s) — wymaga extras `langchain`
```

## Grupy w rejestrze

| Grupa | Rodzaj | Modele |
|---|---|---|
| `gemini-flash-lite` | chat | 3.1 / 3.5 flash-lite |
| `gemini-flash` | chat | 3.6 / 3.8 flash (fallback → `gemini-flash-lite`) |
| `gemini-2.5-flash` | chat | 2.5 flash |
| `gemini-2.5-flash-lite` | chat | 2.5 flash-lite |
| `gemma-4` | chat | gemma-4-31b-it, gemma-4-26b-a4b-it |
| `gemini-transcribe` | audio | gemini-3.5-transcribe |
| `gemini-embedding` | embedding | gemini-embedding-001 (ID do potwierdzenia) |
| `whisper` | audio | groq whisper-large-v3 / turbo |

Nie ma w rejestrze: Antigravity (agent z Interactions API, nie model czatu),
modele Live API, TTS, obrazowe, Robotics ER — wymagają innych wywołań niż
Router czatowy albo nie mają potwierdzonych ID.

## Dodawanie nowych modeli

Edytuj `llm_models/registry.py`, dodaj wersję do istniejącej grupy albo
nową grupę, zbumpuj wersję w `pyproject.toml` i `__init__.py` (oraz opcjonalnie `fallback_to` dla grupy), zrób commit + tag.
Projekty klienckie aktualizują się przez `uv lock --upgrade-package llm-models`
(albo zmieniają tag `@vX.Y.Z` w zależności).

## Testy

```bash
uv run pytest
```
