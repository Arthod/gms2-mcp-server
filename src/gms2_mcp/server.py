"""MCP entry point for GameMaker project tools."""

from __future__ import annotations

from mcp.server import MCPServer

from .project import GameMakerProject


server = MCPServer("gms2-mcp-server")


@server.tool()
def list_resources(project_file: str, resource_type: str | None = None) -> list[dict[str, str]]:
    """List resources in a GameMaker .yyp project. Type example: GMObject or GMSprite."""
    return GameMakerProject(project_file).list_resources(resource_type)


@server.tool()
def get_resource(project_file: str, name: str) -> dict:
    """Get the metadata for a named GameMaker resource."""
    return GameMakerProject(project_file).get_resource(name)


@server.tool()
def read_gml(project_file: str, relative_path: str) -> str:
    """Read a .gml source file in a GameMaker project."""
    return GameMakerProject(project_file).read_gml(relative_path)


def main() -> None:
    server.run()


if __name__ == "__main__":
    main()
