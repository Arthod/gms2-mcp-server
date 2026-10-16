"""Check that the registered tools work through the MCP protocol."""

import asyncio

from mcp import Client

from gms2_mcp.server import server


def test_list_resources_over_mcp(tmp_path):
    project_file = tmp_path / "demo.yyp"
    project_file.write_text('{"resources": []}', encoding="utf-8")

    async def call_server():
        async with Client(server) as client:
            tools = await client.list_tools()
            discovered = {tool.name: tool for tool in tools.tools}
            assert len(discovered) == 29
            assert discovered["list_resources"].annotations.read_only_hint is True
            assert discovered["replace_gml"].annotations.destructive_hint is True
            assert discovered["rename_resources"].annotations.destructive_hint is True
            assert discovered["organize_sprites"].annotations.destructive_hint is True
            result = await client.call_tool(
                "list_resources", {"project_file": str(project_file)}
            )
            assert not result.is_error
            assert result.structured_content == {"result": []}

    asyncio.run(call_server())
