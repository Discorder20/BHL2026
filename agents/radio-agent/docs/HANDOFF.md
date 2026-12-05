# Handoff v5 (dopisek do v3/v4): radio-agent (BHL2026, zadanie AI "Lokalni agenci: Modele Odporne na Kryzys")

## Zadanie hackathonowe (skrót)
Prototyp lokalnego agenta AI odpornego na kryzys (offline, lokalny LLM, tool calling, lokalne dane).
OBOWIĄZKOWO: rdzeń agenta mówi protokołem ACP po stdio + konfiguracja ~/.jetbrains/acp.json,
uruchamialny w JetBrains Air. Praca konkursowa: 12:00 5.12 – 12:00 6.12.2026. Prezentacja mailem do
11:45 6.12 (katarzyna.kowalska@best.pw.edu.pl, tytuł [BHL][AI][Nazwa drużyny]); finały 13:30,
5 min prezentacji + 3 min pytań. Wymagana dokumentacja z opisem użytego zbioru danych.
Kryteria: pomysłowość 30%, związek z tematem (offline, chaos informacyjny) 20%, praktyczność 20%,
design/cytowanie źródeł/wygoda w IDE 20%, kompletność i poprawna integracja ACP 10%.
Rozwiązania zewnętrzne (API) dozwolone, ale na prezentacji trzeba powiedzieć, jak działałoby offline.

