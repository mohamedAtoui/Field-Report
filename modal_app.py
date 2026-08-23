"""Run the slow stages on Modal, one container per repository.

    modal run modal_app.py --config examples/clerk.json

**This is CPU and network fan-out, not GPU work.** Nothing in this pipeline is
GPU-shaped: it is `git clone` (network) and `ast.parse` (a few milliseconds of
CPU per file). A GPU would sit idle at 0% and cost money. What actually makes it
fast is doing 150 repositories at once instead of 8, which is the other thing
Modal is good at.

Locally, `fetch` and `read` are two stages so you can look between them. Here
they are deliberately fused: one container clones a repository, extracts its
call sites, blames them, and returns only the records - a few kilobytes. Nothing
large crosses the network and no shared volume is needed, because a repository
is born and dies inside a single container.

The extractor is imported, never reimplemented. Two copies of "what counts as a
call site" would drift apart, and then the fast path and the local path would
quietly disagree about the results.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

app = modal.App("library-usage")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("git")
    .pip_install("PyYAML>=6.0", "httpx>=0.27")
    .add_local_file("data/agent-markers.yaml", "/root/data/agent-markers.yaml")
    .add_local_python_source("usage")
)

# 150 concurrent clones is enough to finish a few hundred repositories in about
# a minute. Higher starts to look like abuse to GitHub, which serves these
# anonymously and will throttle rather than fail loudly.
MAX_CONTAINERS = 150


@app.function(image=image, cpu=1.0, memory=2048, timeout=900,
              retries=2, max_containers=MAX_CONTAINERS, scaledown_window=60)
def harvest(job: dict) -> dict:
    """Everything for one repository: clone, confirm, extract, blame."""
    from pathlib import Path as P

    from usage.core.authors import Markers
    from usage.core.extract import extract
    from usage.steps.fetch import _is_vendored, import_pattern
    from usage.core.gitio import Repo

    repo_name, packages = job["repo"], job["packages"]
    out = {"repo": repo_name, "status": "failed", "error": "", "sha": None,
           "imports": 0, "vendored": 0, "files": [], "records": [],
           "parse_errors": [], "notebooks": 0, "degraded": 0}

    repo = Repo(repo_name)
    try:
        repo.clone()
        out["sha"] = repo.head()
        out["status"] = "cloned"
    except Exception as exc:
        out["error"] = str(exc)[:200]
        return out

    try:
        py = [p for p in repo.files() if p.endswith(".py")]
        if not py:
            return out

        repo.prefetch(py)
        touching, grep_error = repo.grep_files(import_pattern(packages))
        if grep_error:
            # A slow repository must not be recorded as one that does not use
            # the library. This exact silent failure cost thirteen repositories.
            out["status"] = "failed"
            out["error"] = grep_error
            return out
        real = sorted(p for p in touching if not _is_vendored(p, packages))
        out["vendored"] = int(bool(touching) and not real)
        out["imports"] = int(bool(real))
        out["files"] = real
        out["degraded"] = int(repo.degraded)
        if not real:
            return out

        # History too, this time: blame needs it, and one batched fetch is the
        # difference between seconds and minutes on a blobless clone.
        out["notebooks"] = sum(1 for p in real if p.endswith(".ipynb"))
        repo.prefetch([p for p in real if p.endswith(".py")], history=True)
        markers = Markers(P("/root/data/agent-markers.yaml"))

        by_file = {}
        for path in [p for p in real if p.endswith(".py")]:
            source = repo.read(path)
            if source is None:
                continue
            records, error = extract(source, packages)
            if error:
                out["parse_errors"].append({"path": path, "error": error[:300]})
                continue
            if records:
                by_file[path] = records

        for path, records in by_file.items():
            blame = repo.blame(path, [r["line"] for r in records])
            commits = repo.commits(list(blame.values())) if blame else {}
            for record in records:
                sha = blame.get(record["line"])
                meta = commits.get(sha, {}) if sha else {}
                author, _tool = markers.classify(meta) if meta else ("unknown", None)
                out["records"].append({
                    **record, "path": path, "commit_sha": sha,
                    "authored_at": meta.get("authored_at"), "author": author,
                })
    except Exception as exc:
        out["error"] = f"{type(exc).__name__}: {exc}"[:200]
    return out


@app.local_entrypoint()
def main(config: str = "", db: str = "out/usage.db", find: bool = True):
    """Discover locally, harvest in parallel, write the results locally."""
    import sys

    sys.path.insert(0, str(Path(__file__).parent / "src"))
    from usage.core import ui
    from usage.cli import import_names, load_config
    from usage.core.store import Store

    if not config:
        raise SystemExit("usage: modal run modal_app.py --config examples/<library>.json")

    cfg = load_config(config)
    store = Store(db)
    packages = import_names(cfg, store)

    if find:
        from usage.steps.find import run as find_run
        find_run(cfg, store)

    repos = [r["repo"] for r in store.query("SELECT repo FROM repos ORDER BY repo")]
    if not repos:
        raise SystemExit("no repositories to harvest - check `usage ... find`")

    store.clear_problems("fetch")
    store.clear_problems("read")
    store.execute("DELETE FROM usage WHERE source='wild'")

    ui.header("harvest", f"{len(repos)} repos on Modal",
              f"({MAX_CONTAINERS} at a time)")
    ui.note(f"import names: {', '.join(packages)}")

    jobs = [{"repo": name, "packages": packages} for name in repos]
    totals = {"cloned": 0, "failed": 0, "imports": 0, "declared_only": 0,
              "vendored": 0, "records": 0, "certain": 0, "unknown": 0,
              "agent": 0, "parse_errors": 0, "notebooks": 0, "files": 0}
    started = time.time()

    for done, result in enumerate(harvest.map(jobs, order_outputs=False), start=1):
        ui.progress(done, len(repos), result["repo"])
        if result["status"] != "cloned":
            totals["failed"] += 1
            # Name the actual failure. Calling a grep timeout "clone_failed"
            # sends whoever reads this table looking in the wrong place.
            kind = "clone_failed" if not result["sha"] else "scan_failed"
            store.problem("fetch", result["repo"], kind, result["error"])
        else:
            totals["cloned"] += 1
            if result["vendored"]:
                totals["vendored"] += 1
            elif result["imports"]:
                totals["imports"] += 1
            else:
                totals["declared_only"] += 1
        if result["error"] and result["status"] == "cloned":
            store.problem("read", result["repo"], "harvest_error", result["error"])

        totals["files"] += len(result["files"])
        totals["notebooks"] += result["notebooks"]
        for failure in result["parse_errors"]:
            totals["parse_errors"] += 1
            store.problem("read", f"{result['repo']}:{failure['path']}",
                          "parse_error", failure["error"])

        store.execute(
            "UPDATE repos SET clone_status=?, commit_sha=?, imports_it=?, vendored=?"
            " WHERE repo=?",
            (result["status"], result["sha"], result["imports"], result["vendored"],
             result["repo"]))
        store.execute("DELETE FROM files WHERE repo=?", (result["repo"],))
        store.executemany("INSERT OR REPLACE INTO files (repo, path) VALUES (?,?)",
                          [(result["repo"], p) for p in result["files"]])
        store.executemany(
            "INSERT INTO usage (source, repo, path, line, symbol, kind, resolved,"
            " how, args, shape, commit_sha, authored_at, author)"
            " VALUES ('wild',?,?,?,?,?,?,?,?,?,?,?,?)",
            [(result["repo"], r["path"], r["line"], r["symbol"], r["kind"],
              r["resolved"], r["how"], r["args"], r["shape"], r["commit_sha"],
              r["authored_at"], r["author"]) for r in result["records"]])
        for record in result["records"]:
            totals["records"] += 1
            totals["certain" if record["resolved"] == "certain" else "unknown"] += 1
            if record["author"] == "agent":
                totals["agent"] += 1
        store.commit()

    elapsed = time.time() - started
    ui.rule()
    ui.row("cloned", totals["cloned"])
    ui.row("failed", totals["failed"], "→ usage problems" if totals["failed"] else "")
    ui.row("genuinely import it", totals["imports"])
    ui.row("declared, never imported", totals["declared_only"],
           "listed as a dependency, never used")
    ui.row("vendored copy", totals["vendored"], "excluded" if totals["vendored"] else "")
    ui.rule()
    ui.row("files parsed", totals["files"])
    ui.row("call sites", totals["records"])
    ui.row("resolved", totals["certain"],
           ui.percent(totals["certain"], totals["records"]))
    ui.row("unknown receiver", totals["unknown"],
           f"{ui.percent(totals['unknown'], totals['records'])}  not counted in any result")
    ui.row("parse failures", totals["parse_errors"],
           "→ usage problems" if totals["parse_errors"] else "")
    if totals["notebooks"]:
        ui.row("notebooks skipped", totals["notebooks"], "not supported in v1")
    ui.row("agent-marked", totals["agent"],
           f"{ui.percent(totals['agent'], totals['records'])}  a lower bound: markers only")
    ui.rule()
    rate = len(repos) / elapsed if elapsed else 0
    ui.row("elapsed", f"{elapsed:.0f}s", f"{rate:.1f} repos/sec")

    if totals["certain"] == 0:
        ui.nothing_found(
            "call sites could be resolved",
            "check the import names above, then: usage problems")
    else:
        ui.next_step("usage canon", db)
    store.close()
