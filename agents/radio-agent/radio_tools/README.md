# radio_tools — lokalne narzędzia agenta (czyste funkcje Pythona, offline, bez MCP)

Ten pakiet jest zintegrowany z Crisis Agentem uruchamianym przez główny orkiestrator. Zależności: tylko `langchain-core` (już w pyproject).
Operacje przywracania kopii, scalania encji i bezpośredniego dopisywania notatek pozostają dostępne jako funkcje Pythona,
ale nie są udostępniane agentowi.

| Moduł | Narzędzia | Po co |
|---|---|---|
| `crisis_tools` | `fuel_runtime`, `water_needs`, `food_needs`, `distance`, `dedupe_events` | liczby z kodu, nie z głowy modelu |
| `radio_db` | `db_schema`, `sql_select` (RO + authorizer), `count_reports`, `add_note` | odczyt SQL bez ryzyka zapisu; zapis tylko walidowaną ścieżką |
| `kb_rag` | `kb_search`, `verify_citations`, `kb_reindex` | cytaty `[plik#sekcja]`, `found=false` zamiast zmyślania |
| `graph` | `report_event`, `upsert_entity`, `link_entities`, `find_entities`, `get_entity`, `merge_entities` | graf encji (miejsce/zagrożenie/zdarzenie/osoba/zasób); duplikaty z różnych komunikatów łączą się w jedno zdarzenie z licznikiem `zgloszen` |
| `blackbox` | `audit_tail`, `verify_audit`, `backup_snapshot`, `list_backups`, `restore_backup` | dziennik audytowy + wersjonowane kopie `radio.db` (auto-kopia przed notatką o ważności ≥4, max co 5 min) |
| `procedures` | `list_procedures`, `show_procedure`, `set_step`, `current_step` | procedury krok po kroku, które **panel UI rysuje** (sceny z `kb/procedures/*.json`); agent wybiera procedurę i steruje krokiem |
| `files` | `kb_list_files`, `kb_read_file`, `kb_list_illustrations`, `kb_get_illustration` | odczyt plików z procedurami w sandboxie `kb/`, cytat `[plik:linie]`; rysunki jako base64 |

Każde wywołanie trafia do `data/audit.jsonl` (łańcuch hashy SHA-256; `common.verify_audit_chain()` wykrywa edycję).

## Użycie
```python
from radio_tools import get_tools
graph = create_agent(model, tools=[*obecne_toole, *get_tools()], system_prompt=...)
```
`get_tools()` zwraca bezpieczny zestaw `StructuredTool`-i (opis = docstring, argumenty = sygnatura). Funkcje możesz też wołać wprost.
Graf encji jest zapisywany w osobnym `data/entities.db`, a kopie tych narzędzi w `data/radio_tools_backups/`,
żeby nie modyfikować ani nie usuwać kopii i danych utrzymywanych przez Radio Agent.

## Reguła do system promptu
> Liczby (paliwo, woda, jedzenie, odległości) ZAWSZE licz narzędziami.
> Procedury podawaj WYŁĄCZNIE z `kb_search` i przepisuj pole `cytat`. Gdy `found=false` — powiedz, że w bazie nie ma źródła.
> Przed wysłaniem odpowiedzi z procedurą wywołaj `verify_citations`; jeśli `ok=false`, popraw odpowiedź.

## Własny zbiór wiedzy
Pliki `.md/.txt/.csv/.jsonl` do `radio_tools/kb/` (CSV/JSONL z kolumnami `question`+`answer`). Indeks odbudowuje się sam. Zmienne: `KB_DIR`, `KB_INDEX`, `RADIO_DB`, `RADIO_DATA_DIR`, `AUDIT_LOG`.

## Uwagi
- RAG = BM25 (SQLite FTS5) + próg pokrycia słów; bez pobierania modeli. Embeddingi można dołożyć bez zmiany interfejsu.
- Treść w `kb/` to przykład demo, nie oficjalna procedura medyczna.

