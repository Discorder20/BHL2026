"""Install the Crisis Radio & UI Agent in JetBrains Air's ACP configuration."""

import argparse
import json
import os
import shutil
import time
from pathlib import Path

UI_AGENT_DIR = Path(__file__).resolve().parents[1]
AGENTS_DIR = UI_AGENT_DIR.parent
RADIO_AGENT_DIR = AGENTS_DIR / "radio-agent"
AGENT_NAME = "Crisis Radio & UI Agent (BHL2026)"


def build_config() -> dict:
    return {
        "agent_servers": {
            AGENT_NAME: {
                "command": shutil.which("uv") or "uv",
                "args": [
                    "run",
                    "--project",
                    str(AGENTS_DIR),
                    "--extra",
                    "radio",
                    "python",
                    "-m",
                    "ui_agent.acp_server",
                ],
                "env": {
                    "PYTHONPATH": os.pathsep.join(
                        [
                            str(UI_AGENT_DIR / "src"),
                            str(RADIO_AGENT_DIR / "src"),
                            str(AGENTS_DIR),
                        ]
                    ),
                    "PYTHONUNBUFFERED": "1",
                },
                "use_idea_mcp": True,
                "use_custom_mcp": True,
            }
        }
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--config",
        default=str(Path.home() / ".jetbrains" / "acp.json"),
        help="Path to the JetBrains ACP configuration",
    )
    args = parser.parse_args()

    path = Path(args.config).expanduser()
    config = build_config()
    if path.exists():
        existing = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            raise ValueError(f"ACP configuration must be a JSON object: {path}")
        agent_servers = existing.setdefault("agent_servers", {})
        if not isinstance(agent_servers, dict):
            raise ValueError("'agent_servers' must be a JSON object")
        existing["agent_servers"].update(config["agent_servers"])
        config_to_write = existing
        backup = path.with_suffix(f".json.bak-{int(time.time())}")
        shutil.copy2(path, backup)
    else:
        config_to_write = config

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(config_to_write, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    example_path = UI_AGENT_DIR / "acp.json.example"
    example_path.write_text(
        json.dumps(config, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(f"Zapisano konfigurację ACP w: {path}")
    print(f"Przykładową konfigurację zapisano w: {example_path}")


if __name__ == "__main__":
    main()
