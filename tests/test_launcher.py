import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("packaged", [True, False])
def test_forwards_streams_arguments_directory_environment_and_status(
    tmp_path: Path, packaged: bool
) -> None:
    name = "tj_hook.exe" if os.name == "nt" else "tj_hook"
    launcher = ROOT / ("assets/hooks/bin" if packaged else "target/release") / name
    program = (
        "import os, pathlib, sys; "
        "print(os.environ['PLUGIN_TOOLS_TEST'], pathlib.Path.cwd().name, sys.argv[1]); "
        "print(sys.stdin.readline().rstrip(), file=sys.stderr); sys.exit(23)"
    )
    result = subprocess.run(
        [launcher, "--", sys.executable, "-c", program, "two words"],
        input="from host\n",
        capture_output=True,
        text=True,
        cwd=tmp_path,
        env={**os.environ, "PLUGIN_TOOLS_TEST": "inherited"},
        timeout=10,
        check=False,
    )
    assert result.returncode == 23
    assert result.stdout.splitlines() == [f"inherited {tmp_path.name} two words"]
    assert result.stderr.splitlines() == ["from host"]
