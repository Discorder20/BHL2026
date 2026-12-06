"""
Rejestr grup modeli LLM.

Jedno źródło prawdy dla wszystkich projektów korzystających z tych modeli.
Klucz słownika to logiczna nazwa grupy (używana jako `model_name` w
konfiguracji litellm.Router).

Każda grupa ma:
- `versions`: listę konkretnych wersji modeli. Element może być:
  - stringiem (np. "gemini/gemini-3.5-flash") — używa tylko
      `default_litellm_params` grupy,
- dictem {"model": "...", **overrides} — pozwala nadpisać/dodać
      parametry tylko dla tej jednej wersji (np. "order" do ustalenia
      priorytetu w Routerze: niższa wartość = próbowana pierwsza).
      Wersja z własnym "api_key" (np. serwer lokalny) nie szuka kluczy
      w zmiennych środowiskowych — patrz szablony na końcu pliku.
- `kind` (opcjonalne): "chat" (domyślnie), "audio" (transkrypcja) albo
  "embedding" — grupy nie-czatowe są pomijane przez `get_langchain_models`.
- `fallback_to` (opcjonalne): nazwa innej grupy, na którą LiteLLM proxy
  przełączy się, gdy ta grupa zawiedzie (używane przez `llm_models.proxy`).
- `default_litellm_params`: parametry wspólne dla wszystkich wersji
  w grupie (np. rpm/tpm), nadpisywane przez parametry per-wersję.
- `model_info` (opcjonalne): metadane grupy dla Routera, np.
  `max_input_tokens` (okno kontekstu) i `max_output_tokens`. Nie są
  limitem po stronie providera — służą do pre-call checks i fallbacków
  przy przekroczeniu kontekstu.

Limity dzienne (rpd/tpd) nie są obsługiwane przez Router litellm, dlatego
podajemy je tylko w komentarzach.
"""

