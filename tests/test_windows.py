import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows window events")
@pytest.mark.parametrize(
    "entry", ["built", "bundled", "node-exec", "codex-cmd", "codex-powershell"]
)
def test_launcher_console_is_never_shown(entry: str, tmp_path: Path) -> None:
    if sys.platform == "win32":
        from tests.window_events import window_events

        probe = (
            "import ctypes,json; k=ctypes.WinDLL('kernel32'); "
            "k.GetConsoleWindow.restype=ctypes.c_void_p; "
            "print(json.dumps(k.GetConsoleWindow()),flush=True)"
        )
        code = (
            f"exec({probe!r}); import subprocess,sys; "
            f"subprocess.run([sys.executable,'-c',{probe!r}],check=True)"
        )
        with window_events() as (shown, pump):
            root = tmp_path / "plugin with spaces & apostrophe's"
            shutil.copytree(ROOT / "hooks", root / "hooks")
            launcher = root / "hooks/bin/tj_hook.exe"
            program = [sys.executable, "-u", "-c", code]
            flags = 0
            if entry == "built":
                command = [str(ROOT / "target/release/tj_hook.exe"), "--", *program]
            elif entry == "bundled":
                command = [str(launcher), "--", *program]
            elif entry == "node-exec":
                # Exercise extensionless lookup with the POSIX shim beside the PE.
                flags = subprocess.CREATE_NO_WINDOW
                command = [
                    "node",
                    "-e",
                    "const p=require('node:child_process').spawnSync(process.argv[1],process.argv.slice(2),{stdio:'inherit'});process.exit(p.status??99)",
                    str(launcher.with_suffix("")),
                    "--",
                    *program,
                ]
            else:
                manifest = {
                    "hooks": {
                        "SessionStart": [
                            {
                                "hooks": [
                                    {
                                        "type": "command",
                                        "command": "${CLAUDE_PLUGIN_ROOT}/hooks/bin/tj_hook",
                                        "args": ["--", *program],
                                    }
                                ]
                            }
                        ]
                    }
                }
                (root / "hooks/hooks.json").write_text(
                    json.dumps(manifest), encoding="utf-8"
                )
                (root / ".codex-plugin").mkdir()
                (root / ".codex-plugin/plugin.json").write_text(
                    '{"hooks":"./hooks/codex.json"}', encoding="utf-8"
                )
                (root / ".claude-plugin").mkdir()
                (root / ".claude-plugin/plugin.json").write_text("{}", encoding="utf-8")
                subprocess.run(
                    [sys.executable, str(ROOT / "bundle.py"), str(root)], check=True
                )
                config = json.loads(
                    (root / "hooks/codex.json").read_text(encoding="utf-8")
                )
                hook_command = config["hooks"]["SessionStart"][0]["hooks"][0][
                    "commandWindows"
                ]
                if entry == "codex-cmd":
                    # Match the native host's raw /C command line.
                    command = f'cmd.exe /d /s /c "{hook_command}"'
                else:
                    command = [
                        "pwsh",
                        "-NoProfile",
                        "-NonInteractive",
                        "-Command",
                        hook_command,
                    ]
                flags = subprocess.CREATE_NO_WINDOW
            with subprocess.Popen(
                command,
                env={**os.environ, "PLUGIN_ROOT": str(root)},
                creationflags=flags,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            ) as launched:
                deadline = time.monotonic() + 30
                while True:
                    pump()
                    if launched.poll() is not None:
                        break
                    if time.monotonic() > deadline:
                        launched.kill()
                        pytest.fail("console probe did not finish")
                    time.sleep(0.005)
                stdout, stderr = launched.communicate(timeout=5)
                assert launched.returncode == 0, stderr
        windows = [json.loads(line) for line in stdout.splitlines()]
        assert len(windows) == 2 and windows[0] and windows[0] == windows[1]
        assert not set(shown).intersection(windows)
