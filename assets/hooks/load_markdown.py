"""Send the plugin's selected Markdown files as SessionStart context."""

import json
import sys
from pathlib import Path


def main() -> None:
    directory = Path(__file__).resolve().parents[1] / "standards" / "convention"
    if not sys.argv[1:]:
        raise SystemExit("supply at least one convention name")
    texts = [
        (directory / f"{name}.md").read_text(encoding="utf-8") for name in sys.argv[1:]
    ]
    # A single file is delivered verbatim. Groups use one blank line between rules.
    context = (
        texts[0] if len(texts) == 1 else "\n\n".join(text.rstrip() for text in texts)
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