MODEL_GROUPS: dict[str, dict] = {
    "gemini-flash-lite": {
        "versions": [
            "gemini/gemini-3.1-flash-lite",
            "gemini/gemini-3.5-flash-lite",
        ],
        "default_litellm_params": {
            "rpm": 15,
            "tpm": 250_000,
        },
    },
    "gemini-flash": {
        "fallback_to": "gemini-flash-lite",
        "versions": [
            "gemini/gemini-3.6-flash",
            "gemini/gemini-3.8-flash",
        ],
        "default_litellm_params": {
            "rpm": 5,
            "tpm": 250_000,
        },
    },
    "gemini-2.5-flash": {
        "versions": ["gemini/gemini-2.5-flash"],
        "default_litellm_params": {
            "rpm": 5,
            "tpm": 250_000,
        },
    },
    "gemini-2.5-flash-lite": {
        "versions": ["gemini/gemini-2.5-flash-lite"],
        "default_litellm_params": {
            "rpm": 10,
            "tpm": 250_000,
        },
    },
    # Gemma 4 przez Gemini API (ID z dokumentacji Google: gemma-4-31b-it,
    # gemma-4-26b-a4b-it). Limity per model: 30 rpm, 16K tpm.
    "gemma-4": {
        "versions": [
            "gemini/gemma-4-31b-it",
            "gemini/gemma-4-26b-a4b-it",
        ],
        "default_litellm_params": {
            "rpm": 30,
            "tpm": 16_000,
        },
    },
    # Transkrypcja przez Gemini (LiteLLM: /v1/audio/transcriptions).
    "gemini-transcribe": {
        "kind": "audio",
        "versions": ["gemini/gemini-3.5-transcribe"],
        "default_litellm_params": {
            "rpm": 3,
            "tpm": 10_000,
        },
    },
    # Embeddingi (Router.embedding / endpoint /v1/embeddings w proxy).
    # UWAGA: ID "gemini-embedding-001" to założenie (odpowiednik
    # "Gemini Embedding 1" z panelu) — sprawdź w AI Studio, zanim użyjesz.
    "gemini-embedding": {
        "kind": "embedding",
        "versions": ["gemini/gemini-embedding-001"],
        "default_litellm_params": {
            "rpm": 100,
            "tpm": 30_000,
        },
    },
    "whisper": {
        "kind": "audio",
        "versions": [
            {"model": "groq/whisper-large-v3", "order": 1},
            {"model": "groq/whisper-large-v3-turbo", "order": 2},
        ],
        "default_litellm_params": {
            "rpm": 20,
        },
    },
    # --- Groq ---
    # Limity z panelu: rpm / rpd / tpm / tpd. Router używa tylko rpm i tpm,
    # dzienne (rpd/tpd) są w komentarzach przy grupach.

    # Klasyfikatory prompt-injection. rpd 14.4K, tpd 500K.
    "llama-prompt-guard-22m": {
        "versions": ["groq/meta-llama/llama-prompt-guard-2-22m"],
        "default_litellm_params": {
            "rpm": 30,
            "tpm": 15_000,
        },
    },
    "llama-prompt-guard-86m": {
        "versions": ["groq/meta-llama/llama-prompt-guard-2-86m"],
        "default_litellm_params": {
            "rpm": 30,
            "tpm": 15_000,
        },
    },
    # rpd 1K, tpd 200K.
    "gpt-oss-120b": {
        "versions": ["groq/openai/gpt-oss-120b"],
        "default_litellm_params": {
            "rpm": 30,
            "tpm": 8_000,
        },
    },
    "gpt-oss-20b": {
        "versions": ["groq/openai/gpt-oss-20b"],
        "default_litellm_params": {
            "rpm": 30,
            "tpm": 8_000,
        },
    },
    # rpd 1K, tpd 200K.
    "gpt-oss-safeguard-20b": {
        "versions": ["groq/openai/gpt-oss-safeguard-20b"],
        "default_litellm_params": {
            "rpm": 3,
            "tpm": 2_000,
        },
    },
    # rpd 1K, tpd 200K.
    "qwen3.8-27b": {
        "versions": ["groq/qwen/qwen3.8-27b"],
        "default_litellm_params": {
            "rpm": 30,
            "tpm": 8_000,
        },
    },

    # --- OpenRouter (Gemma) ---
    # Wymaga OPENROUTER_API_KEY w środowisku. Dla wariantów ":free" na
    # OpenRouter upewnij się, że w ustawieniach konta włączono zezwolenie
    # na darmowe endpointy / logowanie przez dostawców. Limity rpm/tpm
    # dopasuj do swojego tieru na OpenRouter.
    "openrouter-gemma-4": {
        "fallback_to": "openrouter-gemma-3",
        "versions": [
            {"model": "openrouter/google/gemma-4-31b-it:free", "order": 1},
            {"model": "openrouter/google/gemma-4-26b-a4b-it:free", "order": 2},
            {"model": "openrouter/google/gemma-4-31b-it", "order": 3},
            {"model": "openrouter/google/gemma-4-26b-a4b-it", "order": 4},
        ],
        "default_litellm_params": {
            "rpm": 20,
            "tpm": 100_000,
        },
    },
    "openrouter-gemma-3": {
        "versions": [
            {"model": "openrouter/google/gemma-3-27b-it:free", "order": 1},
            {"model": "openrouter/google/gemma-3-12b-it:free", "order": 2},
            {"model": "openrouter/google/gemma-3-4b-it:free", "order": 3},
            {"model": "openrouter/google/gemma-3-27b-it", "order": 4},
            {"model": "openrouter/google/gemma-3-12b-it", "order": 5},
        ],
        "default_litellm_params": {
            "rpm": 20,
            "tpm": 100_000,
        },
    },
    "openrouter-gemma-2": {
        "versions": [
            {"model": "openrouter/google/gemma-2-27b-it:free", "order": 1},
            {"model": "openrouter/google/gemma-2-9b-it:free", "order": 2},
            {"model": "openrouter/google/gemma-2-27b-it", "order": 3},
        ],
        "default_litellm_params": {
            "rpm": 20,
            "tpm": 100_000,
        },
    },

    # --- Modele lokalne (szablony) ---
    # Odkomentuj i dopasuj. Wymagają: (1) działającego serwera Ollama,
    # (2) obsługi "api_key" w wersji w litellm_export.build_model_list
    #     (bez tego provider "ollama_chat" szuka OLLAMA_CHAT_API_KEY1),
    # (3) model_name pobranego wcześniej: `ollama pull <tag>`.
    # api_base:
    #   - proxy w Dockerze, Ollama na hoście: http://host.docker.internal:11434
    #     (+ extra_hosts: "host.docker.internal:host-gateway" w compose,
    #      Ollama z OLLAMA_HOST=0.0.0.0),
    #   - bez Dockera: http://localhost:11434,
    #   - Ollama jako kontener w sieci llm-net: http://ollama:11434.
    # "api_key" to atrapa — serwer lokalny jej nie sprawdza.
    #
    # Gemma lokalnie (tag z biblioteki Ollamy, np. "gemma3:4b"):
    # "local-gemma": {
    #     "versions": [
    #         {
    #             "model": "ollama_chat/gemma3:4b",
    #             "api_base": "http://host.docker.internal:11434",
    #             "api_key": "local",
    #         },
    #     ],
    #     "default_litellm_params": {},
    # },
    #
    # Qwen lokalnie (np. "qwen3:4b"):
    # "local-qwen": {
    #     "versions": [
    #         {
    #             "model": "ollama_chat/qwen3:4b",
    #             "api_base": "http://host.docker.internal:11434",
    #             "api_key": "local",
    #         },
    #     ],
    #     "default_litellm_params": {},
    # },
    #
    # Dowolny model Ollamy (ogólny szablon — podmień <tag>):
    # "local-ollama": {
    #     "versions": [
    #         {
    #             "model": "ollama_chat/<tag>",
    #             "api_base": "http://host.docker.internal:11434",
    #             "api_key": "local",
    #         },
    #     ],
    #     "default_litellm_params": {},
    # },
    #
    # Wariant przez endpoint zgodny z OpenAI (Ollama/vLLM/llama.cpp/LM Studio):
    # "local-openai-compat": {
    #     "versions": [
    #         {
    #             "model": "openai/<nazwa-modelu-na-serwerze>",
    #             "api_base": "http://host.docker.internal:11434/v1",
    #             "api_key": "local",
    #         },
    #     ],
    #     "default_litellm_params": {},
    # },
}