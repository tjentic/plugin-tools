# Plugin tools

Package command hooks for Claude Code and Codex that run without opening a terminal. Each plugin carries its own launcher and scripts. Installing a plugin requires Python 3 on PATH (including `pythonw.exe` on Windows). It works when starting either client directly.

## Package a hook

In a plugin's `hooks/hooks.json`, register the packaged launcher as the executable. Pass the target and its arguments separately. Claude uses this manifest directly.

```json
{
  "hooks": {
    "SessionStart": [{
      "hooks": [{
        "type": "command",
        "command": "${CLAUDE_PLUGIN_ROOT}/hooks/bin/tj_hook",
        "args": ["--", "python", "-I", "${CLAUDE_PLUGIN_ROOT}/hooks/load_markdown.py", "rules"]
      }]
    }]
  }
}
```

The Markdown helper reads each named skill's `skills/<name>/SKILL.md` from the installed plugin and returns its full body, without the YAML frontmatter, in the native `SessionStart` response. A rule lives in the skill that applies it, so a session receives the same text whether the hook or an invoked skill delivers it. Each plugin chooses its skills and grouping. The shared check fails a group longer than the 10,000 characters a client shows in full; split it into another handler. A plugin can run its own executable or script through the same launcher for other events.

Claude reads the shared registrations at `hooks/hooks.json`. The bundler writes the Codex manifest, native hook commands and Windows adapter together under `.codex-plugin/`. Shared executables and the Markdown loader live in `hooks/`. The CI action runs the shared checks from this repository against each publisher’s actual plugin. Run the following from a checkout of the plugin-tools revision chosen by the publisher.

```sh
python bundle.py ../example-plugin
python bundle.py --check ../example-plugin
```

Commit the generated files in the plugin so a fresh native install receives everything it runs. The second command checks every registered command, the generated Codex manifest and each bundled asset against this checkout. Run it in publisher CI at the pinned commit when changing hooks. Review and trust the installed hooks in Codex as usual.

## Window visibility

The Windows GUI launcher creates the child console hidden from the start. Ordinary descendants inherit it. The launcher forwards standard input, output, errors and the exit status, and owns the child process tree until it exits. The bundled executable targets Windows x64. On POSIX the bundled script uses `exec` to run the command in the existing process. Both accept `tj_hook -- executable [arguments...]`.

Claude launches the executable directly using its argument-array form. On Windows, Codex invokes a command through its configured shell. The generated adapter uses the GUI Python interpreter and reads the registered argument array from the installed plugin. This keeps plugin paths and arguments out of Windows shell parsing. The host controls any shell it starts before the plugin runs. A child that explicitly opens another terminal also controls that window.

## Verify a change

```sh
cargo build --locked --release
uv run --locked pytest
```

Windows tests exercise the built and packaged executables, extensionless launcher lookup, and the Codex command through cmd and PowerShell. The `native-windows` action also installs the real Claude and Codex clients, trusts the isolated fixture in Codex, checks the model request for every selected rule and observes Windows console-show events. It exercises both command-line requests and the interactive terminal interfaces through a Windows pseudoterminal. Pass a consuming plugin checkout as the `plugin` input to exercise its packaged hooks. Run the tests in an interactive Windows desktop to observe window-show events. For a provider rollout, enable a plugin in plain Claude and Codex, start and resume it on a Windows desktop, and verify that the rules arrive without a visible terminal. A successful build or a Linux host run alone cannot establish Windows desktop behavior.

For a launcher update, build the pinned source for Windows x64 and replace `assets/hooks/bin/tj_hook.exe` with the resulting release executable. Re-run the Windows tests against the packaged file before updating the consumer pins.
