"""Bridge a native Codex hook shell to the bundled GUI launcher on Windows."""

import json
import subprocess
import sys
from pathlib import Path


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    event, group, index = sys.argv[1:]
    manifest = json.loads((root / "hooks" / "hooks.json").read_text(encoding="utf-8"))
    handler = manifest["hooks"][event][int(group)]["hooks"][int(index)]
    arguments = [
        value.replace("${CLAUDE_PLUGIN_ROOT}", str(root)) for value in handler["args"]
    ]
    return subprocess.run(
        [root / "hooks" / "bin" / "tj_hook.exe", *arguments],
        stdin=sys.stdin,
        stdout=sys.stdout,
        stderr=sys.stderr,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
