import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows window events")
@pytest.mark.parametrize(
    "entry", ["built", "bundled", "node-exec", "codex-cmd", "codex-powershell"]
)
def test_launcher_console_is_never_shown(entry: str, tmp_path: Path) -> None:
    if sys.platform == "win32":
        user = ctypes.WinDLL("user32", use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(
            None,
            wintypes.HANDLE,
            wintypes.DWORD,
            wintypes.HWND,
            wintypes.LONG,
            wintypes.LONG,
            wintypes.DWORD,
            wintypes.DWORD,
        )
        shown: set[int] = set()

        def on_show(
            hook: int,
            event: int,
            window: int,
            object_id: int,
            child_id: int,
            thread_id: int,
            timestamp: int,
        ) -> None:
            if object_id == 0 and child_id == 0:
                shown.add(window)

        callback = callback_type(on_show)
        user.SetWinEventHook.argtypes = [
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.HMODULE,
            callback_type,
            wintypes.DWORD,
            wintypes.DWORD,
            wintypes.DWORD,
        ]
        user.SetWinEventHook.restype = wintypes.HANDLE
        user.UnhookWinEvent.argtypes = [wintypes.HANDLE]
        user.PeekMessageW.argtypes = [
            ctypes.POINTER(wintypes.MSG),
            wintypes.HWND,
            wintypes.UINT,
            wintypes.UINT,
            wintypes.UINT,
        ]
        user.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
        user.DispatchMessageW.restype = ctypes.c_ssize_t
        hook = user.SetWinEventHook(0x8002, 0x8002, None, callback, 0, 0, 0)
        assert hook
        # Calibrate the observer with a deliberately off-screen, non-activating
        # window. A test on a desktop where show events cannot be seen must fail.
        user.CreateWindowExW.argtypes = [
            wintypes.DWORD,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.DWORD,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.c_int,
            wintypes.HWND,
            wintypes.HMENU,
            wintypes.HINSTANCE,
            wintypes.LPVOID,
        ]
        user.CreateWindowExW.restype = wintypes.HWND
        user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user.DestroyWindow.argtypes = [wintypes.HWND]
        sentinel = user.CreateWindowExW(
            0x08000080,
            "STATIC",
            "hook observer",
            0x80000000,
            -32000,
            -32000,
            1,
            1,
            None,
            None,
            None,
            None,
        )
        assert sentinel
        user.ShowWindow(sentinel, 4)
        probe = (
            "import ctypes,json; k=ctypes.WinDLL('kernel32'); "
            "k.GetConsoleWindow.restype=ctypes.c_void_p; "
            "print(json.dumps(k.GetConsoleWindow()),flush=True)"
        )
        code = (
            f"exec({probe!r}); import subprocess,sys; "
            f"subprocess.run([sys.executable,'-c',{probe!r}],check=True)"
        )
        try:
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
                    message = wintypes.MSG()
                    while user.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
                        user.DispatchMessageW(ctypes.byref(message))
                    if launched.poll() is not None:
                        break
                    if time.monotonic() > deadline:
                        launched.kill()
                        pytest.fail("console probe did not finish")
                    time.sleep(0.005)
                stdout, stderr = launched.communicate(timeout=5)
                assert launched.returncode == 0, stderr
        finally:
            user.DestroyWindow(sentinel)
            user.UnhookWinEvent(hook)
        assert sentinel in shown, "this desktop did not deliver the calibration event"
        windows = [json.loads(line) for line in stdout.splitlines()]
        assert len(windows) == 2 and windows[0] and windows[0] == windows[1]
        assert not shown.intersection(windows)
