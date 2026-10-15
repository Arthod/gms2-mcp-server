# GameMaker MCP server

A Python MCP server for GameMaker projects. It can inspect resources and GML,
create basic objects, and place or move instances in existing rooms.

## Setup

Requires Python 3.10 or newer. Install from this directory:

```sh
python -m pip install -e .
```

Configure an MCP client to launch `gms2-mcp` over stdio. Each tool takes an
absolute path to the project's `.yyp` file. Available tools are
`list_resources`, `get_resource`, `read_gml`, `create_object`,
`list_instances`, `place_instance`, and `move_instance`.

The server reads GameMaker metadata with trailing commas and rejects resource
paths that escape the project directory. `create_object` supports optional
Create and Step event code. `place_instance` requires an existing instance
layer in the target room.
