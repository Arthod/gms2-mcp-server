# Contributing

Thanks for improving GameMaker MCP Server. Keep changes small, reviewable, and useful across GameMaker projects.

## Set up

```sh
python -m pip install -e ".[dev]"
ruff check src tests scripts
python -m pytest -q
python -m build
python scripts/verify_release.py dist
```

Run these checks before opening a pull request. Describe the GameMaker project format and IDE/runtime version used for any manual test. Include a disposable fixture for a new metadata shape; never commit a private game project or its art as a fixture without permission.

## Design rules

- Prefer one operation per tool. Preserve unrelated `.yy` fields and the formatting of `.yyp` files where practical.
- Add an inspection or dry-run path for edits that can change many references or files. Keep write results specific about what changed.
- Validate inputs before writing. A failed edit should leave the project usable; add a focused rollback test when changing a multi-file operation.
- Keep game-specific mechanics, art pipelines, and naming conventions out of the server. Examples can use generic projects.
- Keep stdout reserved for MCP. Write diagnostics to stderr, and test tool discovery and errors through a real stdio client.

GameMaker format details can change. Do not claim a version is supported solely because hand-built fixtures pass. Verify it in the corresponding GameMaker IDE or runtime.

By contributing, you agree that your contribution is licensed under Apache License 2.0. Keep your authorship in Git history; the project's NOTICE credits the original project.
