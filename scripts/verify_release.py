"""Install wheel and sdist separately and run the installed MCP smoke check."""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
import venv
from pathlib import Path


def verify(artifact: Path, smoke: Path, *, local_deps: bool) -> None:
    with tempfile.TemporaryDirectory(prefix="gms2-release-install-") as temporary:
        environment = Path(temporary) / "venv"
        venv.EnvBuilder(with_pip=True, system_site_packages=local_deps).create(environment)
        python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        install = [str(python), "-m", "pip", "install", "--disable-pip-version-check",
                   "--no-cache-dir"]
        if local_deps:
            install += ["--no-deps", "--no-build-isolation"]
        subprocess.run([*install, str(artifact)], check=True, timeout=300)
        subprocess.run([str(python), "-I", str(smoke)], check=True,
                       cwd=temporary, timeout=120)
    print(f"Verified {artifact.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dist", type=Path, help="Directory containing one wheel and one sdist")
    parser.add_argument("--local-deps", action="store_true",
                        help="Reuse installed dependencies for a local offline smoke check")
    args = parser.parse_args()
    matches = [sorted(args.dist.glob(pattern)) for pattern in ("*.whl", "*.tar.gz")]
    if any(len(found) != 1 for found in matches):
        parser.error("dist must contain exactly one wheel and one source distribution")
    smoke = Path(__file__).with_name("release_smoke.py").resolve()
    for artifact in (found[0] for found in matches):
        verify(artifact.resolve(), smoke, local_deps=args.local_deps)


if __name__ == "__main__":
    main()
