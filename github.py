"""
Wrapper around `git` and the GitHub CLI (`gh`) for the project's repo.

Assumes:
  - `git` is installed and the project directory is inside a git repo.
  - `gh` (https://cli.github.com) is installed and already authenticated
    (`gh auth login`) — this module does not handle auth itself.

All functions operate relative to a given `repo_dir` (pass the GMS2 project
directory, or its repo root if the project is nested inside a larger repo).
"""

import json
import subprocess
from pathlib import Path


class CommandError(RuntimeError):
    def __init__(self, args: list[str], returncode: int, stderr: str):
        self.args_run = args
        self.returncode = returncode
        self.stderr = stderr
        super().__init__(f"Command failed ({returncode}): {' '.join(args)}\n{stderr}")


def _run(args: list[str], cwd: Path, timeout: int = 120) -> str:
    proc = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    if proc.returncode != 0:
        raise CommandError(args, proc.returncode, proc.stderr.strip())
    return proc.stdout.strip()


def _run_json(args: list[str], cwd: Path, timeout: int = 120):
    out = _run(args, cwd, timeout)
    return json.loads(out) if out else None


# --- git -----------------------------------------------------------------

def git_status(repo_dir: Path) -> dict:
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_dir)
    porcelain = _run(["git", "status", "--porcelain"], repo_dir)
    changed = [line.strip() for line in porcelain.splitlines() if line.strip()]
    return {"branch": branch, "changed_files": changed, "clean": len(changed) == 0}


def git_commit(repo_dir: Path, message: str, add_all: bool = True) -> dict:
    if add_all:
        _run(["git", "add", "-A"], repo_dir)
    out = _run(["git", "commit", "-m", message], repo_dir)
    sha = _run(["git", "rev-parse", "HEAD"], repo_dir)
    return {"sha": sha, "output": out}


def git_push(repo_dir: Path, branch: str | None = None, set_upstream: bool = True) -> str:
    if branch is None:
        branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], repo_dir)
    args = ["git", "push"]
    if set_upstream:
        args += ["-u", "origin", branch]
    return _run(args, repo_dir)


def git_create_branch(repo_dir: Path, branch_name: str, from_ref: str = "HEAD") -> str:
    return _run(["git", "checkout", "-b", branch_name, from_ref], repo_dir)


# --- gh: pull requests -----------------------------------------------------

def create_pull_request(
    repo_dir: Path,
    title: str,
    body: str = "",
    base: str = "main",
    head: str | None = None,
    draft: bool = False,
) -> dict:
    args = ["gh", "pr", "create", "--title", title, "--body", body, "--base", base]
    if head:
        args += ["--head", head]
    if draft:
        args.append("--draft")
    url = _run(args, repo_dir)
    return {"url": url}


def list_pull_requests(repo_dir: Path, state: str = "open") -> list[dict]:
    return _run_json(
        ["gh", "pr", "list", "--state", state, "--json",
         "number,title,url,headRefName,baseRefName,isDraft"],
        repo_dir,
    ) or []


def get_pull_request_status(repo_dir: Path, number: int) -> dict:
    return _run_json(
        ["gh", "pr", "view", str(number), "--json",
         "number,title,state,url,mergeable,statusCheckRollup,reviews"],
        repo_dir,
    )


def merge_pull_request(repo_dir: Path, number: int, method: str = "squash") -> str:
    flag = {"squash": "--squash", "merge": "--merge", "rebase": "--rebase"}.get(method, "--squash")
    return _run(["gh", "pr", "merge", str(number), flag, "--delete-branch"], repo_dir)


# --- gh: issues -----------------------------------------------------------

def list_issues(repo_dir: Path, state: str = "open") -> list[dict]:
    return _run_json(
        ["gh", "issue", "list", "--state", state, "--json",
         "number,title,url,labels,state"],
        repo_dir,
    ) or []


def create_issue(repo_dir: Path, title: str, body: str = "", labels: list[str] | None = None) -> dict:
    args = ["gh", "issue", "create", "--title", title, "--body", body]
    if labels:
        args += ["--label", ",".join(labels)]
    url = _run(args, repo_dir)
    return {"url": url}


# --- gh: repo / CI ----------------------------------------------------------

def get_repo_info(repo_dir: Path) -> dict:
    return _run_json(
        ["gh", "repo", "view", "--json",
         "name,owner,url,defaultBranchRef,isPrivate,description"],
        repo_dir,
    )


def list_workflow_runs(repo_dir: Path, limit: int = 5) -> list[dict]:
    return _run_json(
        ["gh", "run", "list", "--limit", str(limit), "--json",
         "databaseId,name,status,conclusion,headBranch,createdAt"],
        repo_dir,
    ) or []
