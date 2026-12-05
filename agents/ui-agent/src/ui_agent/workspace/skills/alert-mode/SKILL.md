---
name: alert-mode
description: "Tryb pilnych alertów dla notatek o wadze 4-5 lub prośby o samych alertach."
---

# Tryb pilnych alertów

1. Wywołaj `inspect_radio_data` i odfiltruj notatki przez `get_notes_by_topic(min_importance=4)`.
2. Ustaw `mood="alert"`.
3. Dodaj `hero_alert` z miejscem, godziną i skutkami.
4. Opcjonalnie dodaj maksymalnie 2 powiązane karty i pytania o objazdy lub bezpieczeństwo.
5. Ukryj `live_transcript`, chyba że użytkownik prosił inaczej.
