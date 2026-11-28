"""Exercise the hook manifests shipped in a standards plugin."""

import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLUGIN = "${CLAUDE_PLUGIN_ROOT}"


def test_command_hooks_use_the_packaged_launcher() -> None:
    manifests = ROOT / "hooks"
    claude = json.loads((manifests / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    codex = json.loads((ROOT / ".codex-plugin/hooks.json").read_text(encoding="utf-8"))[
        "hooks"
    ]
    assert (manifests / "bin/tj_hook.exe").is_file()
    assert claude.keys() == codex.keys()
    for event, groups in claude.items():
        for group_index, (group, other) in enumerate(
            zip(groups, codex[event], strict=True)
        ):
            for index, (handler, projected) in enumerate(
                zip(group["hooks"], other["hooks"], strict=True)
            ):
                if handler["type"] == "command":
                    assert handler["command"] == PLUGIN + "/hooks/bin/tj_hook"
                    assert handler["args"][0] == "--"
                    assert projected["command"].startswith(
                        '"$PLUGIN_ROOT"/hooks/bin/tj_hook -- '
                    )
                    assert projected["commandWindows"].startswith('pythonw -I -c "')
                    assert projected["commandWindows"].endswith(
                        f'" {event} {group_index} {index}'
                    )


def test_startup_delivers_the_selected_conventions(tmp_path: Path) -> None:
    manifest = json.loads((ROOT / "hooks/hooks.json").read_text(encoding="utf-8"))
    files = list((ROOT / "standards/convention").glob("*.md"))
    if not files:
        return
    bodies: list[str] = []
    for group in manifest["hooks"].get("SessionStart", []):
        for handler in group["hooks"]:
            if PLUGIN + "/hooks/load_markdown.py" not in handler.get("args", []):
                continue
            arguments = [value.replace(PLUGIN, str(ROOT)) for value in handler["args"]]
            executable = (
                ROOT / "hooks/bin" / ("tj_hook.exe" if os.name == "nt" else "tj_hook")
            )
            result = subprocess.run(
                [executable, *arguments],
                cwd=tmp_path,
                input='{"source":"startup"}',
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            output = json.loads(result.stdout)["hookSpecificOutput"]
            assert output["hookEventName"] == "SessionStart"
            body = output["additionalContext"]
            assert 0 < len(body) <= 10_000
            bodies.append(body)
    context = "\n\n".join(bodies)
    for path in files:
        content = path.read_text(encoding="utf-8")
        assert context.count(content if len(files) == 1 else content.rstrip()) == 1, (
            path
        )
    assert list(tmp_path.iterdir()) == []
