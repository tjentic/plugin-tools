"""Start the real native clients against an isolated plugin and loopback model."""

import gzip
import json
import os
import re
import select
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
RULE = "Fixture rule 67192 delivered by the packaged SessionStart hook."
MARKET = "window-test"
PLUGIN = "hook-fixture"


def write_json(path: Path, content: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(content), encoding="utf-8")


def make_fixture(root: Path) -> None:
    metadata = {"name": PLUGIN, "description": "Isolated Windows visibility test"}
    write_json(root / ".claude-plugin/plugin.json", metadata)
    handler = {
        "type": "command",
        "command": "${CLAUDE_PLUGIN_ROOT}/hooks/bin/tj_hook",
        "args": [
            "--",
            "python",
            "-I",
            "${CLAUDE_PLUGIN_ROOT}/hooks/load_markdown.py",
            "example",
        ],
    }
    write_json(
        root / "hooks/hooks.json", {"hooks": {"SessionStart": [{"hooks": [handler]}]}}
    )
    skill = root / "skills/example/SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(
        f"---\nname: example\ndescription: Fixture rule.\n---\n\n{RULE}\n",
        encoding="utf-8",
    )
    subprocess.run([sys.executable, str(ROOT / "bundle.py"), str(root)], check=True)


def prepare_plugin(market: Path) -> Path:
    source = os.environ.get("PLUGIN_TOOLS_TEST_PLUGIN")
    if source:
        checkout = Path(source).resolve()
        name = json.loads(
            (checkout / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
        )["name"]
        root = market / name
        paths = (
            subprocess.check_output(["git", "-C", str(checkout), "ls-files", "-z"])
            .decode()
            .split("\0")
        )
        for path in filter(None, paths):
            dest = root / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(checkout / path, dest)
    else:
        root = market / PLUGIN
        make_fixture(root)
    subprocess.run(
        [sys.executable, str(ROOT / "bundle.py"), "--check", str(root)], check=True
    )
    write_json(
        market / ".agents/plugins/marketplace.json",
        {
            "name": MARKET,
            "interface": {"displayName": "Window Test"},
            "plugins": [
                {
                    "name": root.name,
                    "source": {"source": "local", "path": "./" + root.name},
                    "policy": {
                        "installation": "AVAILABLE",
                        "authentication": "ON_INSTALL",
                    },
                    "category": "Productivity",
                }
            ],
        },
    )
    return root


def trust_fixture(codex: str, env: dict[str, str], project: Path, plugin: Path) -> None:
    # Use normal persisted trust for the single hook we just built. The test owns
    # this temporary CODEX_HOME and installs only the local fixture marketplace.
    with subprocess.Popen(
        [codex, "app-server"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
        cwd=project,
        env=env,
    ) as server:
        assert server.stdin and server.stdout

        def request(number: int, method: str, params: dict) -> dict:
            assert server.stdin and server.stdout
            server.stdin.write(
                json.dumps({"id": number, "method": method, "params": params}) + "\n"
            )
            server.stdin.flush()
            for line in server.stdout:
                message = json.loads(line)
                if message.get("id") == number:
                    assert "error" not in message, message
                    return message["result"]
            raise RuntimeError("app-server closed before replying")

        try:
            request(
                1,
                "initialize",
                {
                    "clientInfo": {"name": "window_test", "version": "1"},
                    "capabilities": {"experimentalApi": True},
                },
            )
            server.stdin.write('{"method":"initialized"}\n')
            server.stdin.flush()
            hooks = request(2, "hooks/list", {"cwds": [str(project)]})["data"][0][
                "hooks"
            ]
            manifest = json.loads(
                (plugin / ".codex-plugin/hooks.json").read_text(encoding="utf-8")
            )
            expected = sum(
                len(group["hooks"])
                for groups in manifest["hooks"].values()
                for group in groups
            )
            assert len(hooks) == expected and expected > 0
            reviewed = {}
            for hook in hooks:
                assert (
                    hook["pluginId"] == f"{plugin.name}@{MARKET}"
                    and hook["source"] == "plugin"
                )
                assert hook["trustStatus"] == "untrusted"
                reviewed[hook["key"]] = {"trusted_hash": hook["currentHash"]}
            request(
                3,
                "config/batchWrite",
                {
                    "edits": [
                        {
                            "keyPath": "hooks.state",
                            "value": reviewed,
                            "mergeStrategy": "upsert",
                        }
                    ],
                    "reloadUserConfig": True,
                },
            )
        finally:
            server.terminate()


def run_terminal(
    command: list[str],
    project: Path,
    env: dict[str, str],
    pump: Callable[[], None],
    received: list[str],
    log: Path,
) -> None:
    from winpty import PtyProcess

    proc = PtyProcess.spawn(command, cwd=str(project), env=env, dimensions=(45, 130))
    screen = ""
    started = time.monotonic()
    sent = False
    try:
        while proc.isalive() and time.monotonic() - started < 48:
            pump()
            if select.select([proc.fileobj], [], [], 0.03)[0]:
                try:
                    chunk = proc.read(32768)
                except EOFError:
                    break
                screen += chunk
                if "\x1b[6n" in chunk:
                    proc.write("\x1b[1;1R")
                if "\x1b[c" in chunk:
                    proc.write("\x1b[?1;2c")
            if not sent and time.monotonic() - started > 5 and screen:
                proc.write("Acknowledge the fixture rule.")
                time.sleep(0.2)
                proc.write("\r")
                sent = True
            if any("Acknowledge the fixture rule." in body for body in received):
                break
    finally:
        # pywinpty interrupts the client before terminating it. Windows can
        # report access denied when the client exits between those two calls.
        try:
            proc.close(force=True)
        except PermissionError as error:
            if error.winerror != 5:
                raise
            deadline = time.monotonic() + 3
            while proc.isalive() and time.monotonic() < deadline:
                time.sleep(0.03)
            if proc.isalive():
                raise
            proc.close()
        log.write_text(
            re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", screen)[-4000:], encoding="utf-8"
        )
        pump()


@pytest.mark.skipif(
    sys.platform != "win32" or "PLUGIN_TOOLS_NATIVE_CLI" not in os.environ,
    reason="requires the pinned native Windows clients",
)
@pytest.mark.parametrize("host", ["claude", "codex"])
@pytest.mark.parametrize("interactive", [False, True], ids=["cli", "terminal"])
def test_native_session_returns_rules_without_showing_a_console(
    host: str, interactive: bool, tmp_path: Path
) -> None:
    from tests.check_packaged_hooks import skill_body, startup_skills
    from tests.window_events import window_events

    package_root = Path(os.environ["PLUGIN_TOOLS_NATIVE_CLI"])
    namespace = (
        package_root
        / "node_modules"
        / ("@anthropic-ai" if host == "claude" else "@openai")
    )
    distribution = namespace / (
        "claude-code-win32-x64" if host == "claude" else "codex-win32-x64"
    )
    (client,) = distribution.rglob(host + ".exe")
    debug = tmp_path / "claude-debug.log"
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "--quiet", str(project)], check=True)
    market = tmp_path / "market with spaces"
    plugin = prepare_plugin(market)
    received: list[str] = []

    class Endpoint(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            data = self.rfile.read(int(self.headers.get("Content-Length", "0")))
            encoding = self.headers.get("Content-Encoding")
            if encoding == "gzip":
                data = gzip.decompress(data)
            if encoding == "zstd":
                from compression import zstd

                data = zstd.decompress(data)
            if (
                self.path.partition("?")[0]
                .rstrip("/")
                .endswith(("/messages", "/responses"))
            ):
                received.append(json.dumps(json.loads(data), ensure_ascii=False))
            self.send_response(400)
            self.end_headers()
            self.wfile.write(b'{"error":{"message":"end of local test"}}')

    endpoint = ThreadingHTTPServer(("127.0.0.1", 0), Endpoint)
    thread = threading.Thread(target=endpoint.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{endpoint.server_port}"
    codex_home = tmp_path / "codex"
    codex_home.mkdir()
    env = {
        **os.environ,
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"),
        "CODEX_HOME": str(codex_home),
        "ANTHROPIC_BASE_URL": url,
        "ANTHROPIC_API_KEY": "fixture-only",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "DISABLE_AUTOUPDATER": "1",
        "API_RETRY_MAX": "0",
    }
    try:
        if host == "claude":
            command = [
                str(client),
                "-p",
                "--model",
                "claude-sonnet-4-5",
                "--debug-file",
                str(debug),
                "--plugin-dir",
                str(plugin),
                "--",
                "Acknowledge.",
            ]
        else:
            (codex_home / "config.toml").write_text(
                'model_provider = "fixture"\nmodel = "gpt-5-codex"\n[model_providers.fixture]\n'
                f'name = "Fixture"\nbase_url = "{url}/v1"\nwire_api = "responses"\nrequires_openai_auth = false\n'
                "supports_websockets = false\nrequest_max_retries = 0\nstream_max_retries = 0\n"
                f'[projects.{json.dumps(str(project))}]\ntrust_level = "trusted"\n',
                encoding="utf-8",
            )
            for args in (
                ["plugin", "marketplace", "add", str(market)],
                ["plugin", "add", f"{plugin.name}@{MARKET}"],
            ):
                subprocess.run(
                    [client, *args], env=env, cwd=project, timeout=45, check=True
                )
            trust_fixture(str(client), env, project, plugin)
            command = [
                str(client),
                "exec",
                "--json",
                "--skip-git-repo-check",
                "Acknowledge.",
            ]
        log = tmp_path / "client.log"
        with window_events() as (shown, pump):
            if interactive:
                if host == "claude":
                    write_json(
                        Path(env["CLAUDE_CONFIG_DIR"]) / ".claude.json",
                        {
                            "hasCompletedOnboarding": True,
                            "lastOnboardingVersion": "2.1.296",
                            "theme": "dark",
                            "hasAcknowledgedCostThreshold": True,
                            "customApiKeyResponses": {
                                "approved": ["fixture-only"],
                                "rejected": [],
                            },
                            "projects": {
                                project.as_posix(): {
                                    "hasTrustDialogAccepted": True,
                                    "projectOnboardingSeenCount": 4,
                                }
                            },
                        },
                    )
                    command = [
                        str(client),
                        "--model",
                        "claude-sonnet-4-5",
                        "--plugin-dir",
                        str(plugin),
                    ]
                else:
                    command = [str(client), "--no-alt-screen"]
                run_terminal(command, project, env, pump, received, log)
            else:
                with (
                    log.open("wb") as output,
                    subprocess.Popen(
                        command,
                        cwd=project,
                        env=env,
                        stdin=subprocess.DEVNULL,
                        stdout=output,
                        stderr=output,
                    ) as launched,
                ):
                    deadline = time.monotonic() + 50
                    while launched.poll() is None:
                        pump()
                        if time.monotonic() > deadline:
                            launched.kill()
                            break
                        time.sleep(0.01)
                    pump()
        if host == "claude" and debug.is_file():
            for line in debug.read_text(
                encoding="utf-8", errors="replace"
            ).splitlines():
                if any(
                    word in line.lower()
                    for word in ("hook", "plugin", "enoent", "spawn", "eperm", "eacces")
                ):
                    print(line[:700])
        rules = [skill for _, skills in startup_skills(plugin) for skill in skills]
        assert rules
        for rule in rules:
            expected = json.dumps(skill_body(rule), ensure_ascii=False)[1:-1]
            assert any(expected in packet for packet in received), (
                rule.parent.name,
                log.read_text(encoding="utf-8", errors="replace")[-3000:],
            )
        terminals = {
            handle: name
            for handle, name in shown.items()
            if name
            in (
                "ConsoleWindowClass",
                "CASCADIA_HOSTING_WINDOW_CLASS",
                "PseudoConsoleWindow",
            )
        }
        assert not terminals, terminals
    finally:
        endpoint.shutdown()
        endpoint.server_close()
        thread.join()
