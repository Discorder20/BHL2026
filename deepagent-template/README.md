# agent-app (Deep Agents SDK template)

Szablon lokalnego projektu na `deepagents` (pętla agenta, todo, system plików, subagenci, skills, pamięć).
Wyodrębniony z kursu LangChain Academy "Deep Agents".

## Start
```bash
cp .env.example .env        # uzupełnij klucz modelu
uv sync                     # opcjonalnie: --extra search --extra mcp --extra interpreter
uv run langgraph dev        # serwer + Studio, API na http://127.0.0.1:2024
uv run python scripts/call_agent_api.py "Twoje zadanie"
uv run pytest
```

## UI (opcjonalnie)
`agent-chat-ui/` to czat w Next.js (fork `langchain-ai/agent-chat-ui`, bez elementów sandboxa z kursu). Łączy się z `langgraph dev`.
```bash
# terminal 1
uv run langgraph dev
# terminal 2 (wymaga Node + pnpm)
./agent-chat-ui/start.sh    # http://localhost:3000
```
Konfiguracja w `agent-chat-ui/.env.local` (tworzony z `.env.local.example`): `NEXT_PUBLIC_API_URL=http://localhost:2024`, `NEXT_PUBLIC_ASSISTANT_ID=agent`.
Bez własnego UI możesz użyć LangGraph Studio, które otwiera `langgraph dev`.

## Struktura
| Ścieżka | Rola |
|---|---|
| `src/agent_app/agent.py` | Składanie agenta (`graph` serwowany przez langgraph) |
| `src/agent_app/models.py` | Modele z env (`MODEL`, `STRONG_MODEL`) |
| `src/agent_app/prompts.py` | Prompty |
| `src/agent_app/subagents.py` | Definicje subagentów |
| `src/agent_app/tools/` | Własne narzędzia |
| `agent-chat-ui/` | Opcjonalny frontend czatu (Next.js) |
| `src/agent_app/workspace/` | Korzeń backendu plikowego: `AGENTS.md` (pamięć), `skills/`, `outputs/` |

## Jak rozszerzać
- **Narzędzie:** dodaj `@tool` w `tools/` i wpisz do `BASE_TOOLS`.
- **Subagent:** dodaj dict w `build_subagents()`; `interrupt_on` daje bramkę human-in-the-loop.
- **Skill:** nowy katalog `workspace/skills/<nazwa>/SKILL.md` (frontmatter `name`, `description`).
- **Zmiana modelu:** `MODEL=groq:openai/gpt-oss-120b` w `.env` (+ odpowiednia paczka providera).
- **MCP:** `uv sync --extra mcp`, narzędzia pobierz `MultiServerMCPClient` i zamień `graph` na asynchroniczną fabrykę (`make_graph`), jak w kursie (`m5/sales_assistant`).

`FilesystemBackend` z `virtual_mode=True` ogranicza agenta do `workspace/`.