## Pomysł
"Analityk szumu informacyjnego": agent nasłuchuje radia internetowego, transkrybuje je, co kilka minut
robi podsumowanie z notatkami (importance 1-5) i **ustrukturyzowanymi zdarzeniami kryzysowymi**
(zdeduplikowanymi), czyta ważne rzeczy na głos (TTS) i prowadzi dziennik audytowy. Testowane na modelach
przez API (LiteLLM proxy, domyślnie http://localhost:4000/v1), docelowo offline (Ollama + faster-whisper + Piper).

## Stan repo (baza: `BHL2026-my_radio`, katalog agents/radio-agent; nakładka `radio-agent-acp-offline-v3.zip`)
- **graph.py**: jeden cykliczny graf LangGraph:
  capture → transcribe → (okno trwa → capture | minął interwał lub EOF → summarize → save_notes → save_events → **approve** → speak → capture/END).
  `approve` (v3): dla nowych zdarzeń z urgency ≥ RADIO_APPROVAL_MIN (domyślnie 5) i notatek o takiej importance startuje **w tle**
  zadanie, które woła `Deps.approver(title, detail)`; wynik (approved/rejected/timeout/error/no_operator) trafia do kolumny `approval`
  rekordów i do audytu (węzły `approve`, `approval`). Dane są zapisane przed decyzją i nigdy nie są kasowane.
  Transkrypt dla modelu ma numery segmentów `[#12 14:02]`; Note/Event mają `segment_ids` (id spoza okna odrzucane, brak = wyliczone z cytatu).
  Każdy węzeł zapisuje wpis do audytu (helper `audit()`, awaria audytu nie zatrzymuje pętli). `Deps` ma pole `model_name`.
  `summarize` wyciąga `Digest` = summary + notes + **events** i weryfikuje cytat dowodowy każdego zdarzenia w transkrypcji.
  `speak` czyta, gdy max(importance notatek, urgency zdarzeń) ≥ RADIO_MIN_IMPORTANCE_TO_SPEAK.
- **events.py** (nowy, czysty Python): model `Event` (event_type, location, casualties, urgency, description, evidence),
  `EVENT_TYPES`, `normalize_type`, `locations_similar` (5-literowe rdzenie, różne numery domów = różne miejsca),
  `same_event`, `verify_evidence` (≥ 80% słów cytatu w transkrypcji), `DEDUP_WINDOW_H = 6`.
- **store.py** (v3: migracje kolumn `segment_ids`/`approval` przez PRAGMA table_info, `add_segment` i `add_notes` zwracają id,
  `get_segments`, `set_approval`): SQLite: segments, digests, notes, **events** (count, verified), **event_reports** (każde zgłoszenie z cytatem),
  **audit** (łańcuch haszy SHA-256: prev_hash/hash). Metody: `upsert_event`, `recent_events`, `event_reports`,
  `add_audit`, `recent_audit`, `verify_audit`. Stare bazy migrują się same (CREATE IF NOT EXISTS).
- **agent.py**: asystent czatu; narzędzia get_segments (v3), get_events, get_event_reports, get_notes, get_summaries, search_transcript,
  latest_transcript; prompt wymusza cytowanie [zdarzenie #id] / [nota #id] / [segment #id, HH:MM], zdarzenia z verified=0 = "niepotwierdzone".
- **acp_server.py**: ACP po stdio (SDK `agent-client-protocol` 1.1.x). Komendy: /start [url|plik], /stop, /status,
  /raport [godz.] (zdarzenia + notatki, bez LLM), **/zdarzenia [godz.] [min. pilność]**, **/audyt [n]** (zaczyna od wyniku weryfikacji
  łańcucha haszy), /offline, /pomoc. v3: `RadioAcpAgent._request_approval` wysyła `session/request_permission` (opcje approve/reject)
  do ostatniej aktywnej sesji; `Listener` wstrzykuje approver do `Deps`; formatowanie pokazuje `[segment #id]` i status zgody. Komendy i wywołania narzędzi asystenta trafiają do audytu (node `acp.command`, `chat.tool`).
  Tryb diagnostyczny: `python -m radio_agent.acp_server --stub`.
- **offline.py**, **config.py**, **io.py**, **scripts/install_acp_config.py**: bez zmian względem v1.
- Config (v3): RADIO_APPROVAL (true), RADIO_APPROVAL_MIN (5), RADIO_APPROVAL_TIMEOUT_S (60); opisane w .env.example.
- Testy: test_events.py, test_graph.py, test_acp.py, test_offline.py (w sumie ok. 45 testów; v3 dodaje m.in. migrację starej bazy,
  zgodę w tle, odrzucenie, timeout, błąd klienta, brak blokady pętli przy śpiącym operatorze).

## Jak uruchomić
- Instalacja: `uv sync --project agents --extra radio` (lokalny whisper: `--extra radio-local`). Wymaga ffmpeg (+ ffplay dla TTS).
- LangGraph dev: `cd agents/radio-agent && PYTHONPATH=src:.. uv run --project .. langgraph dev --config langgraph.json`
- Testy: `PYTHONPATH=src:.. uv run --project .. pytest`
- ACP: `python scripts/install_acp_config.py [--stub]`, potem wybierz "Radio Agent" w Air.
- Konfiguracja w JEDNYM agents/.env: LLM_BASE_URL, LLM_API_KEY, MODEL (lub RADIO_SUMMARY_MODEL), RADIO_STT_MODEL, RADIO_URL.

## Twarde ograniczenia (nie łam)
1. stdout = kanał protokołu ACP: żadnych print() na stdout, logi na stderr; procesy pomocnicze z stdout=DEVNULL.
2. langgraph dev (blockbuster): brak blokującego IO w fabrykach grafów i węzłach (mkdir, sqlite, klienty HTTP/SSL).
   Zależności buduje się w asyncio.to_thread, wywołania SQLite w węzłach też przez to_thread. Nie używaj --allow-blocking.
3. Ciężkie importy (faster-whisper, numpy) leniwie. Błąd TTS/STT/audytu nie może zatrzymać pętli nasłuchu.
4. Jeden agents/.env. Kod, komentarze i prompty po polsku.
5. Nigdy nie blokuj pętli nasłuchu na decyzji operatora (patrz zadanie 3).

## Zweryfikowane vs niezweryfikowane
Zweryfikowane (testy bez sieci): pętla grafu, interwały, EOF pliku, protokół ACP po stdio (surowy JSON-RPC),
tool calle z prawdziwego create_agent, tryb offline. W v2: deduplikacja zdarzeń, weryfikacja cytatu, łańcuch haszy
(wykrywa edycję i usunięcie wpisu, zapis współbieżny z 8 wątków) uruchomione na prawdziwym SQLite.
Węzły grafu i komendy ACP z v2 uruchomione tylko na **atrapach** langgraph i acp (środowisko bez sieci).

Zweryfikowane w v4 (prawdziwy SDK agent-client-protocol 1.1.0 + LangGraph 1.2, pełny pytest 66/66): sygnatura i format na przewodzie
`session/request_permission` (test surowego JSON-RPC z `--stub`: `/start` w stubie wywołuje okno zgody; approve/reject/cancelled),
dawny artefakt `test_stt_error_does_not_stop_loop` przechodzi. NIE zweryfikowane: czy Air pokazuje okno zgody spoza tury promptu
(zgoda z grafu idzie w tle), więc w Air uruchom `/start` w trybie `--stub` i sprawdź, czy okno się pojawia.

NIEzweryfikowane (zrób najpierw, kolejność wg ryzyka):
0. **Sygnatura `request_permission` w SDK `agent-client-protocol` 1.1.x**: kod woła
   `conn.request_permission(options=[PermissionOption(option_id, name, kind)], session_id=..., tool_call=ToolCallUpdate(...))`
   i czyta `resp.outcome.option_id`. Napisane z pamięci, nietestowane na prawdziwym SDK ani w Air. Jeśli nazwy pól/klas się różnią,
   popraw WYŁĄCZNIE `RadioAcpAgent._request_approval` (reszta jest odizolowana; błąd kończy się statusem `error`, nie awarią).
   Sprawdź też, czy Air w ogóle pokazuje okno zgody dla takiego wywołania spoza tury promptu (jeśli nie: wyślij prośbę jako część
   ostatniej tury albo pokaż zgodę jako tool_call z kind "execute").
1. **Pełny `pytest` u użytkownika** (z prawdziwym LangGraph i SDK ACP). Znany artefakt: w atrapie padał stary test
   `test_stt_error_does_not_stop_loop` (KeyError 'buffer'); w prawdziwym LangGraph powinien przechodzić.
2. Działanie w prawdziwym JetBrains Air i format ~/.jetbrains/acp.json (sprawdź w dokumentacji Air).
3. Prompt `events` z prawdziwym modelem (zwłaszcza małym lokalnym): czy wypełnia pole, nie wymyśla zdarzeń, podaje cytat.
   Jeśli nie, rozbić ekstrakcję na osobne wywołanie z prostszym schematem.
4. Prawdziwy ffmpeg/whisper/TTS, Ollama, adresy strumieni (RMF FM http://195.150.20.7/rmf_fm, RMF 24 http://195.150.20.7/rmf_24,
   Radio Nowy Świat https://stream.rcs.revma.com/ypqt40u0x1zuv są z publicznych list, mogą być nieaktualne).

## Znane problemy / uwagi
- uv.lock nieaktualny (dodano agent-client-protocol do extra radio): `uv sync` i zacommituj lock.
- Whisper "small" daje zniekształcone nazwy: rozważ medium/large-v3 lub RADIO_CHUNK_SECONDS ≥ 30. Zniekształcenia psują deduplikację
  po lokalizacji (rdzenie 5-literowe łagodzą część odmian, ale nie błędy STT).
- edge-tts wymaga sieci: offline użyj Pipera (RADIO_PIPER_MODEL=...onnx) lub espeak-ng. Lokalny whisper pobierz, póki jest sieć.
- Stan grafu w langgraph dev rośnie w pamięci przy wielogodzinnym nasłuchu (SQLite zachowuje dane).
- Audyt `capture`/`transcribe` dodaje ~2 wpisy na porcję audio (przy 30 s to ok. 4 wpisy/min): przy dobie nasłuchu rozważ
  retencję albo agregację tych dwóch węzłów (łańcuch haszy wymaga wtedy przemyślenia, nie kasuj wpisów ręcznie).
- Repo użytkownika zawiera artefakty runtime (.langgraph_api/, data/radio.db): dodany radio-agent/.gitignore.

## RYZYKA FORMALNE (sprawdź jako pierwsze)
- Wg treści zadania link do repo miał być wysłany do **14:00 w sobotę 5.12** (tytuł [BHL][AI][Nazwa drużyny]).
  Potwierdź, że poszedł; jeśli nie, wyślij natychmiast, a potem dopychaj commity.
- Praca musi w całości powstać między 12:00 5.12 a 12:00 6.12. Baza `BHL2026-my_radio` istniała wcześniej:
  upewnij się u organizatorów albo w opisie, co powstało w oknie konkursowym (historia commitów jest dowodem).
- Dokumentacja MUSI opisywać użyty zbiór danych. Jeśli RAG (zadanie 5) nie powstanie, opisz, na czym testowano
  (nagranie demo, ewentualnie disaster-response-messages) i że radio to źródło danych na żywo.

## Do zrobienia (kolejność wg opłacalności punktowej i czasu)

### 0. Weryfikacja (30-45 min) — przed jakąkolwiek nową funkcją
`uv sync`, pełny `pytest`, `--stub` w Air, prawdziwy przebieg na nagraniu z modelem; popraw to, co wyjdzie.
**Przygotuj nagranie demo** (plik audio ~3-5 min po polsku z komunikatami kryzysowymi: ten sam pożar zgłoszony dwa razy innymi
słowami, wypadek, ostrzeżenie pogodowe, reklama/szum). To jedyny sposób, żeby na prezentacji pokazać deduplikację
i halucynacje przewidywalnie. Można wygenerować przez espeak-ng/Piper. RADIO_URL=plik gra w tempie realnym.

### [ZROBIONE w v3, do weryfikacji w Air] 3. Zatwierdzanie przez operatora (ACP `session/request_permission`) — ok. 1 h
Cel: przed zapisem/odczytem notatki lub zdarzenia o importance/urgency 5 operator widzi w Air okno zgody.
- Sprawdź w zainstalowanym SDK dokładny podpis `conn.request_permission(...)` (opcje allow/reject, `tool_call` z opisem).
- Wstrzyknij do `Deps` opcjonalny async `approver`; `Listener` podaje implementację opartą o `conn` i ostatnią sesję.
  W `langgraph dev`/testach brak approvera = auto-zatwierdzenie.
- **Nie blokuj pętli nasłuchu**: zgoda działa w tle (osobny task), zapis idzie od razu ze statusem `pending`;
  decyzja aktualizuje `approval` (approved/rejected/timeout) i trafia do audytu. Timeout (np. 60 s) = zachowaj dane, oznacz `timeout`.
  W kryzysie utrata zgłoszenia przez brak operatora jest gorsza niż brak zatwierdzenia.
- NIE zrobione: zgoda przed odczytem przez asystenta czatu (narzędzia get_notes/get_events z min 5); zgoda dla zdarzeń, które
  dopiero później dostają pilność 5 przez kolejne zgłoszenie (dziś pytamy tylko o NOWE zdarzenia); grupowanie to jedna prośba na okno.
- Testy (zrobione): FakeConn z `request_permission` (approve / reject / timeout / błąd / brak sesji) + audyt decyzji.

### [ZROBIONE w v3] 4. Powiązanie notatek i zdarzeń z segmentami źródłowymi (segment_ids) — ok. 1 h
- `store.add_segment` zwraca id; bufor grafu niesie `{id, ts, text}`; transkrypt dla modelu: `[#12 14:02] tekst`.
- `Note` i `Event` dostają `segment_ids: list[int]`; po stronie kodu **odfiltruj id spoza okna** (ochrona przed halucynacją).
- Migracja: `ALTER TABLE notes/events ADD COLUMN segment_ids TEXT` w try/except; `event_reports.segment_ids` też.
- `/zdarzenia`, `/raport` i narzędzia pokazują `[segment #12]`; asystent cytuje je razem ze zdarzeniem. Zastępuje dzisiejszą
  weryfikację cytatu twardszym dowodem (cytat + id segmentu).

### [ZROBIONE w v4, do weryfikacji na pełnym zbiorze] 5. RAG z procedurami (FirstAidQA)
- `procedures.py` (ProcedureStore: SQLite FTS5 + bm25, porter, osobny plik `procedures.db`, tryb zapasowy LIKE bez FTS5),
  `scripts/ingest_procedures.py` (--hf / --file csv|json|jsonl, idempotentny, zapisuje źródło/licencję/liczbę),
  narzędzie `find_procedure(query, event_type)` w agencie czatu, komenda `/procedura <id zdarzenia|fraza>`, `Store.get_event`.
- Cytat `[procedura #id, FirstAidQA]`; pusty wynik = „brak procedury w bazie”; zawsze dopisek o 112.
- **Do zrobienia przez Ciebie przy sieci:** `python scripts/ingest_procedures.py --hf i-am-mushfiq/FirstAidQA --license <sprawdź na stronie zbioru>`
  (wymaga `pip install datasets` albo pobierz plik i użyj --file). Potem sprawdź jakość: `/procedura poparzenie`, `/procedura choking adult`.
  Sandbox nie miał dostępu do huggingface.co, więc pełny zbiór NIE był testowany (testy na danych testowych).
- Zmień/ucisz słowniczek `PL_EN` w procedures.py, jeśli jakieś hasło daje złe trafienia.

### [ZROBIONE w v5] 6. Automatyczna kopia zapasowa bazy
- `backup.py` (`make_backup`: Connection.backup + integrity_check + porównanie liczników + rotacja + opcjonalny drugi katalog),
  `Listener.backup` (start nasłuchu, cyklicznie co RADIO_BACKUP_INTERVAL_MIN, przed prośbą o zgodę z limitem 30 s; wpis `backup` w audycie;
  nigdy nie rzuca), komenda `/backup`, ostatnia kopia w `/status`. Config: RADIO_BACKUP_INTERVAL_MIN/KEEP/DIR/LOCAL_DIR.
- Test znalazł i naprawił błąd nazw (sufiks "-1" sortował się przed ".db" i rotacja kasowała najnowszą kopię): nazwy mają ms i są
  ściśle rosnące. Testy: spójność przy współbieżnych zapisach, rotacja, drugi katalog (też niedostępny), awaria bez wyjątku, audyt, throttling.
- Nie zrobione: kopia `procedures.db` (dane referencyjne, wczytywane ponownie skryptem ingest).
- Pełny pytest: 76/76.

### 7. Dashboard zdarzeń i/lub MCP — ok. 1,5-2 h (tylko jeśli 0-6 gotowe)
- Wariant tani: `scripts/dashboard.py` na stdlib `http.server` (read-only SQLite), jedna strona HTML z auto-odświeżaniem:
  zdarzenia posortowane wg pilności, licznik zgłoszeń, znacznik ⚠ niepotwierdzone, status łańcucha audytu, tabela audytu.
  Zero zależności, działa offline. Uruchomienie z komendy `/dashboard` (zwraca adres).
- Wariant MCP: serwer MCP (stdio) z narzędziami get_events/get_audit dopisany w acp.json; mniej widowiskowy, więcej pracy.

### 8. Dokumentacja i prezentacja — zarezerwuj min. 2 h przed 11:45 w niedzielę
- **Dokumentacja** (README + docs/): problem, architektura (diagram grafu), opis zbioru danych (patrz ryzyka), tryb offline
  (Ollama + faster-whisper + Piper, `/offline`), bezpieczeństwo/odporność (audyt z hashami, weryfikacja cytatu, dedup bez LLM,
  zgoda operatora, backup), ograniczenia i co zweryfikowano (uczciwie).
- **Prezentacja (5 min + 3 min pytań)**: 1) problem (blackout, chaos informacyjny), 2) demo w Air na nagraniu: /start → /zdarzenia
  (dedup: "zgłoszeń: 2") → pytanie do asystenta z cytatami → /audyt (integralność OK) → pokaż, że edycja bazy psuje łańcuch,
  3) jak to działa offline (powiedz wprost: na hackathonie model przez API, docelowo Ollama), 4) co dalej.
  Mail z prezentacją do 11:45; przygotuj też plan B: nagrany ekran z demo, jeśli Air/sieć zawiedzie.
- Pytania jury do przećwiczenia: skąd wiesz, że zdarzenie nie jest zmyślone (cytat + segment_ids), co gdy STT przekręci nazwę ulicy
  (rdzenie, ale nie wszystko: powiedz wprost), jak działa offline, co z wydajnością na słabym laptopie (model mały + whisper small, chunk 30 s).

## Sugerowany plan czasu (od teraz do 11:45 w niedzielę)
1. 0 (weryfikacja + nagranie demo; w tym sygnatura request_permission) → 2. zadanie 5 (RAG) → 3. zadanie 6 (backup)
→ 5. sen / bufor → 6. zadanie 7 tylko jeśli jest zapas → 7. dokumentacja + prezentacja + mail (najpóźniej 11:00) → 8. commit końcowy przed 12:00.
Zasada: po każdym zadaniu `pytest` zielony, commit, krótki wpis w README. Nie zaczynaj nowej funkcji po 9:00 w niedzielę.
