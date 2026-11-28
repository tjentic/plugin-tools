"""Exercise the hook manifests shipped in a standards plugin."""

import argparse
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

PLUGIN = "${CLAUDE_PLUGIN_ROOT}"


def check_command_hooks(root: Path) -> None:
    manifests = root / "hooks"
    claude = json.loads((manifests / "hooks.json").read_text(encoding="utf-8"))["hooks"]
    codex = json.loads((root / ".codex-plugin/hooks.json").read_text(encoding="utf-8"))[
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


def check_startup_rules(root: Path, tmp_path: Path) -> None:
    manifest = json.loads((root / "hooks/hooks.json").read_text(encoding="utf-8"))
    files = list((root / "standards/convention").glob("*.md"))
    if not files:
        return
    bodies: list[str] = []
    for group in manifest["hooks"].get("SessionStart", []):
        for handler in group["hooks"]:
            if PLUGIN + "/hooks/load_markdown.py" not in handler.get("args", []):
                continue
            arguments = [value.replace(PLUGIN, str(root)) for value in handler["args"]]
            executable = (
                root / "hooks/bin" / ("tj_hook.exe" if os.name == "nt" else "tj_hook")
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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path)
    root = parser.parse_args().plugin.resolve()
    check_command_hooks(root)
    with TemporaryDirectory() as directory:
        check_startup_rules(root, Path(directory))


if __name__ == "__main__":
    main()
