"""Talking to git, and the one rule that makes it fast.

Clones are blobless (`--filter=blob:none`): a fraction of the transfer, but the
full commit history, which the authorship column needs. The catch is that a
blobless clone fetches each missing blob *on demand*, one network round trip at
a time. Measured on a real repository: `git blame` on a single 900-line file
took 2m36s and about 45 round trips.

So: **prefetch the paths you are about to read, in one batch, before reading
them.** The same blame then takes about a tenth of a second. Every read path in
this module goes through that discipline, and `prefetch()` is the only reason
the read stage finishes at all.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

CACHE = Path("cache/repos")


class GitError(RuntimeError):
    pass


def _run(args: list[str], cwd: Path | None = None, timeout: int = 300) -> str:
    proc = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise GitError((proc.stderr or proc.stdout or "git failed").strip()[:300])
    return proc.stdout


def clone_path(repo: str) -> Path:
    owner, _, name = repo.partition("/")
    return CACHE / "github.com" / owner / f"{name}.git"


class Repo:
    def __init__(self, repo: str):
        self.repo = repo
        self.path = clone_path(repo)
        self._prefetched: set[str] = set()
        # True when a batched prefetch failed, so later reads are falling back to
        # one-blob-at-a-time fetching. Slow, and worth reporting rather than
        # letting it look like a normal run.
        self.degraded = False

    @property
    def exists(self) -> bool:
        return self.path.exists()

    def clone(self, timeout: int = 600) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _run(
            [
                "clone",
                "--filter=blob:none",
                "--no-checkout",
                "--quiet",
                f"https://github.com/{self.repo}.git",
                str(self.path),
            ],
            timeout=timeout,
        )

    def size_mb(self) -> float:
        total = sum(f.stat().st_size for f in self.path.rglob("*") if f.is_file())
        return total / (1024 * 1024)

    def head(self) -> str:
        return _run(["rev-parse", "HEAD"], cwd=self.path).strip()

    def resolve(self, ref: str) -> str:
        if ref.startswith("-"):
            raise GitError("Invalid revision")
        return _run(["rev-parse", "--verify", ref + "^{commit}"], cwd=self.path).strip()

    def files(self, ref: str = "HEAD") -> list[str]:
        """Paths at a revision. Uses the tree only - no blob contents, so this
        stays cheap on a blobless clone."""
        out = _run(["ls-tree", "-r", "--name-only", ref], cwd=self.path)
        return [line for line in out.splitlines() if line]

    def prefetch(self, paths: list[str], history: bool = False) -> None:
        """Fetch every missing blob for these paths in ONE round trip.

        Without this, each later read or blame triggers its own fetch. With it,
        the whole repository's relevant history arrives at once.
        """
        wanted = [p for p in paths if p not in self._prefetched]
        if not wanted:
            return
        args = ["rev-list", "--objects", "--missing=print", "HEAD"]
        if not history:
            args = ["rev-list", "--objects", "--missing=print", "--max-count=1", "HEAD"]
        args += ["--", *wanted]
        try:
            listing = _run(args, cwd=self.path, timeout=600)
        except (GitError, subprocess.TimeoutExpired):
            self.degraded = True  # reads will fall back to lazy fetching
            return
        missing = [line[1:].split()[0] for line in listing.splitlines() if line.startswith("?")]
        if missing:
            proc = subprocess.run(
                [
                    "git",
                    "fetch",
                    "origin",
                    "--no-tags",
                    "--no-write-fetch-head",
                    "--filter=blob:none",
                    "--stdin",
                ],
                cwd=self.path,
                input="\n".join(missing),
                capture_output=True,
                text=True,
            )
            if proc.returncode != 0:
                self.degraded = True  # degrade to lazy fetching rather than fail
                return
        self._prefetched.update(wanted)

    def read(self, path: str, ref: str = "HEAD") -> str | None:
        try:
            return _run(["show", f"{ref}:{path}"], cwd=self.path, timeout=60)
        except (GitError, subprocess.TimeoutExpired):
            return None

    def grep_files(
        self, pattern: str, ref: str = "HEAD", pathspec: str = "*.py"
    ) -> tuple[set[str], str]:
        """Which files match. Returns (files, error).

        The error is the whole point. Previously a timeout and "nothing matched"
        both returned an empty set, so a repository that was merely slow was
        silently recorded as not using the library at all - which is how a fast
        parallel run quietly lost thirteen repositories that the slow local run
        had found. The two cases must be distinguishable.

        The pathspec keeps this to source files: an import line inside a README
        or a notebook is not a call site, and feeding one to a Python parser only
        produces a confusing syntax error.
        """
        try:
            proc = subprocess.run(
                ["git", "grep", "-l", "-E", pattern, ref, "--", pathspec],
                cwd=self.path,
                capture_output=True,
                text=True,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            return set(), "git grep timed out"
        # 0 = matches found, 1 = nothing matched (not an error), 2+ = real failure.
        if proc.returncode == 1:
            return set(), ""
        if proc.returncode != 0:
            return set(), (proc.stderr or "git grep failed").strip()[:200]
        found = set()
        for line in proc.stdout.splitlines():
            if ":" in line:
                found.add(line.split(":", 1)[1])
        return found, ""

    def blame(self, path: str, lines: list[int]) -> dict[int, str]:
        """line number -> commit sha. Prefetch history for `path` first."""
        if not lines:
            return {}
        args = ["blame", "--line-porcelain", "-w"]
        for line in sorted(set(lines)):
            args += ["-L", f"{line},{line}"]
        args += ["HEAD", "--", path]
        try:
            out = _run(args, cwd=self.path, timeout=120)
        except (GitError, subprocess.TimeoutExpired):
            return {}
        result, sha = {}, None
        for row in out.splitlines():
            parts = row.split()
            if len(parts) >= 3 and len(parts[0]) == 40 and parts[1].isdigit():
                sha, line_no = parts[0], int(parts[2])
                result[line_no] = sha
        return result

    def commits(self, shas: list[str]) -> dict[str, dict]:
        """Metadata for specific commits: when, by whom, and the full message
        (which is where agent markers live).

        Batched. One `git show` per commit means a subprocess per commit, and a
        busy file can carry fifty - which turns the read stage into thousands of
        process spawns. `git log --no-walk` takes them all at once.
        """
        out: dict[str, dict] = {}
        unique = sorted(set(s for s in shas if s))
        fmt = "%H%x1f%aI%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e"
        for i in range(0, len(unique), 200):  # keep the argv sane
            batch = unique[i : i + 200]
            try:
                raw = _run(
                    ["log", "--no-walk=unsorted", f"--format={fmt}", *batch],
                    cwd=self.path,
                    timeout=120,
                )
            except (GitError, subprocess.TimeoutExpired):
                continue
            for chunk in raw.split("\x1e"):
                parts = chunk.strip("\n").split("\x1f")
                if len(parts) >= 7:
                    out[parts[0].strip()] = {
                        "authored_at": parts[1],
                        "author_name": parts[2],
                        "author_email": parts[3],
                        "committer_name": parts[4],
                        "committer_email": parts[5],
                        "message": parts[6],
                    }
        return out
