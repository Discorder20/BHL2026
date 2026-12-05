# radio-agent

Agent, który nasłuchuje radia, transkrybuje je i co kilka minut robi podsumowanie z notatkami o rzeczach ważnych dla użytkownika. **Cała pętla to jeden cykliczny graf LangGraph:**

```
START → capture → transcribe ─┬─ (okno jeszcze trwa) ──────────► capture
                              └─ (minął interwał / koniec) → summarize → save_notes → speak ─┬► capture
                                                                                              └► END
```

| Węzeł | Co robi |
|---|---|
| `capture` | czyta ~30 s audio z ffmpeg (strumień HTTP albo plik) |
| `transcribe` | STT: model `whisper` z LiteLLM proxy (`/audio/transcriptions`), zapis segmentu do SQLite |
| `summarize` | model z proxy + structured output (`Digest`: podsumowanie + notatki z `importance` 1-5) |
| `save_notes` | zapis podsumowania i notatek do SQLite, czyszczenie bufora okna |
| `speak` | TTS (edge-tts, głos `pl-PL-ZofiaNeural`) tylko gdy jest notatka o importance ≥ progu |

Drugi graf `agent` to czat po zapisanych danych (`get_notes`, `get_summaries`, `search_transcript`, `latest_transcript`), działa z istniejącym `agent-chat-ui`.

## Konfiguracja (`agents/.env`)
Modele pochodzą z LiteLLM proxy (`llm-models-proxy`, domyślnie `http://localhost:4000`):

```env
LLM_BASE_URL=http://localhost:4000/v1
LLM_API_KEY=sk-...
MODEL=<alias modelu podsumowującego na proxy>
# RADIO_SUMMARY_MODEL=<inny alias tylko dla radia>
RADIO_STT_MODEL=whisper            # alias whisper na proxy; puste = lokalny faster-whisper
RADIO_URL=https://stream.example/radio.mp3   # albo ścieżka do pliku (tryb demo, tempo realne)
RADIO_LANGUAGE=pl
RADIO_SUMMARY_MINUTES=5
RADIO_CHUNK_SECONDS=30
RADIO_INTERESTS=wiadomości, pogoda, ruch drogowy, ostrzeżenia
RADIO_SPEAK=true
RADIO_MIN_IMPORTANCE_TO_SPEAK=3
```

## Start
Wymagane: `ffmpeg` (i `ffplay` dla TTS) w PATH oraz `uv sync --project agents --extra radio`.
```bash
cd agents/radio-agent
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json
# uruchom graf "radio" w Studio z pustym wejściem {}  (pętla działa, dopóki jej nie zatrzymasz)
PYTHONPATH=src:.. uv run --project .. pytest
```

## Uwagi
- Zapis w `data/radio.db` (SQLite) łączy oba grafy; surowa transkrypcja jest też przeszukiwalna.
- `langgraph dev` trzyma checkpointy w pamięci, więc przy wielogodzinnym nasłuchu stan rośnie; na produkcję dodaj trwały checkpointer lub restartuj run co jakiś czas (SQLite zachowuje dane).
- Whisper na ciszy/muzyce potrafi halucynować; lokalny wariant ma `vad_filter`, przy proxy warto ustawić RADIO_CHUNK_SECONDS ≥ 20 i filtrować w prompcie.
- TTS gra przez głośniki, a źródłem jest strumień (nie mikrofon), więc nie ma sprzężenia zwrotnego.
