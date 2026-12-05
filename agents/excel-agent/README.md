# agent-app (Deep Agents SDK template)

Szablon lokalnego projektu na `deepagents` (pętla agenta, todo, system plików, subagenci, skills, pamięć).
Wyodrębniony z kursu LangChain Academy "Deep Agents".

## Start
```bash
# z katalogu repozytorium, tylko przy pierwszym uruchomieniu
uv sync --project agents --extra mcp
# z katalogu repozytorium:
cd agents/excel-agent
# jeśli brakuje wspólnego agents/.env, utwórz go z agents/.env.example
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json
PYTHONPATH=src:.. uv run --project .. python scripts/call_agent_api.py "Twoje zadanie"
PYTHONPATH=src:.. uv run --project .. pytest
```

## UI (opcjonalnie)
`../agent-chat-ui/` to wspólny czat w Next.js (fork `langchain-ai/agent-chat-ui`, bez elementów sandboxa z kursu). Łączy się z `langgraph dev`.
```bash
# terminal 1
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json
# terminal 2 (wymaga Node + pnpm lub Corepack)
cd ../agent-chat-ui && ./start.sh    # http://localhost:3000
```
Konfiguracja w `../agent-chat-ui/.env.local` (tworzony z `.env.local.example`): `NEXT_PUBLIC_API_URL=http://localhost:2024`, `NEXT_PUBLIC_ASSISTANT_ID=agent`.
Bez własnego UI możesz użyć LangGraph Studio, które otwiera `langgraph dev`.

## Struktura
| Ścieżka | Rola |
|---|---|
| `src/agent_app/agent.py` | Składanie agenta (`graph` serwowany przez langgraph) |
| `../shared_models.py` | Wspólne modele z `agents/.env` |
| `src/agent_app/prompts.py` | Prompty |
| `src/agent_app/subagents.py` | Definicje subagentów |
| `src/agent_app/tools/` | Własne narzędzia |
| `../agent-chat-ui/` | Wspólny frontend czatu (Next.js) |
| `src/agent_app/workspace/` | Korzeń backendu plikowego: `AGENTS.md` (pamięć), `skills/`, `outputs/` |
| `workbooks/` | Pliki Excela udostępniane agentowi przez MCP |

## Jak rozszerzać
- **Narzędzie:** dodaj `@tool` w `tools/` i wpisz do `BASE_TOOLS`.
- **Subagent:** dodaj dict w `build_subagents()`; `interrupt_on` daje bramkę human-in-the-loop.
- **Skill:** nowy katalog `workspace/skills/<nazwa>/SKILL.md` (frontmatter `name`, `description`).
- **Zmiana modelu:** `MODEL=groq:openai/gpt-oss-120b` w `agents/.env` (+ odpowiednia paczka providera).
- **Excel MCP:** wymagane `uv` w `PATH`; wspólne zależności i `.venv` są w `agents/`. LangGraph automatycznie uruchomi `uvx excel-mcp-server stdio --allow-dir ./workbooks`; włóż skoroszyty do `workbooks/`. Serwer MCP dostaje dostęp tylko do tego katalogu.

`FilesystemBackend` z `virtual_mode=True` ogranicza agenta do `workspace/`.
