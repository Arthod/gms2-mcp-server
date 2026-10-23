"""Exercise an installed distribution through its console entry point."""

from __future__ import annotations

import asyncio
import importlib.metadata
import json
import os
import sys
import tempfile
import wave
from pathlib import Path

from mcp import Client, StdioServerParameters


async def check_server(command: Path, project_file: Path) -> None:
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    async with Client(StdioServerParameters(command=str(command), env=env)) as client:
        tools = await client.list_tools()
        names = {tool.name for tool in tools.tools}
        assert len(names) >= 87, f"Expected at least 87 MCP tools, found {len(names)}"
        assert {"validate_project", "get_resource", "compile_project",
                "create_sound", "inspect_sound", "replace_sound_file",
                "create_tileset", "read_tile_region", "write_tile_region"} <= names

        source = project_file.with_name("tone.wav")
        with wave.open(str(source), "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(22050)
            audio.writeframes(b"\0\0" * 2205)
        created = await client.call_tool("create_sound", {
            "project_file": str(project_file), "name": "snd_tone",
            "source_path": str(source),
        })
        assert not created.is_error, created.content
        inspected = await client.call_tool("inspect_sound", {
            "project_file": str(project_file), "name": "snd_tone",
        })
        assert not inspected.is_error, inspected.content
        assert inspected.structured_content["channels"] == 1

        valid = await client.call_tool("validate_project", {"project_file": str(project_file)})
        assert not valid.is_error, valid.content
        assert valid.structured_content["issues"] == []

        missing = await client.call_tool(
            "get_resource", {"project_file": str(project_file), "name": "missing"}
        )
        assert missing.is_error
        assert "Resource not found: missing" in missing.content[0].text


def main() -> None:
    distribution = importlib.metadata.distribution("gms2-mcp-server")
    assert any(point.name == "gms2-mcp" for point in distribution.entry_points)
    installed_module = Path(distribution.locate_file("gms2_mcp/__init__.py")).resolve()
    assert installed_module.is_relative_to(Path(sys.prefix).resolve()), installed_module
    files = {str(path).replace("\\", "/") for path in distribution.files or []}
    assert any(path.endswith("/licenses/LICENSE") for path in files)
    assert any(path.endswith("/licenses/NOTICE") for path in files)

    command = Path(sys.executable).parent / ("gms2-mcp.exe" if os.name == "nt" else "gms2-mcp")
    assert command.is_file(), f"Missing installed entry point: {command}"
    with tempfile.TemporaryDirectory(prefix="gms2-release-smoke-") as temporary:
        project_file = Path(temporary) / "smoke.yyp"
        project_file.write_text(json.dumps({"resources": []}), encoding="utf-8")
        asyncio.run(check_server(command, project_file))
    print(f"Installed gms2-mcp-server {distribution.version}: MCP stdio smoke passed")


if __name__ == "__main__":
    main()
