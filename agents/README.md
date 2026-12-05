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

W JetBrains Air agent „Crisis Radio & UI Agent (BHL2026)” korzysta z narzędzi UI,
pamięci i danych radia. `deepagents-acp` jest zależnością projektu,
a stdout serwera pozostaje zarezerwowany dla protokołu JSON-RPC.

## Docker Compose

Z katalogu głównego repozytorium skopiuj przykładową konfigurację tylko wtedy,
gdy nie masz jeszcze `agents/.env`, uzupełnij klucze modelu i uruchom dashboard:

```bash
test -f agents/.env || cp agents/.env.example agents/.env
docker compose up --build
```

Otwórz `http://localhost:3000`. Compose uruchamia backend radia na porcie 2025,
backend czatu na 2024 i frontend. Baza oraz nagrania są współdzielone z
`agents/radio-agent/data`, więc pozostają na dysku po zatrzymaniu kontenerów.
TTS jest domyślnie wyłączony, bo kontener nie ma wyjścia audio. Jeśli model/API
działa w osobnym kontenerze `llm-proxy`, podłącz go do istniejącej sieci
Docker `llm-net`. Kontenery `chat` i `radio` łączą się z nim pod adresem
`http://llm-proxy:4000/v1`; klucz proxy ustaw w `LLM_API_KEY` w `agents/.env`.
Przy uruchamianiu backendu bez Dockera adres proxy ustaw odpowiednio do
środowiska, na przykład `http://localhost:4000/v1`.

Ustaw `RADIO_URL` w `agents/.env` na adres strumienia HTTP(S), RTMP lub Icecast.
Compose nie rozpoczyna nasłuchu automatycznie: wybierz w dashboardzie źródło
„Strumień · host” i naciśnij „Uruchom nasłuch”. Alternatywnie możesz uruchomić
graf `radio` w LangGraph Studio pod `http://localhost:2025`. Serwer ACP działa
poza Compose, bo JetBrains uruchamia go jako proces stdio.

Zatrzymanie: `docker compose down`. Dane z bazy nie są usuwane.
