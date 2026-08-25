"""
Thin wrapper around GameMaker's Igor.exe command-line build tool.

Igor.exe lives inside a GMS2 runtime install, e.g.:
    Windows: C:\\ProgramData\\GameMakerStudio2\\Cache\\runtimes\\runtime-<version>\\bin\\igor\\windows\\x64\\Igor.exe
    macOS:   /Users/Shared/GameMakerStudio2/Cache/runtimes/runtime-<version>/bin/igor/osx/<arch>/Igor

The user must have logged into the GameMaker IDE with a valid account at
least once so Igor can find a cached license token — this wrapper cannot
do that part for you.
"""

import platform as _platform
import subprocess
import tempfile
from pathlib import Path


def _find_igor_binary(runtime_path: Path) -> Path:
    system = _platform.system()
    if system == "Windows":
        candidate = runtime_path / "bin" / "igor" / "windows" / "x64" / "Igor.exe"
    elif system == "Darwin":
        candidate = runtime_path / "bin" / "igor" / "osx" / "arm64" / "Igor"
        if not candidate.exists():
            candidate = runtime_path / "bin" / "igor" / "osx" / "x64" / "Igor"
    else:
        raise RuntimeError(f"Unsupported host OS for Igor: {system}")

    if not candidate.exists():
        raise FileNotFoundError(
            f"Could not find Igor at expected path: {candidate}. "
            "Check the runtime_path and your GMS2 install."
        )
    return candidate


def run_build(project_path: Path, runtime_path: Path, platform: str, command: str) -> dict:
    igor_bin = _find_igor_binary(runtime_path)

    with tempfile.TemporaryDirectory() as cache_dir, tempfile.TemporaryDirectory() as temp_dir:
        args = [
            str(igor_bin),
            f"/rp={runtime_path}",
            f"/project={project_path}",
            f"/cache={cache_dir}",
            f"/temp={temp_dir}",
            "--",
            platform,
            command,
        ]

        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=600,
        )

        return {
            "returncode": proc.returncode,
            "success": proc.returncode == 0,
            "stdout_tail": proc.stdout[-4000:],
            "stderr_tail": proc.stderr[-4000:],
            "command": " ".join(args),
        }
