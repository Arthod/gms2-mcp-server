# Security

This server is intended for a **trusted local MCP client**. It has no network listener, login system, project allowlist, or per-project lock. A caller that can invoke its tools can read and change the supplied GameMaker project. Sprite, sound, and Included File imports can read source files from paths outside that project. `compile_project` runs the caller-selected local `Igor.exe` with the server process's privileges, so only supply a trusted GameMaker installation.

Do not expose the stdio process to untrusted callers. Keep project files under version control and review diffs before opening them in GameMaker. Avoid simultaneous saves from the IDE and this server. Tool annotations are descriptive hints, not authorization controls.

Project-relative GML paths are resolved within the project directory. The server does not parse GML, scan imported files for malicious content, or guarantee that every `.yy` layout is supported. `compile_project` delegates to the selected Igor runtime. A valid `validate_project` result is a structural check, not a security or runtime guarantee.

To report a vulnerability privately, use the repository's [GitHub security advisory flow](https://github.com/Arthod/gms2-mcp-server/security/advisories/new) rather than posting a public issue. Include the affected version, a minimal reproduction, and the expected versus actual file changes. Do not include private projects, credentials, or unpublished art in the report.
