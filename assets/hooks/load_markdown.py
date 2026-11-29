"""Send the full instructions of the plugin's selected skills as SessionStart context."""

import json
import sys
from pathlib import Path

FENCE = "---"


def instructions(text: str) -> str:
    """Return a skill's Markdown body without its YAML frontmatter."""
    lines = text.splitlines()
    if lines and lines[0] == FENCE and FENCE in lines[1:]:
        lines = lines[lines.index(FENCE, 1) + 1 :]
    return "\n".join(lines).strip()


def main() -> None:
    skills = Path(__file__).resolve().parents[1] / "skills"
    if not sys.argv[1:]:
        raise SystemExit("supply at least one skill name")
    # Skills are separated by one blank line, in the order the hook names them.
    context = "\n\n".join(
        instructions((skills / name / "SKILL.md").read_text(encoding="utf-8"))
        for name in sys.argv[1:]
    )
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "SessionStart",
                    "additionalContext": context,
                }
            }
        )
    )


if __name__ == "__main__":
    main()
