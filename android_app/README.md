# DIORA Alert BT — Aplikacja Android Studio (Kotlin)

Natywna aplikacja Android (Kotlin + BLE GATT Foreground Service), która łączy się bezpośrednio z laptopem przez **Bluetooth Low Energy (BLE)** całkowicie **bez internetu i bez Wi-Fi**, odbierając alarmy zagrożeń z czatbota/agenta `gemma4:e2b`.

## Jak działa bez internetu
1. Laptop (uruchomiona aplikacja Electron `npm start` lub `python security_agent/bluetooth_bridge.py --daemon`) uruchamia natywny serwer **Windows BLE GATT** z usługą:
   - Service UUID: `d10a7400-1974-4b1e-9a55-d10a57740001`
   - Characteristic UUID (`Read | Notify`): `d10a7400-1974-4b1e-9a55-d10a57740002`
2. Aplikacja na Androidzie uruchamia usługę w tle (`BleAlertService`, `foregroundServiceType="connectedDevice"`), automatycznie znajduje laptop po UUID usługi (nie trzeba nawet ręcznie parować PIN-em!), negocjuje MTU 247 i subskrybuje powiadomienia BLE.
3. Gdy agent wykryje zagrożenie i dopisze wpis do `notatki.txt` (albo klikniesz przycisk **`BT Android`** w radiu), laptop natychmiast wysyła pakiet JSON przez Bluetooth, a Android wyświetla głośne powiadomienie alarmowe (Heads-Up + wibracja + ekran blokady).

## Uruchomienie w Android Studio
1. Otwórz folder `c:\Users\micha\radio\android_app` w **Android Studio** (*File → Open*).
2. Poczekaj na synchronizację Gradle (używa zainstalowanego lokalnie `compileSdk 35` i zero zewnętrznych bibliotek BLE).
3. Podłącz fizyczny telefon Android po USB (z włączonym debugowaniem USB — emulator Androida nie ma fizycznego radia Bluetooth).
4. Włącz **Bluetooth** w Windows na laptopie oraz na telefonie Android (Wi-Fi i dane komórkowe mogą być całkowicie wyłączone!).
5. Uruchom radio na laptopie (`npm start`) i uruchom aplikację z Android Studio (**Run ▶**).
6. Przyznaj uprawnienia Bluetooth i powiadomień — w prawym górnym rogu radia na laptopie przycisk **`BT`** zaświeci się na **zielono (`BT: ANDROID (1)`)**.
7. Kliknij **`BT Android`** w aplikacji Electron (lub nagraj zagrożenie z mikrofonu), aby natychmiast zobaczyć powiadomienie na telefonie!
