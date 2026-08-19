"""Stage 2 - retrieve repositories and confirm the SDK is really used.

For each candidate:
  1. blobless clone (or refresh an existing one) into the cache
  2. pin a snapshot SHA - analysis is always against a fixed commit, never a
     moving ref, so a report can be reproduced
  3. list files from trees, classify each path, fetch only interesting blobs
  4. confirm genuine use by looking for a real import, not a manifest entry
  5. detect vendored copies of the SDK itself, which would otherwise pollute
     every metric with the SDK's own internal calls
"""
from __future__ import annotations

import concurrent.futures
import re
from pathlib import Path

from ..parsing.path_class import classify_path
from ..pipeline import Ctx, now
from .gitio import GitError, PrefetchUnavailable, Repo

MANIFESTS = (
    "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg", "Pipfile",
    "Pipfile.lock", "poetry.lock", "uv.lock", "requirements-dev.txt",
    "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
)
CODE_SUFFIXES = (".py", ".ipynb")
AGENT_ARTIFACTS = (
    "CLAUDE.md", "AGENTS.md", ".cursorrules", ".windsurfrules", ".clinerules",
    "GEMINI.md", ".github/copilot-instructions.md", ".aider.conf.yml",
)


def _import_regex(import_names: list[str]) -> re.Pattern:
    alts = "|".join(re.escape(n) for n in import_names)
    return re.compile(
        rf"^\s*(?:from\s+({alts})(?:[.\s]|$)|import\s+({alts})(?:[.\s,]|$))",
        re.M,
    )


def _is_vendored(path: str, import_names: list[str]) -> bool:
    """Does this file live inside a copy of the SDK's own package tree?

    Any directory segment named like the import package means we are looking at
    the SDK's source, not at somebody using it. Counting those files would report
    the SDK's internal calls as user behaviour - thousands of calls to internal
    helpers that no user ever wrote.
    """
    segments = path.split("/")[:-1]
    return any(name in segments for name in import_names)


def _retrieve_one(ctx: Ctx, row: dict, import_names: list[str]) -> dict:
    repo_id = row["repo_id"]
    url = f"https://{repo_id}.git"
    path = ctx.repo_dir(repo_id)
    result = {"repo_id": repo_id, "status": "failed", "files": 0, "sdk_files": 0}

    try:
        if ctx.cfg.frozen and not path.exists():
            result["error"] = "frozen and not cached"
            return result
        repo = Repo.clone(url, path) if not ctx.cfg.frozen or not path.exists() \
            else Repo(path)
        size = repo.size_mb()
        if size > ctx.cfg.max_repo_mb:
            result.update(status="skipped_too_big", error=f"{size:.0f}MB")
            return result
        head = repo.head()
        files = repo.list_files(head)
    except (GitError, Exception) as exc:
        result["error"] = str(exc)[:400]
        return result

    records = [(fpath, blob) for fpath, blob in files
               if fpath.endswith(CODE_SUFFIXES) or Path(fpath).name in MANIFESTS]
    # One batched fetch for HEAD contents of everything we might read.
    degraded = False
    try:
        repo.prefetch([p for p, _ in records], history=False)
    except PrefetchUnavailable:
        # This server will not serve blobs by OID. Re-clone in full rather than
        # limp along with lazy per-file fetches, which make grep unreliable.
        degraded = True
        try:
            repo = Repo.clone_full(url, path)
            head = repo.head()
            files = repo.list_files(head)
            records = [(f, b) for f, b in files
                       if f.endswith(CODE_SUFFIXES) or Path(f).name in MANIFESTS]
        except Exception as exc:
            result["error"] = f"full clone fallback: {exc}"[:400]
            return result
    except GitError as exc:
        result["error"] = f"prefetch: {exc}"[:400]
        return result

    pattern = _import_regex(import_names)
    # One git grep beats one subprocess per file by an order of magnitude.
    grep_pattern = (r"^[[:space:]]*(from|import)[[:space:]]+("
                    + "|".join(n.replace(".", r"\.") for n in import_names) + r")([[:space:].,]|$)")
    touching_hint = repo.grep_files(grep_pattern, head)
    rows, sdk_files, vendored = [], 0, False
    max_bytes = ctx.cfg.max_file_kb * 1024
    # Confirm the grep hits by actually reading only those files (notebooks hide
    # imports inside JSON strings, so they are always read).
    to_read = [p for p, _ in records
               if p in touching_hint or p.endswith(".ipynb")]
    contents = repo.read_many(to_read, head)
    for fpath, blob in records:
        if not fpath.endswith(CODE_SUFFIXES):
            rows.append((repo_id, fpath, blob, "manifest", 0, None, None))
            continue
        text = contents.get(fpath)
        if text is None:
            rows.append((repo_id, fpath, blob, classify_path(fpath), 0, None, None))
            continue
        if len(text) > max_bytes:
            rows.append((repo_id, fpath, blob, classify_path(fpath), 0, None, "too_large"))
            continue
        touching = bool(pattern.search(text))
        if touching and _is_vendored(fpath, import_names):
            vendored = True
            continue
        if touching:
            sdk_files += 1
        rows.append((repo_id, fpath, blob, classify_path(fpath), int(touching), None, None))

    result.update(status="cloned", files=len(rows), sdk_files=sdk_files,
                  head=head, vendored=vendored, rows=rows, degraded=degraded)
    return result


def retrieve(ctx: Ctx, import_names: list[str]) -> None:
    pending = ctx.db.query(
        "SELECT repo_id FROM repos WHERE clone_status IN ('pending','failed')")
    ctx.count("candidates", len(pending))
    if not pending:
        return

    workers = max(1, min(ctx.cfg.clone_workers, 16))
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(_retrieve_one, ctx, row, import_names): row
                   for row in pending}
        for fut in concurrent.futures.as_completed(futures):
            row = futures[fut]
            try:
                res = fut.result()
            except Exception as exc:
                res = {"repo_id": row["repo_id"], "status": "failed", "error": str(exc)[:300]}
            done += 1
            repo_id = res["repo_id"]
            # single writer: only this thread touches the database
            if res.get("rows"):
                ctx.db.executemany(
                    "INSERT OR REPLACE INTO files (repo_id, path, blob_sha, path_class,"
                    " sdk_touching, parse_ok, parse_error) VALUES (?,?,?,?,?,?,?)",
                    res["rows"])
            if res["status"] != "cloned":
                ctx.db.execute("UPDATE repos SET clone_status=? WHERE repo_id=?",
                               (res["status"], repo_id))
                ctx.issue(repo_id, res["status"], res.get("error", ""))
            else:
                uses = 1 if res["sdk_files"] else 0
                ctx.db.execute(
                    "UPDATE repos SET clone_status=?, snapshot_sha=?, snapshot_at=?,"
                    " uses_sdk=?, vendors_sdk=? WHERE repo_id=?",
                    ("cloned", res["head"], now(), uses, int(res["vendored"]), repo_id))
                ctx.count("cloned")
                if res.get("degraded"):
                    ctx.count("degraded_lazy_fetch")
                    ctx.issue(repo_id, "prefetch_unavailable",
                              "server refused batch blob fetch; used lazy reads")
                ctx.count("uses_sdk" if uses else "declared_but_unused")
                if res["vendored"]:
                    ctx.count("vendored_sdk_copy")
            if done % 20 == 0:
                ctx.db.commit()
                ctx.log(f"{done}/{len(pending)} repos")
    ctx.db.commit()
