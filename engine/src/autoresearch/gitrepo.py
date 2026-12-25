"""A thin wrapper over the git CLI for experiment repositories.

Each project has one repo. ``main`` holds the current baseline and is checked
out in the repo root, which nothing edits directly. Each hypothesis is a branch
``h/<label>`` with its own worktree; a sub-hypothesis branches from its
parent's branch and merges back into it. Merge candidates and Doubt baselines are
built in short-lived detached worktrees and kept alive under
``refs/autoresearch/`` so provenance commits are never garbage-collected.

Git runs with the user's global and system config ignored, so behaviour does
not depend on their hooks, signing, or aliases.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

IDENTITY = {
    "GIT_AUTHOR_NAME": "autoresearch",
    "GIT_AUTHOR_EMAIL": "engine@autoresearch.invalid",
    "GIT_COMMITTER_NAME": "autoresearch",
    "GIT_COMMITTER_EMAIL": "engine@autoresearch.invalid",
}


class GitError(RuntimeError):
    pass


class MergeConflict(GitError):
    pass


def _env() -> dict[str, str]:
    env = {k: os.environ[k] for k in ("PATH", "HOME", "TMPDIR", "LANG") if k in os.environ}
    env.update(IDENTITY)
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    return env


class Repo:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    # -- plumbing -----------------------------------------------------------

    def _run(self, args: list[str], cwd: Path | None, check: bool, text: bool = True):
        cmd = ["git", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args]
        proc = subprocess.run(cmd, cwd=cwd or self.path, env=_env(), capture_output=True, text=text)
        if check and proc.returncode != 0:
            err = proc.stderr if text else proc.stderr.decode(errors="replace")
            out = proc.stdout if text else ""
            raise GitError(f"git {' '.join(args)}: {(err or out).strip()}")
        return proc

    def git(self, *args: str, cwd: Path | None = None, check: bool = True) -> str:
        return self._run(list(args), cwd, check).stdout.strip()

    # -- setup ----------------------------------------------------------------

    @classmethod
    def create(cls, path: Path | str, source: Path | str) -> Repo:
        """Create a repo whose first commit on ``main`` is a copy of ``source``."""
        path = Path(path)
        if path.exists() and any(path.iterdir()):
            raise GitError(f"{path} already exists and is not empty")
        shutil.copytree(
            source,
            path,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".DS_Store"),
        )
        repo = cls(path)
        repo.git("init", "-q", "-b", "main")
        repo.git("add", "-A")
        repo.git("commit", "-q", "-m", "Baseline v0")
        repo.git("tag", "baseline/v0")
        return repo

    # -- queries --------------------------------------------------------------

    def rev(self, ref: str) -> str:
        return self.git("rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")

    def show_file(self, commit: str, path: str) -> str:
        """Exact file contents at a commit (not stripped)."""
        return self._run(["show", f"{commit}:{path}"], None, check=True).stdout

    def changed_paths(self, a: str, b: str, *pathspec: str) -> list[str]:
        out = self.git("diff", "--name-only", a, b, "--", *pathspec)
        return [p for p in out.splitlines() if p]

    def commits_between(self, base: str, head: str) -> list[str]:
        """Commits reachable from head but not base, oldest first."""
        out = self.git("rev-list", "--reverse", f"{base}..{head}")
        return [c for c in out.splitlines() if c]

    def is_dirty(self, worktree: Path) -> bool:
        return bool(self.git("status", "--porcelain", cwd=worktree))

    def graph(self, limit: int = 60) -> str:
        return self.git("log", "--graph", "--oneline", "--decorate", "--branches", "--tags", "--date-order", f"-{limit}")

    # -- branches and worktrees ----------------------------------------------

    def create_branch(self, name: str, start: str) -> None:
        self.git("branch", name, start)

    def delete_branch(self, name: str) -> None:
        self.git("branch", "-D", name, check=False)

    def add_worktree(self, path: Path, ref: str, *, detach: bool = False) -> None:
        if path.exists():
            self.remove_worktree(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        args = ["worktree", "add", "-q"] + (["--detach"] if detach else []) + [str(path), ref]
        self.git(*args)

    def switch(self, worktree: Path, branch: str) -> None:
        """Check out another branch in a worktree (an agent working a sub-hypothesis in its parent's folder)."""
        self.git("checkout", "-q", branch, cwd=worktree)

    def discard(self, worktree: Path) -> None:
        """Throw away uncommitted changes and untracked files. Only committed code ever runs."""
        self.git("reset", "-q", "--hard", cwd=worktree)
        self.git("clean", "-q", "-fd", cwd=worktree)

    def merge_into(self, worktree: Path, ref: str, message: str) -> str:
        """Merge ``ref`` into the branch checked out in ``worktree`` (--no-ff). Raises MergeConflict, leaving
        the branch as it was."""
        proc = self._run(["merge", "--no-ff", "-q", "-m", message, ref], worktree, check=False)
        if proc.returncode != 0:
            self._run(["merge", "--abort"], worktree, check=False)
            raise MergeConflict(f"merging {ref} conflicts: {(proc.stdout + proc.stderr).strip()}")
        return self.git("rev-parse", "HEAD", cwd=worktree)

    def remove_worktree(self, path: Path) -> None:
        self.git("worktree", "remove", "--force", str(path), check=False)
        if path.exists():
            shutil.rmtree(path)
        self.git("worktree", "prune", check=False)

    # -- commits --------------------------------------------------------------

    def commit_paths(self, worktree: Path, message: str, paths: list[str]) -> str:
        """Commit exactly ``paths``, ignoring anything else staged or modified."""
        self.git("add", "--", *paths, cwd=worktree)
        self.git("commit", "-q", "-m", message, "--only", "--", *paths, cwd=worktree)
        return self.git("rev-parse", "HEAD", cwd=worktree)

    def stage_all(self, worktree: Path) -> list[str]:
        self.git("add", "-A", cwd=worktree)
        out = self.git("diff", "--cached", "--name-only", cwd=worktree)
        return [p for p in out.splitlines() if p]

    def unstage_all(self, worktree: Path) -> None:
        self.git("reset", "-q", cwd=worktree)

    def commit_staged(self, worktree: Path, message: str) -> str:
        self.git("commit", "-q", "-m", message, cwd=worktree)
        return self.git("rev-parse", "HEAD", cwd=worktree)

    # -- merges, reverts, tags --------------------------------------------------

    def merge_scratch(self, base: str, ref: str, *, message: str, scratch: Path, keep_ref: str) -> str:
        """Build ``base`` + ``ref`` as a --no-ff merge commit without touching main."""
        self.add_worktree(scratch, base, detach=True)
        try:
            proc = self._run(["merge", "--no-ff", "-q", "-m", message, ref], scratch, check=False)
            if proc.returncode != 0:
                self._run(["merge", "--abort"], scratch, check=False)
                raise MergeConflict(f"merging {ref} into {base[:8]} conflicts: {(proc.stdout + proc.stderr).strip()}")
            sha = self.git("rev-parse", "HEAD", cwd=scratch)
            self.git("update-ref", keep_ref, sha)
            return sha
        finally:
            self.remove_worktree(scratch)

    def revert_scratch(self, base: str, merge_commit: str, *, message: str, scratch: Path, keep_ref: str) -> str:
        """Build ``base`` with ``merge_commit`` reverted, without touching main."""
        self.add_worktree(scratch, base, detach=True)
        try:
            self._revert(scratch, merge_commit, message)
            sha = self.git("rev-parse", "HEAD", cwd=scratch)
            self.git("update-ref", keep_ref, sha)
            return sha
        finally:
            self.remove_worktree(scratch)

    def _revert(self, worktree: Path, merge_commit: str, message: str) -> None:
        proc = self._run(["revert", "--no-commit", "-m", "1", merge_commit], worktree, check=False)
        if proc.returncode != 0:
            self._run(["revert", "--abort"], worktree, check=False)
            raise MergeConflict(f"reverting {merge_commit[:8]} conflicts: {(proc.stdout + proc.stderr).strip()}")
        self.git("commit", "-q", "-m", message, cwd=worktree)

    def commit_variants(self, base: str, path: str, contents: list[str], messages: list[str], *,
                        scratch: Path, ref_prefix: str, extra: dict[str, str] | None = None) -> list[str]:
        """One commit per version of ``path``, each a child of ``base``, kept alive under ``ref_prefix``.

        ``extra`` files are written into every variant as well. A version identical to ``base`` gets ``base``
        itself rather than an empty commit.
        """
        self.add_worktree(scratch, base, detach=True)
        try:
            shas = []
            for i, (text, message) in enumerate(zip(contents, messages, strict=True), 1):
                self.git("checkout", "-q", "--detach", base, cwd=scratch)
                files = {path: text, **(extra or {})}
                for name, body in files.items():
                    (scratch / name).parent.mkdir(parents=True, exist_ok=True)
                    (scratch / name).write_text(body)
                self.git("add", "--", *files, cwd=scratch)
                if not self.git("diff", "--cached", "--name-only", cwd=scratch):
                    shas.append(base)
                    continue
                self.git("commit", "-q", "-m", message, cwd=scratch)
                sha = self.git("rev-parse", "HEAD", cwd=scratch)
                self.git("update-ref", f"{ref_prefix}/{i}", sha)
                shas.append(sha)
            return shas
        finally:
            self.remove_worktree(scratch)

    def fast_forward(self, worktree: Path, commit: str) -> None:
        """Move the branch checked out in ``worktree`` forward to ``commit``."""
        self.git("merge", "-q", "--ff-only", commit, cwd=worktree)

    def fast_forward_main(self, commit: str) -> None:
        self.git("merge", "-q", "--ff-only", commit)

    def revert_on_main(self, merge_commit: str, message: str) -> str:
        self._revert(self.path, merge_commit, message)
        return self.rev("main")

    def tag(self, name: str, commit: str) -> None:
        self.git("tag", "-f", name, commit)

    def export(self, commit: str, dest: Path) -> None:
        """Write the tree at ``commit`` to ``dest`` (no .git directory)."""
        proc = self._run(["archive", "--format=tar", commit], None, check=True, text=False)
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(fileobj=io.BytesIO(proc.stdout)) as tar:
            tar.extractall(dest, filter="data")
