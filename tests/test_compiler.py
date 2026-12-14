"""Exercise Igor invocation and diagnostic reporting without an IDE dependency."""

from unittest.mock import patch
from zipfile import ZipFile

import pytest

from gms2_mcp.compiler import compile_project


@pytest.fixture
def paths(tmp_path):
    project = tmp_path / "demo.yyp"
    project.write_text('{"resources": []}', encoding="utf-8")
    runtime = tmp_path / "runtime with spaces"
    runtime.mkdir()
    igor = runtime / "Igor.exe"
    igor.touch()
    user = tmp_path / "user folder"
    user.mkdir()
    return project, igor, runtime, user


def test_compile_uses_explicit_paths_and_reports_success(paths):
    project, igor, runtime, user = paths

    def fake_run(args, working_dir, log_path, timeout_seconds):
        assert args == [
            str(igor), f"/uf={user}", f"/rp={runtime}", f"/project={project}",
            f"/cache={working_dir / 'cache'}", f"/temp={working_dir / 'temp'}",
            f"/of={working_dir / 'game'}", f"/tf={working_dir / 'game.zip'}",
            "--", "Windows", "PackageZip",
        ]
        assert working_dir.name.startswith("gms2-compile-")
        assert timeout_seconds == 300
        log_path.write_bytes(b"Compile complete\n")
        with ZipFile(working_dir / "game.zip", "w") as package:
            package.writestr("game.win", b"fixture")
        return 0, False

    with patch("gms2_mcp.compiler._run_igor", side_effect=fake_run):
        result = compile_project(str(project), str(igor), str(runtime), str(user))
    assert result == {
        "status": "success", "exit_code": 0, "diagnostics": [],
        "output": "Compile complete\n", "output_truncated": False,
    }


def test_compile_rejects_success_without_package(paths):
    project, igor, runtime, user = paths

    def fake_run(args, working_dir, log_path, timeout_seconds):
        log_path.write_bytes(b"Compile complete\n")
        return 0, False

    with patch("gms2_mcp.compiler._run_igor", side_effect=fake_run):
        result = compile_project(str(project), str(igor), str(runtime), str(user))
    assert result["status"] == "failed"
    assert "ZIP package" in result["diagnostics"][0]["message"]


def test_compile_parses_gamemaker_errors_even_with_zero_exit_code(paths):
    project, igor, runtime, user = paths

    def fake_run(args, working_dir, log_path, timeout_seconds):
        log_path.write_bytes(
            b"Script: scr_tournament at line 340 : got 'run' expected ')'\n"
            b"Object: obj_campaign_controller Event: Draw GUI at line 557 : cannot use function / script name for a variable\n"
        )
        return 0, False

    with patch("gms2_mcp.compiler._run_igor", side_effect=fake_run):
        result = compile_project(str(project), str(igor), str(runtime), str(user))
    assert result["status"] == "failed"
    assert result["diagnostics"][0] == {
        "source": "Script: scr_tournament", "line": 340,
        "message": "got 'run' expected ')'", "severity": "error",
    }
    assert result["diagnostics"][1]["line"] == 557


def test_compile_reports_timeout_and_output(paths):
    project, igor, runtime, user = paths

    def fake_run(args, working_dir, log_path, timeout_seconds):
        log_path.write_bytes(b"Working\n")
        return None, True

    with patch("gms2_mcp.compiler._run_igor", side_effect=fake_run):
        result = compile_project(str(project), str(igor), str(runtime), str(user), timeout_seconds=1)
    assert result["status"] == "timeout"
    assert result["exit_code"] is None
    assert result["output"] == "Working\n"


def test_compile_rejects_missing_credentials_before_running(paths):
    project, igor, runtime, _user = paths
    with pytest.raises(ValueError, match="exactly one"):
        compile_project(str(project), str(igor), str(runtime))


def test_compile_rejects_mismatched_runtime(paths, tmp_path):
    project, igor, _runtime, user = paths
    other_runtime = tmp_path / "other runtime"
    other_runtime.mkdir()
    with pytest.raises(ValueError, match="belong to runtime_path"):
        compile_project(str(project), str(igor), str(other_runtime), str(user))


def test_compile_accepts_license_file(paths):
    project, igor, runtime, user = paths
    license_file = user / "licence.plist"
    license_file.touch()

    def fake_run(args, working_dir, log_path, timeout_seconds):
        assert f"/lf={license_file}" in args
        log_path.touch()
        return 7, False

    with patch("gms2_mcp.compiler._run_igor", side_effect=fake_run):
        result = compile_project(
            str(project), str(igor), str(runtime), license_file=str(license_file)
        )
    assert result["status"] == "failed"
    assert result["exit_code"] == 7


def test_compile_parses_project_format_error(paths):
    project, igor, runtime, user = paths

    def fake_run(args, working_dir, log_path, timeout_seconds):
        log_path.write_bytes(
            b"Core Resources : Info - C:/work/demo.yyp(54,3): GMSC Error: IncludedFiles expected.\n"
        )
        return 1, False

    with patch("gms2_mcp.compiler._run_igor", side_effect=fake_run):
        result = compile_project(str(project), str(igor), str(runtime), str(user))
    assert result["diagnostics"] == [{
        "source": "C:/work/demo.yyp", "line": 54, "column": 3,
        "severity": "error", "message": "IncludedFiles expected.",
    }]


def test_compile_reports_gamemaker_permission_error(paths):
    project, igor, runtime, user = paths

    def fake_run(args, working_dir, log_path, timeout_seconds):
        log_path.write_bytes(
            b"Reason Code - 0000002A\n"
            b"Permission Error : Unable to obtain permission to execute\n"
        )
        return 1, False

    with patch("gms2_mcp.compiler._run_igor", side_effect=fake_run):
        result = compile_project(str(project), str(igor), str(runtime), str(user))
    assert result["diagnostics"] == [{
        "source": "Permission Error", "message": "Unable to obtain permission to execute",
        "severity": "error",
    }]
