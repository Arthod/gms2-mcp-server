"""
GameMaker Studio 2 MCP Server
------------------------------
Exposes a GMS2 project (.yyp) to an MCP client (e.g. Claude Desktop) as a set
of tools for reading/writing scripts and object events, listing resources,
and triggering command-line builds via Igor.exe.

Run with:
    uv run server.py
or
    python server.py

Configure the project path via the GMS2_PROJECT_PATH env var, or pass it as
the first CLI argument.
"""

import os
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

import yyp
import resources
import sprites
import igor
import github

# --- Project path resolution -------------------------------------------------

def resolve_project_path() -> Path:
    arg_path = sys.argv[1] if len(sys.argv) > 1 else None
    env_path = os.environ.get("GMS2_PROJECT_PATH")
    raw = arg_path or env_path
    if not raw:
        raise SystemExit(
            "No GMS2 project path given. Pass it as an argument or set "
            "GMS2_PROJECT_PATH to the .yyp file."
        )
    path = Path(raw).expanduser().resolve()
    if not path.exists() or path.suffix != ".yyp":
        raise SystemExit(f"Expected a .yyp file, got: {path}")
    return path


PROJECT_PATH = resolve_project_path()
PROJECT_DIR = PROJECT_PATH.parent

mcp = FastMCP("gamemaker-studio-2")


# --- Tools: reading project structure ----------------------------------------

@mcp.tool()
def list_resources(resource_type: str = "all") -> list[dict]:
    """List resources in the GMS2 project.

    Args:
        resource_type: One of "all", "objects", "scripts", "rooms", "sprites".
    """
    manifest = yyp.load_manifest(PROJECT_PATH)
    return yyp.filter_resources(manifest, resource_type)


@mcp.tool()
def get_project_info() -> dict:
    """Return basic metadata about the project: name, GMS2/runtime version,
    and resource counts by type."""
    manifest = yyp.load_manifest(PROJECT_PATH)
    return yyp.project_info(manifest, PROJECT_PATH)


# --- Tools: scripts ------------------------------------------------------------

@mcp.tool()
def read_script(script_name: str) -> str:
    """Return the GML source of a script resource by name (e.g. 'scr_move')."""
    return resources.read_script(PROJECT_DIR, script_name)


@mcp.tool()
def write_script(script_name: str, source: str) -> str:
    """Overwrite the GML source of an existing script resource.

    Does NOT create new resources or touch the .yyp manifest. The IDE must be
    closed (or the project reloaded) for changes to be picked up safely.
    """
    resources.write_script(PROJECT_DIR, script_name, source)
    return f"Wrote {len(source)} chars to script '{script_name}'."


# --- Tools: object events --------------------------------------------------------

@mcp.tool()
def list_object_events(object_name: str) -> list[str]:
    """List the events defined on an object (e.g. 'Create_0', 'Step_0')."""
    return resources.list_object_events(PROJECT_DIR, object_name)


@mcp.tool()
def read_object_event(object_name: str, event_file: str) -> str:
    """Return the GML source of one event on an object.

    event_file is the filename as returned by list_object_events, e.g. 'Create_0.gml'.
    """
    return resources.read_object_event(PROJECT_DIR, object_name, event_file)


@mcp.tool()
def write_object_event(object_name: str, event_file: str, source: str) -> str:
    """Overwrite the GML source of one existing event on an object."""
    resources.write_object_event(PROJECT_DIR, object_name, event_file, source)
    return f"Wrote {len(source)} chars to {object_name}/{event_file}."


# --- Tools: sprites --------------------------------------------------------------
# Unlike scripts/object events above, these create and delete resources, so
# they also read/write the .yyp manifest via yyp.register_resource() /
# yyp.remove_resource(). Requires Pillow (`pip install Pillow`). As always:
# close the project in the IDE and back up (or use git) before running these.

@mcp.tool()
def create_sprite(
    sprite_name: str,
    image_paths: list[str],
    origin: int = 0,
    parent_folder: str = "Sprites",
) -> dict:
    """Create a new sprite resource from one or more source PNG images and
    register it in the .yyp manifest.

    Args:
        sprite_name: New resource name (e.g. 'spr_player'). Must not already exist.
        image_paths: Absolute paths to one PNG per animation frame, in
            order. All frames must be exactly the same pixel size.
        origin: GMS2 origin constant — 0=top-left, 4=middle-center, 8=bottom-right,
            etc. (see the IDE's Origin dropdown for the full list).
        parent_folder: Name of an existing asset-browser folder to file this
            sprite under, e.g. 'Sprites' or 'Sprites/Player'. If the folder
            doesn't actually exist in the project the sprite is still
            created, but it may not show up where expected in the IDE until
            you move it.
    """
    manifest = yyp.load_manifest(PROJECT_PATH)
    info = sprites.create_sprite(PROJECT_DIR, sprite_name, image_paths, origin, parent_folder)
    if not yyp.has_folder(manifest, parent_folder):
        # Not fatal — the project still opens — but flag it since a missing
        # folder is easy to miss until you're looking at the IDE.
        info["warning"] = (
            f"'{parent_folder}' isn't a folder that exists in this project's asset "
            "browser yet; the sprite was still created but may not show up where expected."
        )
    yyp.register_resource(manifest, sprite_name, info["path"])
    yyp.save_manifest(PROJECT_PATH, manifest)
    return info


