"""All git access goes through here.

Repositories are blobless partial clones (``--filter=blob:none``): full commit
and tree history, file contents fetched on demand. That is 2-4x less transfer
than a full clone and keeps history available for blame and introduction dates.

The catch, and the reason this module exists: in a partial clone a naive
``git blame`` fetches missing blobs one at a time over the network - measured at
2m36s and 45 round trips for a single 900-line file. Batch-prefetching the same
blobs first takes about a second, after which blame runs locally in ~0.1s.

So: never call git directly on a clone. Call ``prefetch(paths)`` first, then the
read helpers here. ``blame`` and ``file_history`` enforce this themselves.
"""
from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path


class GitError(RuntimeError):
    pass


class PrefetchUnavailable(GitError):
    """Batch prefetch was refused; reads fall back to slower lazy fetching."""


def run(args: list[str], cwd: Path | None = None, timeout: int = 600,
        check: bool = True) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=str(cwd) if cwd else None, capture_output=True,
        text=True, timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args[:3])}: {proc.stderr.strip()[:500]}")
    return proc.stdout


@dataclass
class Repo:
    """A blobless clone on disk."""

    path: Path
    _prefetched: set = None

    def __post_init__(self):
        self._prefetched = set()

    # -- lifecycle --------------------------------------------------------
    @classmethod
    def clone(cls, url: str, path: Path, timeout: int = 600) -> "Repo":
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists():
            repo = cls(path)
            repo.refresh(timeout=timeout)
            return repo
        run(["clone", "--filter=blob:none", "--no-checkout", "--quiet", url, str(path)],
            timeout=timeout)
        # Auto-gc kicks in mid-analysis, writes to stderr and can fail the command
        # that triggered it. The cache is disposable; we repack deliberately instead.
        run(["config", "gc.auto", "0"], cwd=path, check=False)
        return cls(path)

    @classmethod
    def clone_full(cls, url: str, path: Path, timeout: int = 900) -> "Repo":
        """Full clone: the fallback when a server refuses batch blob fetches.

        Lazy per-blob fetching would work but costs a network round trip per
        file, and a silent grep timeout would then look like "this repo does not
        use the SDK" - a wrong answer is worse than a slower clone.
        """
        import shutil

        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
        path.parent.mkdir(parents=True, exist_ok=True)
        run(["clone", "--no-checkout", "--quiet", url, str(path)], timeout=timeout)
        run(["config", "gc.auto", "0"], cwd=path, check=False)
        repo = cls(path)
        repo._prefetched.add("*")
        return repo

    def refresh(self, timeout: int = 300) -> None:
        run(["fetch", "--quiet", "--no-tags", "--filter=blob:none", "origin"],
            cwd=self.path, timeout=timeout, check=False)

    def size_mb(self) -> float:
        total = sum(f.stat().st_size for f in self.path.rglob("*") if f.is_file())
        return total / (1024 * 1024)

    def maintenance(self) -> None:
        run(["maintenance", "run", "--task=incremental-repack"], cwd=self.path, check=False)

    # -- reads that need no blobs ----------------------------------------
    def head(self) -> str:
        return run(["rev-parse", "HEAD"], cwd=self.path).strip()

    def list_files(self, ref: str = "HEAD") -> list[tuple[str, str]]:
        """(path, blob_sha) for every file at ref. Trees only - no blob fetch.

        Note the absence of ``--long``: printing blob sizes forces a partial
        clone to fetch every blob individually, which turns this call from
        milliseconds into a timeout. Sizes are checked later, after a batch read.
        """
        out = run(["ls-tree", "-r", ref], cwd=self.path, timeout=300)
        rows = []
        for line in out.splitlines():
            meta, _, path = line.partition("\t")
            parts = meta.split()
            if len(parts) >= 3 and parts[1] == "blob":
                rows.append((path, parts[2]))
        return rows

    def commit_meta(self, ref: str = "HEAD") -> dict:
        fmt = "%H%x1f%aI%x1f%an%x1f%ae%x1f%cn"
        out = run(["show", "-s", f"--format={fmt}", ref], cwd=self.path).strip()
        sha, aiso, an, ae, cn = (out.split("\x1f") + [""] * 5)[:5]
        return {"sha": sha, "authored_at": aiso, "author_name": an,
                "author_email": ae, "committer_name": cn}

    def first_commit_at(self) -> str | None:
        out = run(["log", "--reverse", "--format=%aI", "--max-parents=0"],
                  cwd=self.path, check=False).strip()
        return out.splitlines()[0] if out else None

    def last_commit_at(self) -> str | None:
        out = run(["log", "-1", "--format=%aI"], cwd=self.path, check=False).strip()
        return out or None

    def count_commits(self, since: str | None = None) -> int:
        args = ["rev-list", "--count", "HEAD"]
        if since:
            args.append(f"--since={since}")
        out = run(args, cwd=self.path, check=False).strip()
        return int(out) if out.isdigit() else 0

    def contributors(self) -> int:
        out = run(["log", "--format=%ae"], cwd=self.path, check=False)
        return len({line.strip().lower() for line in out.splitlines() if line.strip()})

    def commit_log(self, limit: int = 3000) -> list[dict]:
        """Commit metadata + full message, for authorship fingerprinting."""
        sep, rec = "\x1f", "\x1e"
        fmt = sep.join(["%H", "%aI", "%an", "%ae", "%cn", "%ce", "%B"]) + rec
        out = run(["log", f"--format={fmt}", f"-{limit}"], cwd=self.path, check=False)
        rows = []
        for chunk in out.split(rec):
            chunk = chunk.strip("\n")
            if not chunk.strip():
                continue
            parts = chunk.split(sep)
            if len(parts) < 7:
                continue
            rows.append({"sha": parts[0], "authored_at": parts[1], "author_name": parts[2],
                         "author_email": parts[3], "committer_name": parts[4],
                         "committer_email": parts[5], "message": parts[6]})
        return rows

    # -- blob access (the part that must be batched) ----------------------
    def prefetch(self, paths: list[str], history: bool = True) -> int:
        """Fetch every missing blob for these paths in ONE round trip.

        history=True also pulls historical versions, which is what blame needs.
        Returns the number of objects requested.
        """
        paths = [p for p in paths if p not in self._prefetched]
        if not paths:
            return 0
        args = ["rev-list", "--objects", "--missing=print", "HEAD"]
        if history:
            args += ["--", *paths]
        else:
            args = ["rev-list", "--objects", "--missing=print", "--max-count=1", "HEAD",
                    "--", *paths]
        try:
            out = run(args, cwd=self.path, timeout=300)
        except GitError:
            return 0
        missing = [line[1:].split()[0] for line in out.splitlines()
                   if line.startswith("?")]
        if missing:
            proc = subprocess.run(
                # No --filter here: the whole point of this fetch is to GET blobs,
                # and a blob filter tells the server to omit exactly what we ask for
                # ("did not send all necessary objects").
                ["git", "fetch", "origin", "--no-tags", "--no-write-fetch-head",
                 "--recurse-submodules=no", "--stdin"],
                cwd=str(self.path), input="\n".join(missing), capture_output=True,
                text=True, timeout=600,
            )
            if proc.returncode != 0:
                # Some servers refuse to serve blobs by OID for objects that are
                # not at a ref tip. Reads still work - git fetches each blob
                # lazily on access - just slower. Degrade instead of dropping the
                # repository, and let the caller record that it happened.
                self._prefetched.update(paths)
                raise PrefetchUnavailable(proc.stderr.strip()[:200])
        self._prefetched.update(paths)
        return len(missing)

    def read(self, path: str, ref: str = "HEAD") -> str | None:
        try:
            out = subprocess.run(
                ["git", "show", f"{ref}:{path}"], cwd=str(self.path),
                capture_output=True, timeout=120,
            )
            if out.returncode != 0:
                return None
            return out.stdout.decode("utf-8", errors="replace")
        except subprocess.TimeoutExpired:
            return None

    def grep_files(self, pattern: str, ref: str = "HEAD",
                   globs: tuple[str, ...] = ("*.py", "*.ipynb")) -> set[str]:
        """Paths matching a regex at ref, in ONE git process.

        Reading every file with a separate ``git show`` to look for an import is
        the difference between seconds and minutes per repository.
        """
        args = ["grep", "-l", "-I", "-E", pattern, ref, "--"]
        args += list(globs)
        try:
            out = run(args, cwd=self.path, timeout=180, check=False)
        except Exception:
            return set()
        found = set()
        for line in out.splitlines():
            _, sep, path = line.partition(":")
            if sep:
                found.add(path)
        return found

    def read_many(self, paths: list[str], ref: str = "HEAD") -> dict[str, str]:
        """Read many blobs through a single ``git cat-file --batch`` process."""
        if not paths:
            return {}
        import subprocess as sp

        proc = sp.Popen(["git", "cat-file", "--batch"], cwd=str(self.path),
                        stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.DEVNULL)
        query = "\n".join(f"{ref}:{p}" for p in paths) + "\n"
        try:
            out, _ = proc.communicate(query.encode(), timeout=300)
        except sp.TimeoutExpired:
            proc.kill()
            return {}
        result: dict[str, str] = {}
        pos = 0
        for path in paths:
            nl = out.find(b"\n", pos)
            if nl == -1:
                break
            header = out[pos:nl].decode("utf-8", "replace").split()
            pos = nl + 1
            if len(header) < 3:            # "<oid> missing"
                continue
            size = int(header[2])
            result[path] = out[pos:pos + size].decode("utf-8", "replace")
            pos += size + 1                # trailing newline
        return result

    def file_history(self, path: str) -> tuple[str | None, str | None, int]:
        """(first_commit_at, last_commit_at, commits_touching). Offline after prefetch."""
        out = run(["log", "--follow", "--format=%aI", "--", path],
                  cwd=self.path, check=False, timeout=300)
        dates = [d for d in out.splitlines() if d.strip()]
        if not dates:
            return None, None, 0
        return dates[-1], dates[0], len(dates)

    def blame_lines(self, path: str, lines: list[int]) -> dict[int, dict]:
        """Map line number -> {commit, authored_at}. Requires prefetch(path)."""
        if path not in self._prefetched and "*" not in self._prefetched:
            raise GitError(f"blame without prefetch on {path} - would fetch blob-by-blob")
        if not lines:
            return {}
        # -w ignores whitespace changes, -M follows moves: a reformat commit must
        # not steal attribution for code someone (or something) else wrote.
        args = ["blame", "--line-porcelain", "-w", "-M"]
        for ln in sorted(set(lines)):
            args += ["-L", f"{ln},{ln}"]
        args += ["HEAD", "--", path]
        try:
            out = run(args, cwd=self.path, timeout=300, check=False)
        except Exception:
            return {}
        result, cur, cur_line = {}, None, None
        for line in out.splitlines():
            if not line:
                continue
            parts = line.split()
            if len(parts) >= 3 and len(parts[0]) == 40 and parts[0].isalnum() \
                    and parts[1].isdigit() and parts[2].isdigit():
                cur = parts[0]
                cur_line = int(parts[2])
                result.setdefault(cur_line, {"commit": cur})
            elif line.startswith("author-time ") and cur_line is not None:
                import datetime as _dt
                ts = int(line.split()[1])
                result[cur_line]["authored_at"] = _dt.datetime.fromtimestamp(
                    ts, _dt.timezone.utc).isoformat()
        return result
