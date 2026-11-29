"""Stage 2 - get the code, and check the library is really used.

Two things happen here, and the second matters more than it sounds.

A manifest entry proves nothing. Plenty of repositories list a dependency they
never import - on one real corpus it was 62 of 183 - and counting those as
"usage" would quietly inflate every number downstream. So a repository only
counts once an actual `import` of the library is found in its source.

Repositories that vendor a copy of the library are excluded too: the library's
own internal calls are not somebody using it.
"""

from __future__ import annotations

import concurrent.futures
import re

from ..core import ui
from ..core.config import Config
from ..core.gitio import GitError, Repo
from ..core.store import Store
from ..core.versions import pinned_version

STAGE = "fetch"
WORKERS = 8


def import_pattern(import_names: list[str]) -> str:
    names = "|".join(re.escape(n) for n in import_names)
    return rf"^[[:space:]]*(from|import)[[:space:]]+({names})([[:space:].,]|$)"


def _is_vendored(path: str, import_names: list[str]) -> bool:
    """A directory named like the library means we are looking at a copy of the
    library itself, not code that uses it."""
    parts = set(path.split("/")[:-1])
    return any(name in parts for name in import_names)


def _one(repo_name: str, cfg: Config, import_names: list[str]) -> dict:
    result = {
        "repo": repo_name,
        "status": "failed",
        "sha": None,
        "imports": 0,
        "vendored": 0,
        "files": [],
        "error": "",
        "mb": 0.0,
        "degraded": 0,
    }
    repo = Repo(repo_name)
    try:
        if not repo.exists:
            repo.clone()
        result["mb"] = round(repo.size_mb(), 1)
        if result["mb"] > cfg.max_repo_mb:
            result["status"] = "too_big"
            result["error"] = f"{result['mb']:.0f} MB > {cfg.max_repo_mb} MB limit"
            return result
        result["sha"] = repo.head()
        result["status"] = "cloned"
    except (GitError, Exception) as exc:
        result["error"] = str(exc)[:200]
        return result

    paths = repo.files()
    manifests = [
        path
        for path in paths
        if path in {"requirements.txt", "pyproject.toml", "uv.lock"}
        or path.startswith("requirements/")
        and path.endswith(".txt")
    ]
    documents = {path: repo.read(path) or "" for path in manifests}
    result["version"], result["version_evidence"] = pinned_version(documents, cfg.package)
    py = [p for p in paths if p.endswith(".py")]
    if not py:
        return result
    # Prefetch before grepping: on a blobless clone, grep needs the blobs, and
    # fetching them one at a time is the difference between seconds and minutes.
    repo.prefetch(py)
    touching, grep_error = repo.grep_files(import_pattern(import_names))
    if grep_error:
        # Never let this look like "does not use the library".
        result["error"] = grep_error
        result["status"] = "failed"
        return result
    real = [p for p in touching if not _is_vendored(p, import_names)]
    result["vendored"] = int(bool(touching) and not real)
    result["imports"] = int(bool(real))
    result["files"] = sorted(real)
    result["degraded"] = int(repo.degraded)
    return result


def run(cfg: Config, store: Store, import_names: list[str]) -> None:
    store.clear_problems(STAGE)
    repos = [r["repo"] for r in store.query("SELECT repo FROM repos ORDER BY repo")]
    if not repos:
        ui.header(STAGE, "nothing to fetch")
        ui.nothing_found("repositories in the database", "run: usage find")
        return

    ui.header(STAGE, f"{len(repos)} repos", f"({WORKERS} at a time)")
    ui.note(f"import names: {', '.join(import_names)}")
    counts = {
        "cloned": 0,
        "failed": 0,
        "too_big": 0,
        "imports": 0,
        "declared_only": 0,
        "vendored": 0,
    }
    done = 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(_one, name, cfg, import_names): name for name in repos}
        for future in concurrent.futures.as_completed(futures):
            name = futures[future]
            done += 1
            try:
                res = future.result()
            except Exception as exc:
                store.problem(STAGE, name, "crashed", str(exc))
                counts["failed"] += 1
                ui.progress(done, len(repos), name)
                continue

            ui.progress(done, len(repos), res["repo"], f"{res['mb']:.1f} MB" if res["mb"] else "")
            counts[res["status"] if res["status"] != "cloned" else "cloned"] += 1
            if res["error"]:
                store.problem(STAGE, name, res["status"], res["error"])
            if res["status"] == "cloned":
                if res["vendored"]:
                    counts["vendored"] += 1
                elif res["imports"]:
                    counts["imports"] += 1
                else:
                    counts["declared_only"] += 1

            store.execute(
                "UPDATE repos SET clone_status=?, commit_sha=?, imports_it=?, vendored=?"
                " WHERE repo=?",
                (res["status"], res["sha"], res["imports"], res["vendored"], name),
            )
            store.execute(
                "INSERT OR REPLACE INTO dependencies (repo,version,evidence) VALUES (?,?,?)",
                (name, res.get("version"), res.get("version_evidence", "unavailable")),
            )
            store.execute("DELETE FROM files WHERE repo=?", (name,))
            store.executemany(
                "INSERT OR REPLACE INTO files (repo, path) VALUES (?,?)",
                [(name, p) for p in res["files"]],
            )
            store.commit()

    ui.rule()
    ui.row("cloned", counts["cloned"])
    ui.row("failed", counts["failed"], "→ usage problems" if counts["failed"] else "")
    ui.row("too big", counts["too_big"], f"over {cfg.max_repo_mb} MB" if counts["too_big"] else "")
    ui.row("genuinely import it", counts["imports"])
    ui.row(
        "declared, never imported", counts["declared_only"], "listed as a dependency, never used"
    )
    ui.row("vendored copy", counts["vendored"], "excluded" if counts["vendored"] else "")

    if counts["imports"] == 0:
        ui.nothing_found(
            "repository actually imports this library",
            "either the import names are wrong (see the line above), or these\n"
            "    repos only declare the dependency. Check with: usage problems",
        )
        return
    ui.next_step("usage read")
