import json
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "install_acp.py"
AGENT_NAME = "Crisis Radio & UI Agent (BHL2026)"


def test_installer_preserves_existing_servers_and_writes_example(tmp_path):
    config_path = tmp_path / "acp.json"
    example_path = SCRIPT.parents[1] / "acp.json.example"
    config_path.write_text(
        json.dumps({"agent_servers": {"Existing Agent": {"command": "existing"}}}),
        encoding="utf-8",
    )

    try:
        subprocess.run(
            [sys.executable, str(SCRIPT), "--config", str(config_path)],
            check=True,
            capture_output=True,
            text=True,
        )

        result = json.loads(config_path.read_text(encoding="utf-8"))
        assert result["agent_servers"]["Existing Agent"] == {"command": "existing"}
        entry = result["agent_servers"][AGENT_NAME]
        assert entry["args"][-3:] == ["python", "-m", "ui_agent.acp_server"]
        assert entry["env"]["PYTHONUNBUFFERED"] == "1"
        assert len(list(tmp_path.glob("acp.json.bak-*"))) == 1

        example = json.loads(example_path.read_text(encoding="utf-8"))
        assert set(example["agent_servers"]) == {AGENT_NAME}
    finally:
        example_path.unlink(missing_ok=True)
