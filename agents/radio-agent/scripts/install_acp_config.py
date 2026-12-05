"""Dopisuje Radio Agenta do ~/.jetbrains/acp.json (JetBrains Air), z kopią zapasową pliku.

Użycie:  python scripts/install_acp_config.py [--stub] [--name "Radio Agent"] [--config PLIK]
Sprawdź format w dokumentacji Air; skrypt zachowuje wszystkie inne wpisy w pliku.
"""

import argparse
import json
import os
import shutil
import time
from pathlib import Path

AGENT_DIR = Path(__file__).resolve().parents[1]
AGENTS_DIR = AGENT_DIR.parent


def build_entry(stub: bool) -> dict:
    args = [
        "run",
        "--project",
        str(AGENTS_DIR),
        "python",
        "-m",
        "radio_agent.acp_server",
    ]
    if stub:
        args.append("--stub")
    return {
        "command": shutil.which("uv") or "uv",
        "args": args,
        "env": {
            "PYTHONPATH": os.pathsep.join([str(AGENT_DIR / "src"), str(AGENTS_DIR)])
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="Radio Agent")
    ap.add_argument(
        "--stub", action="store_true", help="tryb diagnostyczny (bez modelu)"
    )
    ap.add_argument("--config", default=str(Path.home() / ".jetbrains" / "acp.json"))
    a = ap.parse_args()

    path = Path(a.config)
    path.parent.mkdir(parents=True, exist_ok=True)
    cfg = (
        json.loads(path.read_text())
        if path.exists() and path.read_text().strip()
        else {}
    )
    if path.exists():
        shutil.copy(path, path.with_suffix(f".json.bak-{int(time.time())}"))
    cfg.setdefault("agent_servers", {})[a.name] = build_entry(a.stub)
    path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    print(f"Zapisano wpis '{a.name}' w {path}")
    print(
        json.dumps({a.name: cfg["agent_servers"][a.name]}, indent=2, ensure_ascii=False)
    )


if __name__ == "__main__":
    main()
