import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECK = [sys.executable, str(ROOT / "tests/check_packaged_hooks.py")]


def make_plugin(root: Path, groups: list[list[str]], skills: dict[str, str]) -> None:
    (root / ".claude-plugin").mkdir(parents=True)
    (root / ".claude-plugin/plugin.json").write_text(
        '{"name":"example"}', encoding="utf-8"
    )
    handlers = [
        {
            "type": "command",
            "command": "${CLAUDE_PLUGIN_ROOT}/hooks/bin/tj_hook",
            "args": [
                "--",
                sys.executable,
                "-I",
                "${CLAUDE_PLUGIN_ROOT}/hooks/load_markdown.py",
                *names,
            ],
        }
        for names in groups
    ]
    (root / "hooks").mkdir()
    (root / "hooks/hooks.json").write_text(
        json.dumps({"hooks": {"SessionStart": [{"hooks": handlers}]}}),
        encoding="utf-8",
    )
    for name, body in skills.items():
        path = root / "skills" / name / "SKILL.md"
        path.parent.mkdir(parents=True)
        path.write_text(
            f"---\nname: {name}\ndescription: Use for {name}.\n---\n\n{body}\n",
            encoding="utf-8",
        )
    subprocess.run([sys.executable, str(ROOT / "bundle.py"), str(root)], check=True)


def startup_context(root: Path, *names: str) -> str:
    result = subprocess.run(
        [sys.executable, "-I", str(root / "hooks/load_markdown.py"), *names],
        capture_output=True,
        text=True,
        check=True,
    )
    output = json.loads(result.stdout)["hookSpecificOutput"]
    assert output["hookEventName"] == "SessionStart"
    context: str = output["additionalContext"]
    return context


def test_delivers_each_skill_body_without_its_frontmatter(tmp_path: Path) -> None:
    rules = {"naming": "# Naming\n\nName by role.", "errors": "# Errors\n\nSay why."}
    make_plugin(tmp_path, [["naming", "errors"]], rules)
    context = startup_context(tmp_path, "naming", "errors")
    assert context == "# Naming\n\nName by role.\n\n# Errors\n\nSay why."
    subprocess.run([*CHECK, str(tmp_path)], check=True)


def test_rejects_a_group_the_client_would_truncate(tmp_path: Path) -> None:
    rules = {"long": "# Long\n\n" + "word " * 2500, "short": "# Short\n\nKeep it."}
    make_plugin(tmp_path, [["long", "short"]], rules)
    failed = subprocess.run(
        [*CHECK, str(tmp_path)], capture_output=True, text=True, check=False
    )
    assert failed.returncode != 0
    assert "['long', 'short']" in failed.stderr


def test_rejects_a_skill_delivered_twice(tmp_path: Path) -> None:
    make_plugin(tmp_path, [["rule"], ["rule"]], {"rule": "# Rule\n\nOnce."})
    failed = subprocess.run(
        [*CHECK, str(tmp_path)], capture_output=True, text=True, check=False
    )
    assert failed.returncode != 0
    assert "more than once" in failed.stderr