@mcp.tool()
def delete_sprite(sprite_name: str) -> str:
    """Delete a sprite resource from disk and remove it from the .yyp manifest.

    Does NOT check whether objects or rooms still reference this sprite —
    deleting one that's in use will leave broken references until you fix
    them up in the IDE.
    """
    sprites.delete_sprite(PROJECT_DIR, sprite_name)
    manifest = yyp.load_manifest(PROJECT_PATH)
    removed = yyp.remove_resource(manifest, sprite_name)
    yyp.save_manifest(PROJECT_PATH, manifest)
    note = "" if removed else " (was not registered in the .yyp manifest)"
    return f"Deleted sprite '{sprite_name}'{note}."


@mcp.tool()
def add_sprite_frame(sprite_name: str, image_path: str, index: int | None = None) -> dict:
    """Add one new frame to an existing sprite from a source PNG.

    The image must match the sprite's current width/height exactly.
    Appends to the end by default; pass index to insert at a 0-based position.
    """
    return sprites.add_sprite_frame(PROJECT_DIR, sprite_name, image_path, index)


@mcp.tool()
def remove_sprite_frame(sprite_name: str, frame_index: int) -> dict:
    """Remove one frame (0-based position) from an existing sprite.

    Refuses to remove a sprite's last remaining frame — use delete_sprite
    to remove the whole resource instead.
    """
    return sprites.remove_sprite_frame(PROJECT_DIR, sprite_name, frame_index)


@mcp.tool()
def get_sprite_info(sprite_name: str) -> dict:
    """Return a sprite's width, height, origin constant, and frame count/names."""
    return sprites.get_sprite_info(PROJECT_DIR, sprite_name)


# --- Tools: build / run via Igor ------------------------------------------------

@mcp.tool()
def build_project(runtime_path: str, platform: str = "Windows", command: str = "Run") -> dict:
    """Trigger a GameMaker command-line build via Igor.exe.

    Args:
        runtime_path: Path to the GMS2 runtime folder containing Igor.exe
            (e.g. C:\\ProgramData\\GameMakerStudio2\\Cache\\runtimes\\runtime-2024.x).
        platform: Target platform passed to Igor, e.g. "Windows", "HTML5".
        command: Igor command, e.g. "Run", "Package", "Clean".

    Requires the user to have logged into the GameMaker IDE at least once so
    Igor can find a valid license/account token locally.
    """
    return igor.run_build(
        project_path=PROJECT_PATH,
        runtime_path=Path(runtime_path),
        platform=platform,
        command=command,
    )


# --- Tools: git / GitHub CLI --------------------------------------------------
# Requires `git` and `gh` (https://cli.github.com) installed, and `gh auth
# login` already run once. Operates from the project directory, so it works
# whether the .yyp lives at the repo root or in a subfolder.

@mcp.tool()
def git_status() -> dict:
    """Show current branch and any uncommitted changes in the project repo."""
    return github.git_status(PROJECT_DIR)


@mcp.tool()
def git_commit(message: str, add_all: bool = True) -> dict:
    """Stage and commit changes in the project repo.

    Args:
        message: Commit message.
        add_all: If True, runs `git add -A` before committing.
    """
    return github.git_commit(PROJECT_DIR, message, add_all)


@mcp.tool()
def git_push(branch: str = "") -> str:
    """Push the current (or given) branch to origin, setting upstream if needed."""
    return github.git_push(PROJECT_DIR, branch or None)


@mcp.tool()
def git_create_branch(branch_name: str, from_ref: str = "HEAD") -> str:
    """Create and check out a new branch."""
    return github.git_create_branch(PROJECT_DIR, branch_name, from_ref)


@mcp.tool()
def create_pull_request(title: str, body: str = "", base: str = "main",
                         head: str = "", draft: bool = False) -> dict:
    """Open a GitHub pull request for the current branch via `gh pr create`."""
    return github.create_pull_request(PROJECT_DIR, title, body, base, head or None, draft)


@mcp.tool()
def list_pull_requests(state: str = "open") -> list[dict]:
    """List pull requests on the repo. state: open|closed|merged|all."""
    return github.list_pull_requests(PROJECT_DIR, state)


@mcp.tool()
def get_pull_request_status(number: int) -> dict:
    """Get a PR's state, mergeability, CI status checks, and reviews."""
    return github.get_pull_request_status(PROJECT_DIR, number)


@mcp.tool()
def merge_pull_request(number: int, method: str = "squash") -> str:
    """Merge a PR. method: squash|merge|rebase. Deletes the branch after merge."""
    return github.merge_pull_request(PROJECT_DIR, number, method)


@mcp.tool()
def list_issues(state: str = "open") -> list[dict]:
    """List issues on the repo. state: open|closed|all."""
    return github.list_issues(PROJECT_DIR, state)


@mcp.tool()
def create_issue(title: str, body: str = "", labels: list[str] | None = None) -> dict:
    """Create a GitHub issue on the repo."""
    return github.create_issue(PROJECT_DIR, title, body, labels)


@mcp.tool()
def get_repo_info() -> dict:
    """Get basic info about the linked GitHub repo (owner, name, default branch, etc.)."""
    return github.get_repo_info(PROJECT_DIR)


@mcp.tool()
def list_workflow_runs(limit: int = 5) -> list[dict]:
    """List recent GitHub Actions workflow runs (e.g. CI build status)."""
    return github.list_workflow_runs(PROJECT_DIR, limit)


if __name__ == "__main__":
    mcp.run()