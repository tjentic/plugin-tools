import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_checks_all_events_and_detects_stale_assets(tmp_path: Path) -> None:
    package = tmp_path / """plugin ' $x & with spaces"""
    for dirname in (".claude-plugin", ".codex-plugin", "hooks"):
        (package / dirname).mkdir(parents=True)
    (package / ".codex-plugin/plugin.json").write_text(
        '{"hooks":"./hooks/codex.json"}', encoding="utf-8"
    )
    (package / ".claude-plugin/plugin.json").write_text(
        '{"name":"example"}', encoding="utf-8"
    )
    handler = {
        "type": "command",
        "command": "${CLAUDE_PLUGIN_ROOT}/hooks/bin/tj_hook",
        "args": [
            "--",
            sys.executable,
            "-c",
            "import sys; print(sys.argv[1:])",
            "${CLAUDE_PLUGIN_ROOT}/a b",
            "x'y",
        ],
    }
    manifest = {"hooks": {"PostToolUse": [{"matcher": "Write", "hooks": [handler]}]}}
    registry = package / "hooks/hooks.json"
    registry.write_text(json.dumps(manifest), encoding="utf-8")
    command = [sys.executable, str(ROOT / "bundle.py"), str(package)]
    subprocess.run(command, check=True)
    subprocess.run([*command, "--check"], check=True)
    (package / ".claude-plugin/plugin.json").write_text(
        '{"name":"renamed"}', encoding="utf-8"
    )
    assert subprocess.run([*command, "--check"], check=False).returncode != 0
    subprocess.run(command, check=True)
    assert (
        json.loads((package / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))[
            "name"
        ]
        == "renamed"
    )
    config = json.loads((package / "hooks/codex.json").read_text(encoding="utf-8"))
    group = config["hooks"]["PostToolUse"][0]
    assert group["matcher"] == "Write"
    if os.name == "posix":
        result = subprocess.run(
            ["sh", "-c", group["hooks"][0]["command"]],
            env={**os.environ, "PLUGIN_ROOT": str(package)},
            capture_output=True,
            text=True,
            check=True,
        )
        assert result.stdout.strip() == repr([str(package / "a b"), "x'y"])
    (package / "hooks/load_markdown.py").write_text("", encoding="utf-8")
    assert subprocess.run([*command, "--check"], check=False).returncode != 0
    handler["command"] = "python"
    registry.write_text(json.dumps(manifest), encoding="utf-8")
    assert subprocess.run(command, check=False).returncode != 0
