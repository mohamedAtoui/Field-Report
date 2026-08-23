"""Stage 3 - extract how the library is actually called.

For each repository that genuinely imports the library, parse the files that
touch it, record every call site, and blame those lines to get the authorship
column.

Order matters here. On a blobless clone, blaming a file fetches its history one
blob at a time - minutes per file. One batched prefetch per repository first
brings the whole thing down to seconds, so nothing is read before it is
prefetched.
"""
from __future__ import annotations

import json

from ..core import ui
from ..core.authors import Markers
from ..core.config import Config
from ..core.extract import extract
from ..core.gitio import Repo
from ..core.store import Store

STAGE = "read"

INSERT = (
    "INSERT INTO usage (source, repo, path, line, symbol, kind, resolved, how,"
    " args, shape, commit_sha, authored_at, author)"
    " VALUES ('wild',?,?,?,?,?,?,?,?,?,?,?,?)"
)


def _one(repo_name: str, paths: list[str], packages: list[str],
         markers: Markers, store: Store) -> dict:
    out = {"records": 0, "certain": 0, "unknown": 0, "failed": 0,
           "notebooks": 0, "agent": 0, "files": 0}
    repo = Repo(repo_name)
    if not repo.exists:
        return out

    source_paths = [p for p in paths if p.endswith(".py")]
    out["notebooks"] = sum(1 for p in paths if p.endswith(".ipynb"))
    if not source_paths:
        return out

    # One round trip for the contents AND the history the blame below needs.
    repo.prefetch(source_paths, history=True)

    rows, by_file = [], {}
    for path in source_paths:
        source = repo.read(path)
        if source is None:
            store.problem(STAGE, f"{repo_name}:{path}", "unreadable", "")
            continue
        out["files"] += 1
        records, error = extract(source, packages)
        if error:
            out["failed"] += 1
            store.execute(
                "UPDATE files SET parsed=0, parse_error=? WHERE repo=? AND path=?",
                (error[:300], repo_name, path))
            continue
        store.execute("UPDATE files SET parsed=1 WHERE repo=? AND path=?",
                      (repo_name, path))
        if records:
            by_file[path] = records

    # Blame only the lines that produced a record, not whole files.
    for path, records in by_file.items():
        blame = repo.blame(path, [r["line"] for r in records])
        commits = repo.commits(list(blame.values())) if blame else {}
        for record in records:
            sha = blame.get(record["line"])
            meta = commits.get(sha, {}) if sha else {}
            author, _tool = markers.classify(meta) if meta else ("unknown", None)
            if author == "agent":
                out["agent"] += 1
            if record["resolved"] == "certain":
                out["certain"] += 1
            else:
                out["unknown"] += 1
            rows.append((repo_name, path, record["line"], record["symbol"],
                         record["kind"], record["resolved"], record["how"],
                         record["args"], record["shape"], sha,
                         meta.get("authored_at"), author))

    out["records"] = len(rows)
    store.executemany(INSERT, rows)
    return out


def run(cfg: Config, store: Store, packages: list[str]) -> None:
    store.clear_problems(STAGE)
    store.execute("DELETE FROM usage WHERE source='wild'")
    repos = store.query(
        "SELECT repo FROM repos WHERE imports_it=1 AND COALESCE(vendored,0)=0"
        " ORDER BY repo")
    if not repos:
        ui.header(STAGE, "nothing to read")
        ui.nothing_found("repositories that import the library",
                         "run: usage fetch")
        return

    ui.header(STAGE, f"{len(repos)} repos")
    markers = Markers()
    total = {k: 0 for k in
             ("records", "certain", "unknown", "failed", "notebooks", "agent", "files")}

    for i, row in enumerate(repos, 1):
        name = row["repo"]
        paths = [f["path"] for f in store.query(
            "SELECT path FROM files WHERE repo=?", (name,))]
        try:
            result = _one(name, paths, packages, markers, store)
        except Exception as exc:
            store.problem(STAGE, name, "crashed", str(exc))
            ui.progress(i, len(repos), name)
            continue
        for key in total:
            total[key] += result[key]
        ui.progress(i, len(repos), name, f"{result['files']} files")
        store.commit()

    counted = total["certain"]
    ui.rule()
    ui.row("files parsed", total["files"])
    ui.row("call sites", total["records"])
    ui.row("resolved", counted, ui.percent(counted, total["records"]))
    ui.row("unknown receiver", total["unknown"],
           f"{ui.percent(total['unknown'], total['records'])}  not counted in any result")
    ui.row("parse failures", total["failed"],
           "→ usage problems" if total["failed"] else "")
    if total["notebooks"]:
        ui.row("notebooks skipped", total["notebooks"], "not supported in v1")
    ui.row("agent-marked", total["agent"],
           f"{ui.percent(total['agent'], total['records'])}  a lower bound: markers only")

    if counted == 0:
        ui.nothing_found(
            "call sites could be resolved",
            "the library is imported but no call resolved to it. Check the\n"
            "    import names shown by `usage fetch`, then: usage problems")
        return
    ui.next_step("usage canon")
