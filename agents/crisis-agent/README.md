# Crisis Agent

Asystent kryzysowy korzystający z lokalnych dokumentów, danych Radio Agent oraz
wspólnego modelu skonfigurowanego w `agents/.env`. Narzędzia radia otwierają
bazę SQLite wyłącznie do odczytu.

## Uruchomienie

Z katalogu repozytorium:

```bash
uv sync --project agents --extra search
cd agents/crisis-agent
PYTHONPATH=src:.. uv run --project .. --extra search langgraph dev \
  --config langgraph.json --port 2024
```

W drugim terminalu uruchom Radio Agent na porcie `2025`, a następnie
`agents/agent-chat-ui`. Frontend łączy się z grafem `agent` na porcie `2024`.
Przykładowe dokumenty w `src/crisis_agent/workspace/docs/` są materiałem
startowym, nie oficjalnymi procedurami; przed wdrożeniem operacyjnym powinny
zostać sprawdzone przez właściwe służby lub ekspertów.

## Dane i źródła

- RAG BM25 przeszukuje pliki Markdown i TXT z `workspace/docs/`; wyniki zawierają
  ścieżkę i sekcję, które agent ma cytować.
- Narzędzia radiowe odczytują notatki, podsumowania i transkrypcje z
  `RADIO_DB` (domyślnie `../radio-agent/data/radio.db`).
- Pliki i raporty agenta są ograniczone do `workspace/`; wyniki zapisywane są
  w `workspace/outputs/`.
- Wyszukiwanie internetowe jest opcjonalne: wymaga `TAVILY_API_KEY` i extra
  `search`. Wyniki internetowe nie zastępują bieżących komunikatów służb.

Asystent ma charakter informacyjny i nie jest służbą ratunkową. W sytuacji
bezpośredniego zagrożenia należy kontaktować się z numerem alarmowym 112 i
postępować zgodnie z aktualnymi poleceniami służb.

