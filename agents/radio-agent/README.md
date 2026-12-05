# radio-agent

Agent, który nasłuchuje radia, transkrybuje je i co kilka minut robi podsumowanie z notatkami o rzeczach ważnych dla użytkownika. **Cała pętla to jeden cykliczny graf LangGraph:**

```
START → capture → transcribe ─┬─ (okno jeszcze trwa) ──────────► capture
                              └─ (minął interwał / koniec) → summarize → save_notes → save_events → approve → speak ─┬► capture
                                                                                                                      └► END
```

| Węzeł | Co robi |
|---|---|
| `capture` | czyta ~30 s audio z ffmpeg (strumień HTTP albo plik) |
| `transcribe` | STT: model `whisper` z LiteLLM proxy (`/audio/transcriptions`), zapis segmentu do SQLite |
| `summarize` | model z proxy + structured output (`Digest`: podsumowanie + notatki z `importance` 1-5) |
| `save_notes` | zapis podsumowania i notatek do SQLite, czyszczenie bufora okna |
| `save_events` | deterministyczna deduplikacja zdarzeń: to samo zdarzenie = jeden rekord z licznikiem zgłoszeń |
| `approve` | prośba o zgodę operatora (ACP `session/request_permission`) na pozycje krytyczne, **w tle**: nasłuch nie czeka na człowieka |
| `speak` | TTS (edge-tts, głos `pl-PL-ZofiaNeural`) gdy notatka lub zdarzenie ma ważność ≥ progu |

Każdy węzeł dopisuje wpis do dziennika audytowego (patrz „Czarna Skrzynka”).

## Analityk szumu informacyjnego: raporty zdarzeń
`summarize` wyciąga z transkrypcji nie tylko notatki, ale i **zdarzenia** (`Event`): typ, lokalizacja, liczba poszkodowanych, pilność 1-5, opis i dosłowny cytat dowodowy. `save_events` zapisuje je do tabeli `events`:
- **Deduplikacja bez LLM** (działa offline, powtarzalna): ten sam typ + podobna lokalizacja w oknie 6 h = to samo zdarzenie. Odmiany ("Marszałkowska"/"Marszałkowskiej") są scalane, różne numery domów ("10" vs "12") nie. Bez lokalizacji decyduje podobieństwo opisu. Scalone zdarzenie ma licznik `count`, maksymalną pilność i liczbę poszkodowanych; każde zgłoszenie z cytatem trafia do `event_reports`.
- **Ograniczanie halucynacji:** cytat dowodowy jest sprawdzany w transkrypcji (≥ 80% słów). Zdarzenia bez potwierdzenia dostają `verified=0` i są oznaczone ⚠ w `/zdarzenia`, a asystent ma je opisywać jako niepotwierdzone.

## Cytowanie źródeł: segment_ids
Każda linia transkrypcji, którą widzi model, ma numer segmentu: `[#12 14:02] tekst`. Notatki i zdarzenia niosą `segment_ids`.
Numery spoza bieżącego okna są odrzucane (model ich nie wymyśli), a gdy model nie poda segmentów, kod wylicza je z cytatu dowodowego.
W `/raport` i `/zdarzenia` widać `[segment #id]`, a asystent może pokazać pełny tekst źródła narzędziem `get_segments`.

## Kontrola operatora (zgoda ACP)
Nowe zdarzenie z pilnością ≥ `RADIO_APPROVAL_MIN` (domyślnie 5) i notatka o takiej ważności wywołują w Air okno zgody
(**Zatwierdź / Odrzuć**) z listą pozycji. Zasady projektowe:
- **Nasłuch nigdy nie czeka na człowieka**: prośba idzie z zadania w tle, a dane są zapisane przed decyzją.
- **Nic nie jest kasowane**: odrzucenie, timeout (`RADIO_APPROVAL_TIMEOUT_S`) i błąd klienta tylko ustawiają status
  (`approved` / `rejected` / `timeout` / `error` / `no_operator`) przy rekordzie; widać go w `/raport` i `/zdarzenia`.
  W kryzysie utrata zgłoszenia przez nieobecność operatora byłaby gorsza niż brak zatwierdzenia.
