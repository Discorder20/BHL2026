# DIORA STT-74 — Retro Radio Transkryptor, Agent Bezpieczeństwa & Snapshoty Offline

[![DIORA STT-74](https://i.ibb.co/ZzdMYRcg/radio.png)](https://ibb.co/jkhrW93w)

Aplikacja desktopowa w **Electronie** stylizowana na klasyczne retro radio, łącząca nagrywanie i transkrypcję głosu (**Google Cloud Speech-to-Text**), lokalnego autonomicznego **agenta bezpieczeństwa (Ollama `gemma4:e2b`)**, archiwizator **snapshotów offline (HTML + CSS + JS)** uruchamiany po powrocie Wi-Fi, **powiadomienia alarmowe przez Bluetooth (BLE) bez internetu** na telefon Android oraz integrację **ACP / MCP dla IDE JetBrains**.

> **Uwaga dot. modelu Speech-to-Text (Whisper):** Docelowo aplikacja będzie działała w pełni lokalnie i offline na open-source'owym modelu **Whisper** do rozpoznawania mowy. Ze względu na trudności z połączeniem internetowym nie mogliśmy pobrać wag modelu Whisper, dlatego obecna wersja aplikacji bazuje na **Google Cloud Speech-to-Text**.

---

## Główne funkcje

- **Retro Radio (Electron):** nagrywanie z mikrofonu (*Rozpocznij nagranie* / *Zakończ nagranie*), analogowy miernik VU, zielone oko magiczne EM84, licznik czasu w stylu Nixie, wybór mikrofonu i języka, odsłuch nagrania i historia sesji.
- **Transkrypcja Google Speech-to-Text ([main.py](main.py)):** automatyczna konwersja nagrania przez `ffmpeg` do `WAV 16 kHz mono (LINEAR16)`, transkrypcja przez Google Cloud Speech-to-Text (`latest_long`, automatyczna interpunkcja) oraz zapis do `transkrypcja.txt`.
- **Autonomiczny Agent Bezpieczeństwa ([security_agent/agent.py](security_agent/agent.py)):** lokalny model **Ollama `gemma4:e2b`** z natywnym tool-callingiem analizuje każdą transkrypcję. Jeśli wykryje zagrożenie (pożar, ewakuacja, włamanie, awaria, cyberatak itp.), samodzielnie wywołuje narzędzie `append_security_note` i dopisuje zdarzenie do `notatki.txt`.
- **Powiadomienia alarmowe na Androida przez Bluetooth bez internetu ([security_agent/bluetooth_bridge.py](security_agent/bluetooth_bridge.py) + [android_app/](android_app/)):** każde dodanie zagrożenia do `notatki.txt` natychmiast wysyła alert JSON po **Windows WinRT BLE GATT** do natywnej aplikacji Android (Kotlin), która wyświetla głośne powiadomienie alarmowe nawet przy całkowicie wyłączonym Wi-Fi i danych komórkowych.
- **Wskaźnik Wi-Fi + Kolejka linków & Snapshoty Offline ([electron/snapshotter.js](electron/snapshotter.js)):** przycisk `WI-FI` w prawym górnym rogu monitoruje stan karty sieciowej Windows (`netsh wlan`). Gdy Wi-Fi zniknie, a następnie wróci (`OFF → ON`), agent automatycznie ładuje każdą stronę z kolejki przez 10–15 s, zamyka/usuwa banery cookies/RODO i zapisuje kompletny snapshot offline (**HTML + CSS + JS + grafiki**) w folderze `snapshots/`.
- **Integracja z JetBrains IDE ([acp.json](acp.json), [security_agent/acp_server.py](security_agent/acp_server.py), [security_agent/mcp_server.py](security_agent/mcp_server.py)):** obsługa protokołu **ACP** (własny agent w AI Chat) oraz **MCP** (8 narzędzi dostępnych dla dowolnego agenta w JetBrains, np. Junie, Claude Code, Codex, Gemini CLI).

---

## Struktura projektu

```text
radio/
├── main.py                        # Konwersja audio (ffmpeg) i transkrypcja Google Speech-to-Text
├── package.json                   # Konfiguracja projektu Electron (`npm start`, `npm run setup:acp`)
├── acp.json                       # Konfiguracja JetBrains ACP + MCP (katalog główny)
├── scripts/
│   └── setup-acp.js               # Automatyczny generator lokalnych ścieżek dla acp.json i mcp.json
├── electron/
│   ├── start.js                   # Launcher czyszczący ELECTRON_RUN_AS_NODE przed startem Electrona
│   ├── main.js                    # Proces główny Electrona, IPC, sprawdzanie Wi-Fi, daemon BLE
│   ├── preload.js                 # Bezpieczny most IPC (window.radioAPI)
│   └── snapshotter.js             # Silnik snapshotów offline (HTML + CSS + JS + usuwanie cookies)
├── renderer/
│   ├── index.html                 # Interfejs retro radia DIORA STT-74
│   ├── styles.css                 # Stylistyka obudowy, miernika VU, skali i paneli
│   └── app.js                     # Nagrywanie z mikrofonu, VU/EM84, wyzwalacz Wi-Fi, UI agenta i BT
├── security_agent/
│   ├── agent.py                   # Autonomiczny agent Ollama gemma4:e2b (tryb security i snapshots)
│   ├── tools.py                   # Narzędzia agenta (notatki.txt, snapshoty, wysyłka BT)
│   ├── bluetooth_bridge.py        # Serwer Windows WinRT BLE GATT do powiadomień na Androida
│   ├── acp_server.py              # Serwer Agent Client Protocol (ACP v1) po stdio
│   ├── acp.json                   # Konfiguracja JetBrains ACP + MCP (wewnątrz security_agent/)
│   ├── mcp_server.py              # Serwer MCP (FastMCP) udostępniający 8 narzędzi w JetBrains
│   └── mcp.json                   # Gotowy snippet MCP do ustawień JetBrains IDE
└── android_app/                   # Natywny projekt Android Studio (Kotlin, BLE Foreground Service)
```

---

## Wymagania wstępne

| Komponent | Wymagana wersja / uwaga |
| :--- | :--- |
| **System operacyjny** | Windows 10 / 11 (dla sprawdzania Wi-Fi przez `netsh` oraz natywnego serwera WinRT BLE GATT) |
| **Node.js + npm** | Node.js 18+ (testowane na Node 22) |
| **Python** | Python 3.11 – 3.13 |
| **FFmpeg** | Dostępny w zmiennej `PATH` (`ffmpeg -version`) |
| **Ollama** | Zainstalowany i uruchomiony serwer Ollama (**wymagane uruchomienie przez `ollama serve`**) + pobrany model `gemma4:e2b` |
| **Google Cloud** | Plik klucza konta serwisowego `key.json` z włączonym **Cloud Speech-to-Text API** |
| **Android Studio** *(opcjonalnie)* | Do zbudowania i wgrania aplikacji `android_app/` na fizyczny telefon Android (min. Android 8.0 / API 26, JDK 17) |

---

## Instalacja krok po kroku (po pobraniu z Gita)

### 1. Sklonuj repozytorium
```powershell
git clone <ADRES_TWOJEGO_REPOZYTORIUM>
cd radio
```

### 2. Zainstaluj zależności Node.js / Electron
```powershell
npm install
```

### 3. Przygotuj środowisko Python i zainstaluj pakiety
Zalecane jest utworzenie lokalnego środowiska wirtualnego `.venv` w katalogu projektu (Electron automatycznie wykrywa `.venv\Scripts\python.exe`, a w razie jego braku lokalną instalację Pythona w `%LOCALAPPDATA%\Programs\Python\` lub zmienną `PYTHON_PATH`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install --upgrade pip
pip install google-cloud-speech google-auth ollama httpx mcp bleak bless
```

> Jeśli na Windows korzystasz z Pythona 3.13, instalacja `bleak` i `bless` automatycznie doinstaluje wymagane natywne pakiety `winrt-windows-devices-bluetooth*` oraz `pywin32`.

### 4. Zainstaluj `ffmpeg` (jeśli nie masz w `PATH`)
```powershell
winget install Gyan.FFmpeg
```
Po instalacji otwórz nowy terminal i sprawdź:
```powershell
ffmpeg -version
```

### 5. Dodaj klucz Google Cloud Speech-to-Text (`key.json`)
Plik `key.json` znajduje się w `.gitignore` i nie jest przechowywany w repozytorium Git.
1. W Google Cloud Console włącz **Cloud Speech-to-Text API**.
2. Utwórz konto serwisowe (Service Account), wygeneruj klucz JSON i zapisz go w katalogu głównym projektu jako:
   ```text
   <folder_projektu>\key.json
   ```

### 6. Zainstaluj, uruchom (`ollama serve`) i pobierz model w Ollama
1. Zainstaluj [Ollama](https://ollama.com/download).
2. **Uruchom serwer Ollama** w osobnym oknie terminala (musi być stale włączony podczas działania aplikacji, nasłuchuje na `http://127.0.0.1:11434`):
   ```powershell
   ollama serve
   ```
3. W drugim terminalu pobierz model używany przez agenta:
   ```powershell
   ollama pull gemma4:e2b
   ```

### 7. Szybki test konfiguracji środowiska
Uruchom w katalogu projektu (przy aktywnym `.venv`):
```powershell
python main.py --check
python security_agent/agent.py --check
```
Oba polecenia powinny zwrócić `"ok": true`.

---

## Uruchomienie aplikacji desktopowej (Electron)

Przed startem aplikacji upewnij się, że serwer Ollama jest włączony (w osobnym terminalu uruchom `ollama serve`):

```powershell
# Terminal 1 — serwer lokalnego modelu AI
ollama serve

# Terminal 2 — aplikacja retro radia Electron
npm start
```

> Skrypt startowy `electron/start.js` automatycznie czyści zmienną środowiskową `ELECTRON_RUN_AS_NODE`, więc `npm start` działa poprawnie również z wbudowanego terminala VS Code / JetBrains / Antigravity.

### Jak korzystać z radia
1. **Nagrywanie i transkrypcja:** wybierz mikrofon i język (`pl-PL` domyślnie), kliknij **ROZPOCZNIJ NAGRANIE**, a po zakończeniu **ZAKOŃCZ NAGRANIE**. Tekst pojawi się na *Taśmie Transkrypcji* oraz zapisze w `transkrypcja.txt`.
2. **Agent Bezpieczeństwa:** przy włączonym przełączniku **AUTO-AGENT** każda transkrypcja jest automatycznie analizowana przez `gemma4:e2b`. Wykryte zagrożenia są dopisywane do `notatki.txt` i natychmiast rozsyłane przez Bluetooth na podłączony telefon Android.
3. **Kolejka linków i snapshoty offline:** po prawej stronie dodaj adresy URL i wybierz czas ładowania (`10s` / `12s` / `15s`). Gdy Wi-Fi w laptopie zniknie, a następnie wróci (`OFF → ON`), agent automatycznie pobierze kompletne strony (HTML + CSS + JS + grafiki, bez okienek cookies/RODO) do folderu `snapshots/`. Możesz też użyć przycisku **▶ Pobierz teraz** do ręcznego testu.
4. **Wskaźniki w prawym górnym rogu:**
   - **`WI-FI`** — zielony (połączono) / czerwony (brak Wi-Fi); kliknięcie odświeża stan.
   - **`BT`** — czerwony (Bluetooth wyłączony w Windows) / bursztynowy (nadajnik BLE aktywny) / zielony (`BT: ANDROID (1)` — telefon połączony).

---

## Uruchomienie aplikacji mobilnej Android (`android_app/`)

Aplikacja odbiera powiadomienia alarmowe z agenta bezpośrednio przez **Bluetooth Low Energy (BLE)** — **bez Wi-Fi i bez internetu**.

1. Otwórz folder `android_app` w **Android Studio** (*File → Open*).
2. Upewnij się, że w `android_app/local.properties` ustawiona jest Twoja ścieżka do Android SDK (Android Studio wygeneruje ten plik automatycznie przy otwarciu projektu):
   ```properties
   sdk.dir=C\:\\Users\\<TWOJA_NAZWA>\\AppData\\Local\\Android\\Sdk
   ```
3. Podłącz **fizyczny telefon Android** przez USB (z włączonym *Debugowaniem USB* — emulator Androida nie obsługuje fizycznego Bluetooth).
4. Kliknij **Run ▶** w Android Studio (wymagane JDK 17 i Android SDK 35).
5. Włącz **Bluetooth** na laptopie oraz na telefonie Android (możesz całkowicie wyłączyć Wi-Fi i dane komórkowe).
6. Po uruchomieniu aplikacji na telefonie przyznaj uprawnienia Bluetooth i powiadomień — aplikacja automatycznie wykryje laptop po UUID usługi (`d10a7400-1974-4b1e-9a55-d10a57740001`) bez ręcznego parowania PIN-em.
7. W aplikacji Electron na laptopie wskaźnik `BT` zmieni kolor na zielony (`BT: ANDROID (1)`). Kliknij **`BT Android`** (lub nagraj komunikat o zagrożeniu), aby przetestować natychmiastowe powiadomienie alarmowe na telefonie.

Więcej szczegółów znajdziesz w [android_app/README.md](android_app/README.md).

---

## Integracja z JetBrains IDE (ACP + MCP)

Projekt zawiera gotowe serwery **ACP** (`security_agent/acp_server.py`) i **MCP** (`security_agent/mcp_server.py`), które pozwalają uruchamiać funkcje agenta bezpośrednio z IntelliJ IDEA, PyCharm, WebStorm, Rider itp.

Ponieważ JetBrains `acp.json` wymaga **pełnych ścieżek absolutnych** (nie rozwija makr typu `$PROJECT_DIR$` ani `~`), po sklonowaniu repozytorium na nowym komputerze wystarczy uruchomić wbudowany skrypt konfiguracyjny:

### 1. Wygenerowanie lokalnych plików `acp.json` i `mcp.json`
```powershell
npm run setup:acp
```
Polecenie automatycznie wykrywa bieżący folder projektu oraz lokalnego Pythona (`.venv` lub Pythona z systemu) i aktualizuje:
- `acp.json` (w katalogu głównym),
- `security_agent/acp.json` (w katalogu wewnętrznym agenta),
- `security_agent/mcp.json`.

### 2. Automatyczna instalacja w globalnym `~/.jetbrains/acp.json`
Aby od razu dopisać/zaktualizować agenta w globalnej konfiguracji JetBrains (`%USERPROFILE%\.jetbrains\acp.json`, bez nadpisywania innych istniejących agentów):
```powershell
npm run setup:acp:install
```
*(Opcjonalnie możesz wymusić konkretnego Pythona przez zmienną `$env:PYTHON_PATH` przed uruchomieniem skryptu.)*

### 3. Udostępnienie narzędzi dowolnemu agentowi w JetBrains (MCP)
- W IDE otwórz **Settings → Tools → AI Assistant → Model Context Protocol (MCP)** i wklej wygenerowaną zawartość [security_agent/mcp.json](security_agent/mcp.json).
- Zrestartuj okno **AI Chat** — zyskasz zarówno agenta `Radio Security Agent (gemma4:e2b)`, jak i 8 narzędzi MCP (`analyze_security_transcript`, `read_latest_transcript`, `read_security_notes`, `append_security_note`, `capture_webpage_snapshot`, `list_saved_snapshots`, `manage_link_queue`, `check_agent_status`) dostępnych dla każdego innego agenta w IDE.

---

## Uruchamianie modułów z linii poleceń (CLI)

```powershell
# Samodzielna transkrypcja pliku recording.mp3 -> transkrypcja.txt
python main.py

# Samodzielna analiza bezpieczeństwa pliku transkrypcja.txt
python security_agent/agent.py

# Analiza podanego tekstu
python security_agent/agent.py --text "Uwaga, wykryto pożar w serwerowni!"

# Ręczne uruchomienie serwera Bluetooth BLE GATT (bez Electrona)
python security_agent/bluetooth_bridge.py --daemon

# Wysłanie testowego alertu Bluetooth do uruchomionego demona
python security_agent/bluetooth_bridge.py --test-push
```

---

## Rozwiązywanie problemów

- **Electron nie znajduje Pythona / pakietu `google-cloud-speech`:** ustaw zmienną środowiskową `PYTHON_PATH` wskazującą dokładny plik `python.exe` (np. `$env:PYTHON_PATH = "C:\sciezka\do\.venv\Scripts\python.exe"`) przed uruchomieniem `npm start`.
- **Status `AGENT: OFFLINE`:** upewnij się, że serwer Ollama został włączony poleceniem `ollama serve` oraz że model jest pobrany (`ollama list` powinno pokazać `gemma4:e2b`).
- **Status `BT: OFF`:** włącz Bluetooth w ustawieniach Windows — serwer BLE GATT uruchomi się automatycznie w ciągu kilku sekund bez restartu aplikacji.
- **Brak reakcji snapshotów przy uruchomieniu z włączonym Wi-Fi:** to zamierzone działanie — wyzwalacz uruchamia pobieranie dopiero po zaniku i powrocie Wi-Fi (`OFF → ON`). Do ręcznego testu użyj przycisku **▶ Pobierz teraz**.