## Uwagi (graf, kopie)
- Łączenie encji: te same słowa mimo "ul.", odmiany (Targowa/Targowej, Praga/Pragi) i literówki w nazwach jednowyrazowych. Skrótów i odmian o krótkim wspólnym rdzeniu (Praga/Pradze, "Pn.") nie złączy — wtedy `merge_entities` albo alias.
- `poszkodowani` w zdarzeniu = maksimum ze wszystkich zgłoszeń (nie suma — to ten sam incydent).
- `restore_backup` wymaga `potwierdzam=true` i robi kopię stanu sprzed przywrócenia. Dobry kandydat na `session/request_permission` w ACP.
- Kopie leżą w `data/backups/` (`radio-*.db` + sidecar audit + meta z SHA-256), trzymane ostatnie 20. Nośnik zewnętrzny: ustaw `RADIO_DATA_DIR` albo skopiuj ten katalog.

## Instrukcje rysunkowe
W sekcji procedury (`.md` w `kb/`) wstaw `![opis](img/plik.svg)` (ścieżka względem pliku; SVG/PNG/JPG/WEBP/GIF). Gdy `kb_search` trafi w taką sekcję,
wynik dostaje pole `rysunki` (`plik`, `opis`, `markdown` z pełną ścieżką); w `fragment` obraz zastępuje `[rysunek: opis]`, więc sam tekst
zawsze działa. Sekcje bez rysunków zwracają wynik bez tego pola, a odwołania do nieistniejących plików lub spoza `kb/` są pomijane.
`kb_get_illustration(plik)` oddaje obraz jako base64/data URI (np. do bloku obrazu w ACP, jeśli IDE nie pokaże linku z markdownu).
W `kb/img/` są 3 przykładowe schematy poglądowe (uciskanie klatki, pozycja boczna, agregat na zewnątrz) — NIE zastępują oficjalnych materiałów szkoleniowych.
Dopisz do system promptu: *„Jeśli wynik kb_search ma `rysunki`, dołącz `markdown` rysunku i opisz go słowami; nie wymyślaj rysunków, których nie ma w bazie."*

## Panel UI rysujący kolejne kroki (offline)
```bash
python -m radio_tools.ui            # http://127.0.0.1:8765  (tylko localhost, czysta stdlib, bez Internetu)
```
Agent wywołuje `show_procedure("cpr_dorosly")` → panel sam rysuje krok 1 (ikony, strzałki, zaznaczenia, wizualny metronom 100–120/min z opcjonalnym dźwiękiem).
Operator klika **Dalej/Wstecz** albo ←/→/spacja; agent widzi to w `current_step()` ("co dalej?"), a `set_step(n)` przełącza panel z czatu.
Pasek u góry pokazuje cytat źródła i czy istnieje w bazie wiedzy (✓ / ✗ „BRAK W BAZIE").

**Skąd rysunki:** sceny są zatwierdzone w bazie (`kb/procedures/*.json`), a nie generowane przez model — model nie może „wymyślić” pozycji rąk.
Scena to lista prymitywów rysowanych w `ui/draw.js`: `podloga, lezy, bok, ratownik, konczyna, dlon, opatrunek, opaska, prost, okrag, strzalka, tekst, ikona(telefon|aed|zegar)`.
Nowa procedura = nowy plik JSON: `{id, tytul, zrodlo:"plik.md#Sekcja", kroki:[{tytul, tekst, metronom?, scena:[...]}]}`; test `test_procedure_sources_exist_in_kb` pilnuje, żeby `zrodlo` istniało w bazie.
Zmienne: `UI_URL`, `UI_STATE` (domyślnie `data/ui/state.json`). Wbudowane sceny są poglądowe i uproszczone — nie zastępują szkolenia.
Do system promptu: *„Gdy operator opisuje sytuację pasującą do procedury, wywołaj list_procedures/show_procedure, podaj cytat i powiedz, że kroki rysują się w panelu.”*