- Każda decyzja trafia do Czarnej Skrzynki (węzły `approve` i `approval`).

## Procedury pierwszej pomocy (RAG offline)
Agent nie zgaduje, co robić: odpowiada wyłącznie na podstawie lokalnej bazy procedur (SQLite FTS5 + ranking bm25, bez
embeddingów i dodatkowych zależności; osobny plik `data/procedures.db`). Każda odpowiedź ma cytat `[procedura #id, FirstAidQA]`,
a brak trafienia daje jawne „brak procedury w bazie” (nigdy zgadywanie). Narzędzie `find_procedure` (asystent) i komenda
`/procedura <numer zdarzenia|fraza>` (bez LLM; wynik po angielsku, w oryginale).

**Użyty zbiór danych: FirstAidQA** (Muna i in., arXiv:2511.01289; https://huggingface.co/datasets/i-am-mushfiq/FirstAidQA).
- Zawartość: 5 500 syntetycznych par pytanie-odpowiedź z zakresu pierwszej pomocy i reagowania kryzysowego, po angielsku;
  wygenerowane modelem GPT-4o-mini na podstawie książki „Vital First Aid” (2019), z automatycznym filtrowaniem i walidacją.
- Wczytanie (jednorazowo, wymaga sieci): `python scripts/ingest_procedures.py --hf i-am-mushfiq/FirstAidQA --license <licencja>`
  albo z pobranego pliku: `--file FirstAidQA.csv --source FirstAidQA`. Skrypt zapisuje liczbę rekordów, adres i licencję
  w tabeli `procedure_sources` (widać je pod `/procedura`). **Licencję sprawdź na stronie zbioru** i podaj w `--license`.
- Użycie: indeks FTS5 (stemming angielski). Zapytanie operatora po polsku jest tłumaczone słowniczkiem rdzeni
  (`PL_EN`, typ zdarzenia → zasiew zapytania); asystent czatu sam formułuje zapytanie po angielsku i tłumaczy checklistę.
- Ograniczenia: zbiór jest syntetyczny (generowany modelem), po angielsku i nie zastępuje służb ratunkowych;
  słowniczek PL→EN pokrywa tylko typowe zagrożenia (dla pozostałych podaj frazę po angielsku); jakość trafień zależy
  od doboru słów. Odpowiedzi zawsze dopisują „w zagrożeniu życia dzwoń 112”.
- Zweryfikowane: wczytywanie, dedup, ranking, tryb zapasowy bez FTS5, komenda i narzędzie na prawdziwym LangChain
  (testy na danych testowych). NIEzweryfikowane: jakość na pełnym zbiorze (nie pobrano go z sandboxa bez sieci).

## Kopia zapasowa bazy
Spójna kopia SQLite (`Connection.backup`, bez zatrzymywania zapisu) do `data/backups/radio-YYYYmmdd-HHMMSS-mmm.db`.
Po kopii `PRAGMA integrity_check` i porównanie liczników; każda kopia trafia do audytu (węzeł `backup`). Wyzwalacze: start nasłuchu,
co `RADIO_BACKUP_INTERVAL_MIN` min (domyślnie 15; 0 = wyłączone), tuż przed prośbą o zgodę operatora (nie częściej niż co 30 s)
i ręcznie komendą `/backup`. Rotacja: ostatnie `RADIO_BACKUP_KEEP` (10). `RADIO_BACKUP_DIR` = drugi katalog (np. zewnętrzny
nośnik); jego niedostępność nie przerywa pracy (raport w `/backup`). Błąd kopii nigdy nie zatrzymuje nasłuchu. Przywrócenie:
zatrzymaj agenta i skopiuj wybraną kopię jako `data/radio.db`; `/audyt` potwierdzi spójność łańcucha haszy.

## Czarna Skrzynka (dziennik audytowy)
Tabela `audit` zapisuje dla każdego węzła grafu, wywołania narzędzi asystenta i komend operatora: czas, węzeł, model, wejście, parametry, decyzję i czas trwania. Wpisy tworzą **łańcuch haszy SHA-256** (każdy zawiera hasz poprzedniego), więc edycja albo usunięcie wpisu jest wykrywalne: `/audyt` zawsze zaczyna od wyniku weryfikacji. Awaria audytu nigdy nie zatrzymuje nasłuchu.

Drugi graf `agent` to czat po zapisanych danych (`get_events`, `get_event_reports`, `get_notes`, `get_summaries`, `search_transcript`, `latest_transcript`), działa z istniejącym `agent-chat-ui`.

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

## Oddzielne serwery LangGraph

Graf `radio` i czat `agent` można uruchamiać jako osobne serwery. Dzięki temu nasłuch nie zajmuje
workera potrzebnego przez Chat UI.

W pierwszym terminalu uruchom czat na porcie `2024`:

```bash
cd agents/radio-agent
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph-agent.json --port 2024
```

W drugim terminalu uruchom nasłuch na porcie `2025`:

```bash
cd agents/radio-agent
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph-radio.json --port 2025
```

## Radio Radar: dashboard i czat w jednym UI

Główna aplikacja to własny interfejs Next.js/React pod `http://localhost:3000` — nie osadza
gotowego UI LangChain. Lewy panel pokazuje status radia i bloki wybrane przez UI Deep Agenta,
a po prawej działa własny czat z asystentem radia. Pytanie z sugerowanej akcji trafia do pola
czatu; prośby typu „ukryj transkrypcję” są obsługiwane narzędziem `manage_ui`. Panel statusu
zawiera kompaktowe sterowanie nasłuchem: wybór lokalnego nagrania z `data/recordings/` i start/stop.
Graf procesu jest pokazany pionowo obok kontrolek; źródła spoza katalogu nagrań nie są udostępniane.

Uruchom trzy procesy w osobnych terminalach:

```bash
# Terminal 1: cykliczny graf radia i endpointy /radio/feed, /radio/media, /radio/ui/curate
cd agents/radio-agent
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph-radio.json --port 2025
```

```bash
# Terminal 2: graf asystenta czatu
cd agents/radio-agent
PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph-agent.json --port 2024
```

```bash
# Terminal 3: zintegrowany frontend (Bun jest używany automatycznie, jeśli jest zainstalowany)
cd agents/agent-chat-ui
./start.sh
```

Otwórz `http://localhost:3000`. Konfiguracja w `agents/agent-chat-ui/.env.local`:
`NEXT_PUBLIC_API_URL=http://localhost:2024`, `NEXT_PUBLIC_ASSISTANT_ID=agent` oraz
`RADIO_AGENT_API_URL=http://127.0.0.1:2025`. Przykład znajduje się w `.env.local.example`.

Po każdej analizie radia kurator zapisuje w SQLite dynamiczny ekran: alert, skrót, karty,
transkrypcję na żywo, pytania sugerowane albo spokojny stan. Zmiany układu i preferencje (temat,
ukryte bloki) są przechowywane w tej samej bazie. `RADIO_UI_CURATOR=false` wyłącza kuratora;
bez niego radio i czat nadal działają, ale dynamiczny ekran nie będzie aktualizowany przez agenta.

Odtwarzacz udostępnia wyłącznie lokalne pliki z `data/recordings/`, także z obsługą HTTP Range.
Legacy samodzielny dashboard Python nadal można uruchomić przez `python scripts/dashboard.py`
na porcie 8765.

W Air uruchom komendę:

```text
/dashboard
/dashboard stop
```

## Nagranie demo
Do repo można umieścić pliki MP3 z `recordings.zip`. Najlepszy gotowy scenariusz to
`data/recordings/demo-deduplikacja-pelne-150s.mp3`: powtarzany pożar fabryki i wypadek kolejowy.

Uruchom na osobnej bazie SQLite, bez mieszania danych ze strumieniem:

```bash
cd agents/radio-agent
RADIO_URL="$PWD/data/recordings/demo-deduplikacja-pelne-150s.mp3" \
RADIO_SUMMARY_MINUTES=1 \
RADIO_CHUNK_SECONDS=30 \
RADIO_SPEAK=false \
RADIO_DB="$PWD/data/demo-deduplikacja-pelne.db" \
PYTHONPATH=src:.. uv run --project .. python - <<'PY'
import asyncio
from radio_agent.graph import make_graph

async def main():
    graph = await make_graph()
    final = await graph.ainvoke({})
    print("EOF:", final.get("eof"))

asyncio.run(main())
PY
```

Następnie sprawdź wynik w SQLite:

```bash
python - <<'PY'
import sqlite3

db = sqlite3.connect("data/demo-deduplikacja-pelne.db")
for table in ("segments", "digests", "notes", "events", "event_reports", "audit"):
    print(table, db.execute(f"SELECT count(*) FROM {table}").fetchone()[0])
print(*db.execute("SELECT event_type, location, urgency, count, verified FROM events").fetchall(), sep="\n")
PY
```

W pliku demo pożar ma dwa potwierdzające segmenty i powinien utworzyć jeden deduplikowany rekord
zdarzenia z oznaczonymi `[segment #id]`. Wypadek kolejowy tworzy osobne zdarzenie.

## Uwagi
- Zapis w `data/radio.db` (SQLite) łączy oba grafy; surowa transkrypcja jest też przeszukiwalna.
- `langgraph dev` trzyma checkpointy w pamięci, więc przy wielogodzinnym nasłuchu stan rośnie; na produkcję dodaj trwały checkpointer lub restartuj run co jakiś czas (SQLite zachowuje dane).
- Whisper na ciszy/muzyce potrafi halucynować; lokalny wariant ma `vad_filter`, przy proxy warto ustawić RADIO_CHUNK_SECONDS ≥ 20 i filtrować w prompcie.
- TTS gra przez głośniki, a źródłem jest strumień (nie mikrofon), więc nie ma sprzężenia zwrotnego.

## ACP (JetBrains Air)
Agent mówi protokołem ACP po stdio (`python -m radio_agent.acp_server`), więc można go uruchomić w Air.

```bash
# 1) dopisz wpis do ~/.jetbrains/acp.json (robi kopię zapasową, zachowuje inne wpisy)
python scripts/install_acp_config.py            # wersja produkcyjna
python scripts/install_acp_config.py --stub     # diagnostyka połączenia bez modelu i ffmpeg
# 2) w Air wybierz agenta "Radio Agent"
```
Komendy w czacie: `/start [url|plik]`, `/stop`, `/status`, `/raport [godziny]` (zdarzenia + notatki, bez LLM, wprost z bazy), `/zdarzenia [godziny] [min. pilność]`, `/procedura <numer zdarzenia|fraza>`, `/backup`, `/audyt [n]`, `/offline`, `/pomoc`.
Inny tekst trafia do asystenta (LLM + narzędzia); wywołania narzędzi widać w Air jako tool calle, a odpowiedzi cytują `[zdarzenie #id]` / `[nota #id]` / `[segment #id]`.
Stdout jest kanałem protokołu, logi idą na stderr.

## Tryb offline
Testy możesz robić na modelach przez API. Do pracy bez Internetu:
```env
RADIO_OFFLINE=true
LLM_BASE_URL=http://localhost:11434/v1   # Ollama (albo LM Studio / llama.cpp server)
LLM_API_KEY=ollama
MODEL=<model z Ollamy>
RADIO_STT_MODEL=                          # puste = lokalny faster-whisper (pobierz model wcześniej, póki jest sieć)
RADIO_TTS=auto                            # offline: Piper (RADIO_PIPER_MODEL=...onnx), potem espeak-ng
RADIO_URL=/ścieżka/nagranie.mp3           # plik lub wejście lokalne; strumień z Internetu offline nie zadziała
```
`/offline` w Air pokazuje, które elementy stosu są lokalne (✔), a które wymagają sieci (✖).
