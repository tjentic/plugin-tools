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


LIMIT = 10_000  # The native clients shorten a longer SessionStart response.


def skill_body(path: Path) -> str:
    """Read a skill as a session receives it, without its YAML frontmatter."""
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "---" and "---" in lines[1:], f"{path}: missing frontmatter"
    return "\n".join(lines[lines.index("---", 1) + 1 :]).strip()


def startup_skills(root: Path) -> list[tuple[list[str], list[Path]]]:
    """List each SessionStart loader's arguments with the skill files it names."""
    manifest = json.loads((root / "hooks/hooks.json").read_text(encoding="utf-8"))
    loader = PLUGIN + "/hooks/load_markdown.py"
    calls = []
    for group in manifest["hooks"].get("SessionStart", []):
        for handler in group["hooks"]:
            arguments = handler.get("args", [])
            if loader in arguments:
                names = arguments[arguments.index(loader) + 1 :]
                skills = [root / "skills" / name / "SKILL.md" for name in names]
                calls.append((arguments, skills))
    return calls


def check_startup_rules(root: Path, tmp_path: Path) -> None:
    calls = startup_skills(root)
    named = [skill for _, skills in calls for skill in skills]
    assert len(named) == len(set(named)), "a skill is delivered more than once"
    bodies: list[str] = []
    for arguments, skills in calls:
        assert skills, "name at least one skill for the loader"
        executable = (
            root / "hooks/bin" / ("tj_hook.exe" if os.name == "nt" else "tj_hook")
        )
        result = subprocess.run(
            [executable, *(value.replace(PLUGIN, str(root)) for value in arguments)],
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
        # Fail rather than let the client truncate a rule. Split the group instead.
        assert 0 < len(body) <= LIMIT, (
            f"{len(body)} characters from {[skill.parent.name for skill in skills]}"
        )
        assert body == "\n\n".join(skill_body(skill) for skill in skills)
        bodies.append(body)
    context = "\n\n".join(bodies)
    for skill in named:
        assert context.count(skill_body(skill)) == 1, skill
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
