"""Jednorazowe wczytanie zbioru procedur pierwszej pomocy do lokalnej bazy (potem wszystko działa offline).

Przykłady (z siecią, jednorazowo):
  python scripts/ingest_procedures.py --hf i-am-mushfiq/FirstAidQA
  python scripts/ingest_procedures.py --hf ericrisco/medrescue --source medrescue
Bez sieci (plik pobrany ręcznie: .csv / .json / .jsonl):
  python scripts/ingest_procedures.py --file FirstAidQA.csv --source FirstAidQA

Ponowne uruchomienie podmienia rekordy tego samego źródła (bez duplikatów).
Uwaga: licencję zbioru sprawdź na jego stronie i podaj w --license (trafia do /procedura i dokumentacji).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from radio_agent.config import Settings  # noqa: E402
from radio_agent.procedures import ProcedureStore, read_rows  # noqa: E402

KNOWN = {
    "i-am-mushfiq/FirstAidQA": {
        "source": "FirstAidQA",
        "description": "5500 syntetycznych par pytanie-odpowiedź (pierwsza pomoc), angielski",
    },
    "ericrisco/medrescue": {
        "source": "medrescue",
        "description": "Zbiór procedur ratunkowych (medrescue)",
    },
}


def load_hf(name: str, split: str | None) -> list[dict]:
    try:
        from datasets import load_dataset
    except ImportError:
        sys.exit(
            "Brak pakietu 'datasets' (pip install datasets) albo pobierz plik ręcznie i użyj --file."
        )
    ds = load_dataset(name)
    parts = [ds[split]] if split else list(ds.values())
    return [dict(r) for part in parts for r in part]


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument(
        "--hf", help="nazwa zbioru na Hugging Face, np. i-am-mushfiq/FirstAidQA"
    )
    src.add_argument("--file", type=Path, help="plik .csv / .json / .jsonl")
    ap.add_argument("--split", help="split zbioru HF (domyślnie wszystkie)")
    ap.add_argument(
        "--source",
        help="etykieta źródła do cytowania (domyślnie z nazwy zbioru / pliku)",
    )
    ap.add_argument("--url", default="", help="adres zbioru (do dokumentacji)")
    ap.add_argument(
        "--license", default="", help="licencja zbioru (sprawdź na stronie zbioru)"
    )
    ap.add_argument("--language", default="en")
    ap.add_argument(
        "--db",
        type=Path,
        default=None,
        help="ścieżka bazy (domyślnie RADIO_PROCEDURES_DB)",
    )
    a = ap.parse_args()

    if a.hf:
        known = KNOWN.get(a.hf, {})
        rows = load_hf(a.hf, a.split)
        source = a.source or known.get("source") or a.hf.split("/")[-1]
        url = a.url or f"https://huggingface.co/datasets/{a.hf}"
        description = known.get("description", "")
    else:
        rows = read_rows(a.file)
        source = a.source or a.file.stem
        url, description = a.url, ""

    store = ProcedureStore(a.db or Settings.from_env().procedures_db)
    n = store.replace_source(
        source,
        rows,
        url=url,
        license=a.license,
        language=a.language,
        description=description,
    )
    print(
        f"Wczytano {n} procedur ze źródła '{source}' (wierszy wejściowych: {len(rows)}) do {store.path}"
    )
    print(f"FTS5: {'tak' if store.fts else 'nie (wyszukiwanie zapasowe LIKE)'}")
    if not a.license:
        print(
            "UWAGA: nie podano --license; sprawdź licencję zbioru i uzupełnij dokumentację.",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
