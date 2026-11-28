"""Build or verify the self-contained assets for a native plugin."""

import argparse
import json
import os
import re
import shlex
import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parent / "assets"
ROOT_VARIABLE = "${CLAUDE_PLUGIN_ROOT}"
LAUNCHER = ROOT_VARIABLE + "/hooks/bin/tj_hook"
ASSETS = (
    "hooks/bin/tj_hook",
    "hooks/bin/tj_hook.exe",
    ".codex-plugin/windows_command.py",
    "hooks/load_markdown.py",
    "tests/test_packaged_hooks.py",
)


def shell_argument(value: str) -> str:
    # Leave the path in the environment. Substituting a checkout into shell source
    # would make quotes and dollar signs in a directory name change the command.
    return (
        '"$PLUGIN_ROOT"'.join(
            shlex.quote(part) if part else "" for part in value.split(ROOT_VARIABLE)
        )
        or "''"
    )


def codex_hooks(root: Path) -> bytes:
    manifest = json.loads((root / "hooks/hooks.json").read_text(encoding="utf-8"))
    for event, groups in manifest["hooks"].items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", event):
            raise ValueError(f"invalid hook event {event!r}")
        for group_number, group in enumerate(groups):
            for index, handler in enumerate(group["hooks"]):
                if handler["type"] != "command":
                    continue
                args = handler.pop("args", None)
                if (
                    handler["command"] != LAUNCHER
                    or not isinstance(args, list)
                    or len(args) < 2
                    or args[0] != "--"
                ):
                    raise ValueError(
                        f"{event} hook {group_number}/{index} must use {LAUNCHER} with -- and a command"
                    )
                if "commandWindows" in handler or "shell" in handler:
                    raise ValueError(
                        f"{event} hook {group_number}/{index} overrides the shared launcher"
                    )
                handler["command"] = " ".join(
                    shell_argument(arg) for arg in (LAUNCHER, *args)
                )
                # Both cmd and PowerShell accept this literal command. pythonw is
                # a GUI program. No install path or user argument enters shell text.
                handler["commandWindows"] = (
                    'pythonw -I -c "import os,runpy;'
                    "runpy.run_path(os.path.join(os.environ['PLUGIN_ROOT'],'.codex-plugin','windows_command.py'),"
                    f"run_name='__main__')\" {event} {group_number} {index}"
                )
    return (json.dumps(manifest, indent=2) + "\n").encode()


def bundle(root: Path, *, check: bool) -> None:
    claude = json.loads(
        (root / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
    )
    if "hooks" in claude:
        raise ValueError("Claude must discover its bundled hooks/hooks.json")
    codex_path = root / ".codex-plugin/plugin.json"
    codex = (
        json.loads(codex_path.read_text(encoding="utf-8"))
        if codex_path.exists()
        else {}
    )
    # Preserve provider-specific settings. Both clients install the same named plugin.
    for key in (
        "name",
        "description",
        "author",
        "version",
        "homepage",
        "repository",
        "license",
        "keywords",
    ):
        codex.pop(key, None)
        if key in claude:
            codex[key] = claude[key]
    codex["hooks"] = "./.codex-plugin/hooks.json"
    outputs = {
        root / ".codex-plugin/hooks.json": codex_hooks(root),
        codex_path: (json.dumps(codex, indent=2, sort_keys=True) + "\n").encode(),
    }
    outputs.update({root / name: (SOURCE / name).read_bytes() for name in ASSETS})
    for path, data in outputs.items():
        if check:
            if not path.is_file() or path.read_bytes() != data:
                raise ValueError(f"bundle differs from plugin-tools at {path}")
            if (
                path.name == "tj_hook"
                and os.name == "posix"
                and not os.access(path, os.X_OK)
            ):
                raise ValueError(f"POSIX launcher must be executable at {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            if path.name == "tj_hook":
                path.chmod(0o755)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plugin", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        bundle(args.plugin, check=args.check)
    except (OSError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
