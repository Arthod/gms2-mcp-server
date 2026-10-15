# gms2-mcp-server

A minimal MCP server exposing a GameMaker Studio 2 project to an MCP client
(Claude Desktop, etc.) — list resources, read/write GML scripts and object
events, trigger command-line builds via Igor.exe, and drive git/GitHub
(commit, push, PRs, issues, CI status) via the `gh` CLI.

## Setup

```bash
cd gms2-mcp-server
python -m venv .venv
source .venv/bin/activate   # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
```

For the git/GitHub tools you also need, on the machine running this server:
- [`git`](https://git-scm.com) installed, and the project directory inside a git repo.
- [`gh`](https://cli.github.com) (GitHub CLI) installed and authenticated once via `gh auth login`.

This server shells out to your local `git` and `gh` — it doesn't handle auth itself.

## Run standalone (for testing with MCP Inspector)

```bash
GMS2_PROJECT_PATH="/path/to/YourGame.yyp" mcp dev server.py
```

This opens the MCP Inspector in your browser so you can call each tool by
hand before wiring it into a client.

## Connect to Claude Desktop

Add to your `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "gamemaker-studio-2": {
      "command": "python",
      "args": ["/absolute/path/to/gms2-mcp-server/server.py"],
      "env": {
        "GMS2_PROJECT_PATH": "/absolute/path/to/YourGame.yyp"
      }
    }
  }
}
```

Restart Claude Desktop and the tools should be available:

**GMS2:** `list_resources`, `read_script`, `write_script`,
`list_object_events`, `read_object_event`, `write_object_event`,
`build_project`, `get_project_info`

**Sprites:** `create_sprite`, `delete_sprite`, `add_sprite_frame`,
`remove_sprite_frame`, `get_sprite_info` (requires `Pillow`, now in
`requirements.txt`)

**Git/GitHub:** `git_status`, `git_commit`, `git_push`, `git_create_branch`,
`create_pull_request`, `list_pull_requests`, `get_pull_request_status`,
`merge_pull_request`, `list_issues`, `create_issue`, `get_repo_info`,
`list_workflow_runs`

## Connect to GitHub Copilot Chat (VS Code)

The server code is identical — MCP is the same protocol for any client. VS
Code just reads a different config file and format than Claude Desktop.

A `.vscode/mcp.json` is already included in this scaffold:

```json
{
  "inputs": [
    {
      "type": "promptString",
      "id": "gms2-project-path",
      "description": "Absolute path to your GameMaker .yyp project file"
    }
  ],
  "servers": {
    "gamemaker-studio-2": {
      "type": "stdio",
      "command": "python",
      "args": ["${workspaceFolder}/server.py"],
      "env": {
        "GMS2_PROJECT_PATH": "${input:gms2-project-path}"
      }
    }
  }
}
```

Steps:
1. Open this folder as a workspace in VS Code (with the GitHub Copilot
   extension installed and you're signed in).
2. Open Copilot Chat and switch to **Agent mode** (MCP tools only run in
   Agent mode, not Ask mode).
3. VS Code should detect `.vscode/mcp.json` and start the server — you'll be
   prompted once for your project's `.yyp` path (stored via the `inputs`
   block, not hardcoded in the file).
4. Confirm it's running via **Command Palette → MCP: List Servers**.
5. Ask Copilot something that needs a tool (e.g. "list the objects in this
   GMS2 project") — it'll show a confirmation dialog the first time it calls
   a tool.

Notes specific to VS Code:
- The top-level key **must** be `servers` (not `mcpServers` like Claude
  Desktop) and each entry **must** have `"type": "stdio"` — VS Code doesn't
  infer transport type the way other clients do, and silently ignores
  entries missing it.
- If `python` isn't on PATH inside VS Code's environment, use the full path
  to your venv's interpreter (e.g.
  `${workspaceFolder}/.venv/bin/python`) instead of `"python"`.
- Copilot's cloud coding agent (the one that runs on github.com, not in the
  editor) reads a separate `.mcp.json`/`mcpServers` format and can't reach a
  server on your local machine anyway, since it runs in GitHub's sandbox —
  this config is for the in-editor Copilot Chat only.

## Known limitations (read before extending)

- **Only sprites support create/delete so far.** `write_script` /
  `write_object_event` still only overwrite files that already exist.
  Objects, scripts, and rooms don't have create/delete tools yet — the
  same GUID-generation + `.yy` metadata + `.yyp` registration pattern used
  in `sprites.py` would extend to them.
- **Sprite tools assume one image layer per sprite**, shared by name
  ("default") across every frame — the common case, but not multi-layer
  sprites. The `.yy` schema targets GMS2 2023.x/2024.x; if the IDE
  complains after these tools touch a sprite, compare against a real
  sprite `.yy` from your installed version and adjust `sprites.py`.
- **`delete_sprite`/`remove_sprite_frame` don't check for references** —
  removing a sprite (or its last-used frame) that an object or room still
  points at will leave a broken reference until you fix it up in the IDE.
- **Don't run this against a project open in the IDE.** GMS2 doesn't
  reliably watch for external file changes; you risk conflicting writes.
  Close the project in the IDE (or reload it) after the server edits files.
- **`.yyp` schema varies by GMS2 runtime version.** `yyp.py` reads
  defensively, but if fields are missing/renamed for your version, inspect
  a real `.yyp` from that version and adjust.
- **`build_project` requires a prior IDE login** on the machine — Igor
  needs a cached license/account token that only the IDE can create.
- **Always back up the project (or use git) before running write tools.**
  A malformed `.yy` file can make a resource fail to open in the IDE.
- **`git_commit`/`git_push` will commit whatever `git status` shows as
  changed** (with `add_all=True` by default) — review `git_status` first if
  you've been editing other things in the same repo alongside the MCP tools.
- **`merge_pull_request` deletes the branch after merging** — no confirmation
  step, so treat it as a real merge action, not a preview.

## Next steps to build out

- Resource creation for objects, scripts, and rooms, following the
  `sprites.py` pattern (GUID + `.yy` metadata + `.yyp` registration)
- Reference checking before delete (scan objects/rooms for a sprite's name
  before `delete_sprite` removes it)
- Room editing (instance placement, layer manipulation)
- Multi-layer sprite support
- Parsing Igor's build output into structured error locations