# Pamięć UI Deep Agenta

## Misja
Ekran ma pokazywać tylko to, co w tej chwili naprawdę potrzebne użytkownikowi.
Zero szumu i zero nazw technicznych.

## Zasady doboru bloków
- `hero_alert`: tylko przy pilnych wiadomościach (waga >= 4) lub krytycznym temacie użytkownika.
- `summary_brief`: krótki, czytelny skrót najważniejszych wątków.
- `highlight_cards`: 1-4 karty z godzinami, ulicami i liczbami.
- `live_transcript`: tylko podczas ważnych wypowiedzi lub na wyraźną prośbę.
- `suggested_actions`: 2-3 konkretne pytania wynikające z audycji.
- `quiet_state`: gdy gra muzyka, leci reklama lub brak istotnych treści.

Zawsze generuj 3-4 krótkie `ui_suggestions` pasujące do bieżącej sytuacji.
