# GameMaker MCP server

A Python MCP server for GameMaker projects. The first milestone provides read-only
tools to list resources, inspect resource metadata, and read GML source files.

## Setup

Requires Python 3.10 or newer. Install from this directory:

```sh
python -m pip install -e .
```

Configure an MCP client to launch `gms2-mcp` over stdio. Each tool takes an
absolute path to the project's `.yyp` file. Available tools are
`list_resources`, `get_resource`, and `read_gml`.

The server reads GameMaker metadata with trailing commas and rejects resource
paths that escape the project directory. Editing tools will build on this
project reader.
