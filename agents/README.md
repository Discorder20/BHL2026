# Agents

Projekty agentów używają wspólnego `pyproject.toml`, `uv.lock`, `.venv`, `.env` i `shared_models.py` w tym katalogu.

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

## Orkiestrator: Crisis Agent i UI Agent

Wspólny chat UI łączy się z grafem `agent` orkiestratora na porcie `2024`.
Orkiestrator przekazuje każde zapytanie do Crisis Agenta (informacje,
zagrożenia, procedury i źródła) albo UI Agenta (zmiana ekranu, filtrów,
preferencji i presetów). W panelu czatu widać aktywnego agenta i wykonywane
przez niego działania.

Crisis Agent łączy lokalne dokumenty Markdown/TXT z
`agents/crisis-agent/src/crisis_agent/workspace/docs/` z read-only odczytem
bazy Radio Agent. Wyniki RAG zawierają ścieżkę i sekcję do cytowania.
Przykładowe dokumenty są materiałem startowym, nie oficjalnymi procedurami;
przed wdrożeniem operacyjnym powinny zostać sprawdzone przez właściwe służby
lub ekspertów.

Z katalogu repozytorium:

```bash
uv sync --project agents --extra search
cd agents/orchestrator
PYTHONPATH=src:../crisis-agent/src:../ui-agent/src:../radio-agent:.. \
  uv run --project .. --extra search langgraph dev \
  --config langgraph.json --port 2024
```

Radio Agent może działać równolegle na porcie `2025`. Narzędzia Crisis Agent
nie wykonują migracji ani zapisów do `agents/radio-agent/data/radio.db`.
Wyszukiwanie internetowe jest opcjonalne i wymaga `TAVILY_API_KEY`.

## Wspólny chat UI

Uruchom orkiestrator w pierwszym terminalu. W drugim, z katalogu repozytorium:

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

Otwórz `http://localhost:3000`. Compose uruchamia Radio Agent na porcie 2025,
orkiestrator (Crisis Agent + UI Agent) na 2024, panel procedur na 8765 i frontend. Orkiestrator ma
dostęp do bazy radia, bo UI Agent zapisuje w niej ekran i preferencje; narzędzia
Crisis Agenta otwierają bazę wyłącznie do odczytu. Dane i nagrania pozostają na
dysku po zatrzymaniu kontenerów.
kryzysowe narzędzia lokalne oraz graf encji są dostępne w Crisis Agencie przez
orkiestrator; graf encji i kopie narzędzi są przechowywane oddzielnie od
`radio.db`. Rysunkowy panel procedur jest dostępny pod `http://localhost:8765`.
Interaktywny panel pierwszej pomocy jest również osadzony pod czatem; przy
pustym stanie Compose automatycznie pokazuje demonstracyjną procedurę RKO.
TTS jest domyślnie wyłączony, bo kontener nie ma wyjścia audio. Jeśli model/API
działa w osobnym kontenerze `llm-proxy`, podłącz go do istniejącej sieci
Docker `llm-net`. Kontenery `orchestrator` i `radio` łączą się z nim pod adresem
`http://llm-proxy:4000/v1`; klucz proxy ustaw w `LLM_API_KEY` w `agents/.env`.
Przy uruchamianiu backendu bez Dockera adres proxy ustaw odpowiednio do
środowiska, na przykład `http://localhost:4000/v1`.

Ustaw `RADIO_URL` w `agents/.env` na adres strumienia HTTP(S), RTMP lub Icecast.
Compose nie rozpoczyna nasłuchu automatycznie: wybierz w dashboardzie źródło
„Strumień · host” i naciśnij „Uruchom nasłuch”. Alternatywnie możesz uruchomić
graf `radio` w LangGraph Studio pod `http://localhost:2025`. Serwer ACP działa
poza Compose, bo JetBrains uruchamia go jako proces stdio.

Zatrzymanie: `docker compose down`. Dane z bazy nie są usuwane.
