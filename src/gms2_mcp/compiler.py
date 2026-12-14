"""Compile a GameMaker project with an explicitly selected Igor runtime."""

from __future__ import annotations

import re
import subprocess
import tempfile
import time
from pathlib import Path
from zipfile import is_zipfile

_SOURCE_ERROR = re.compile(
    r"^(?P<source>(?:Script|Object|Room): .+?) at line (?P<line>\d+)\s*:\s*(?P<message>.+)$"
)
_GMSC_ERROR = re.compile(
    r"^(?:.+? - )?(?P<source>.+?\.[A-Za-z0-9]+)\((?P<line>\d+),(?P<column>\d+)\):"
    r"\s*(?:GMSC\s+)?(?P<severity>error|warning):\s*(?P<message>.+)$",
    re.IGNORECASE,
)
_FILE_ERROR = re.compile(
    r"^(?P<source>.+?)\((?P<line>\d+)(?:,(?P<column>\d+))?\)\s*:\s*"
    r"(?P<message>(?:error|warning)\b.+)$",
    re.IGNORECASE,
)
_GENERAL_ERROR = re.compile(r"^(?P<severity>error|warning)\s*[:!]\s*(?P<message>.+)$", re.IGNORECASE)
_PERMISSION_ERROR = re.compile(r"^(?P<source>Permission Error)\s*:\s*(?P<message>.+)$", re.IGNORECASE)
_EXCEPTION = re.compile(r"^Unhandled exception\.\s*(?P<message>.+)$", re.IGNORECASE)
_OUTPUT_LIMIT = 64_000


def _diagnostic(line: str) -> dict | None:
    for pattern in (_SOURCE_ERROR, _GMSC_ERROR, _FILE_ERROR, _GENERAL_ERROR,
                    _PERMISSION_ERROR, _EXCEPTION):
        match = pattern.match(line)
        if match:
            fields = {key: int(value) if key in {"line", "column"} else value
                      for key, value in match.groupdict().items() if value is not None}
            fields["severity"] = fields.get("severity", "warning" if fields["message"].lower().startswith("warning") else "error").lower()
            return fields
    return None


def _read_output(log_path: Path) -> tuple[list[dict], str, bool]:
    diagnostics: list[dict] = []
    seen: set[tuple] = set()
    with log_path.open("rb") as log:
        for raw_line in log:
            line = raw_line.decode("utf-8", errors="replace").strip()
            parsed = _diagnostic(line)
            if parsed:
                identity = tuple(sorted(parsed.items()))
                if identity not in seen:
                    seen.add(identity)
                    diagnostics.append(parsed)
        size = log.tell()
        log.seek(max(0, size - _OUTPUT_LIMIT))
        output = log.read().decode("utf-8", errors="replace")
    return diagnostics, output, size > _OUTPUT_LIMIT


def _run_igor(args: list[str], working_dir: Path, log_path: Path, timeout_seconds: int) -> tuple[int | None, bool]:
    deadline = time.monotonic() + timeout_seconds
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            args, cwd=working_dir, stdout=log, stderr=subprocess.STDOUT,
        )
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                process.kill()
                process.wait()
                return None, True
            try:
                return process.wait(timeout=min(1, remaining)), False
            except subprocess.TimeoutExpired:
                log.flush()
                with log_path.open("rb") as reader:
                    reader.seek(0, 2)
                    reader.seek(max(0, reader.tell() - _OUTPUT_LIMIT))
                    crashed = b"Unhandled exception." in reader.read()
                if crashed:
                    process.kill()
                    process.wait()
                    return process.returncode, False


def compile_project(
    project_file: str,
    igor_path: str,
    runtime_path: str,
    user_folder: str | None = None,
    license_file: str | None = None,
    timeout_seconds: int = 300,
) -> dict:
    """Build a temporary Windows package with Igor without launching the game."""
    project = Path(project_file).resolve()
    igor = Path(igor_path).resolve()
    runtime = Path(runtime_path).resolve()
    if project.suffix.lower() != ".yyp" or not project.is_file():
        raise ValueError("project_file must be an existing .yyp file")
    if igor.name.lower() != "igor.exe" or not igor.is_file():
        raise ValueError("igor_path must point to an existing Igor.exe")
    if not runtime.is_dir():
        raise ValueError("runtime_path must be an existing runtime directory")
    if not igor.is_relative_to(runtime):
        raise ValueError("igor_path must belong to runtime_path")
    if (user_folder is None) == (license_file is None):
        raise ValueError("Provide exactly one of user_folder or license_file")
    if not 1 <= timeout_seconds <= 900:
        raise ValueError("timeout_seconds must be between 1 and 900")
    credential = Path(user_folder or license_file or "").resolve()
    if user_folder and not credential.is_dir():
        raise ValueError("user_folder must be an existing directory")
    if license_file and not credential.is_file():
        raise ValueError("license_file must be an existing file")

    with tempfile.TemporaryDirectory(prefix="gms2-compile-") as scratch:
        scratch_path = Path(scratch)
        cache = scratch_path / "cache"
        temp = scratch_path / "temp"
        cache.mkdir()
        temp.mkdir()
        log_path = scratch_path / "igor.log"
        package = scratch_path / "game.zip"
        args = [
            str(igor), f"/{'uf' if user_folder else 'lf'}={credential}",
            f"/rp={runtime}", f"/project={project}", f"/cache={cache}",
            f"/temp={temp}", f"/of={scratch_path / 'game'}",
            f"/tf={package}", "--", "Windows", "PackageZip",
        ]
        exit_code, timed_out = _run_igor(args, scratch_path, log_path, timeout_seconds)
        diagnostics, output, output_truncated = _read_output(log_path)
        if (not timed_out and exit_code == 0
                and not any(item["severity"] == "error" for item in diagnostics)
                and not is_zipfile(package)):
            diagnostics.append({"severity": "error", "message": "Igor did not produce the expected ZIP package"})

    failed = any(item["severity"] == "error" for item in diagnostics)
    return {
        "status": "timeout" if timed_out else "failed" if exit_code != 0 or failed else "success",
        "exit_code": exit_code,
        "diagnostics": diagnostics,
        "output": output,
        "output_truncated": output_truncated,
    }
