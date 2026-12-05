# Agents

Oba agenty używają wspólnego `pyproject.toml`, `uv.lock`, `.venv`, `.env` i `shared_models.py` w tym katalogu.

Z katalogu repozytorium zainstaluj zależności raz:

```bash
uv sync --project agents --extra mcp
```

Po synchronizacji wybierz ścieżkę pasującą do bieżącego katalogu.

```bash
# z katalogu repozytorium:
cd agents/excel-agent
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json
```

```bash
# jeśli jesteś już w agents/:
cd excel-agent
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json
```

Dla template'u użyj analogicznie:

```bash
# z katalogu repozytorium:
cd agents/deepagent-template
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json
```

```bash
# jeśli jesteś już w agents/:
cd deepagent-template
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json
```

Oba projekty korzystają ze wspólnego `agents/.env` i `agents/shared_models.py`. Jeśli `.env` nie istnieje, utwórz go z `agents/.env.example`. Nie twórz osobnych `.env` w podkatalogach agentów.

## Wspólny chat UI

Uruchom backend wybranego agenta w pierwszym terminalu. W drugim, z katalogu repozytorium:

```bash
cd agents/agent-chat-ui
./start.sh
```

UI uruchomi się pod `http://localhost:3000`; domyślnie łączy się z backendem na `http://localhost:2024`. Skrypt utworzy `.env.local` z przykładu i zainstaluje zależności UI, jeśli ich brakuje. Wymaga Node.js oraz `pnpm` lub Corepack.

## JetBrains Air (ACP)

Z katalogu repozytorium wygeneruj konfigurację ACP. Skrypt zachowuje pozostałe
serwery, tworzy kopię istniejącego pliku i zapisuje też przykład konfiguracji:

```bash
uv run --project agents python agents/ui-agent/scripts/install_acp.py
```

W JetBrains Air agent „Crisis Radio & UI Agent (BHL2026)” korzysta z istniejącego
serwera ACP radia i narzędzi do zarządzania widokiem UI. Zależność ACP jest
dostępna przez `--extra radio`, a stdout serwera pozostaje zarezerwowany dla
protokołu JSON-RPC.
