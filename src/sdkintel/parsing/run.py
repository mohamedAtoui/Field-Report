"""Parse stage - turn SDK-touching files into UsageRecords.

Per repo:
  1. read the SDK-touching files (blobs already fetched in stage 2)
  2. build the repo-level export index so shared client modules resolve
  3. extract records
  4. batch-prefetch history for those files, then blame the call lines to get
     introduction dates and the commit each usage came from

Blame is what makes trends and authorship possible, and it is also the most
expensive thing here - hence the strict prefetch discipline.
"""
from __future__ import annotations

import json

from ..pipeline import Ctx
from ..retrieval.gitio import GitError, PrefetchUnavailable, Repo
from .path_class import classify_path
from .python.extractor import SCHEMA_VERSION, extract
from .python.notebooks import notebook_to_python
from .python.repo_index import build_repo_index, cross_module_bindings

INSERT = (
    "INSERT OR REPLACE INTO usage_records (record_id, repo_id, snapshot_sha, file_path,"
    " language, adapter_version, schema_version, path_class, symbol, symbol_kind,"
    " receiver_chain, receiver_resolution, resolution_confidence, line, end_line,"
    " args_json, context_json, language_detail_json, introduced_at, last_modified_at,"
    " commit_sha) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
)


def _sdk_call_pairs(ctx: Ctx) -> set[str]:
    """Distinctive resource+method pairs the SDK exposes, e.g. "users.get".

    Used only to decide whether a call with an unresolvable receiver is worth
    recording as possible-but-unproven SDK usage.
    """
    rows = ctx.db.query(
        "SELECT public_path FROM symbols WHERE package=? AND kind='function'"
        " AND is_private=0 AND is_type_only=0", (ctx.cfg.package,))
    pairs = set()
    for row in rows:
        parts = row["public_path"].split(".")
        if len(parts) >= 2:
            pairs.add(".".join(parts[-2:]))
    return pairs


def parse_repo(ctx: Ctx, repo_id: str, import_names: list[str],
               call_pairs: set[str]) -> int:
    path = ctx.repo_dir(repo_id)
    if not path.exists():
        return 0
    repo = Repo(path)
    snapshot = ctx.db.scalar("SELECT snapshot_sha FROM repos WHERE repo_id=?", (repo_id,))
    files = ctx.db.query(
        "SELECT path, path_class FROM files WHERE repo_id=? AND sdk_touching=1", (repo_id,))
    if not files:
        return 0

    # Repo-level index: every python file, so shared client modules are visible.
    all_py = [r["path"] for r in ctx.db.query(
        "SELECT path FROM files WHERE repo_id=? AND path LIKE '%.py'", (repo_id,))]
    sources: dict[str, str] = {}
    for p in all_py[:2000]:
        text = repo.read(p, snapshot or "HEAD")
        if text is not None:
            sources[p] = text
    repo_exports = build_repo_index(sources, import_names)

    records: list[dict] = []
    for row in files:
        fpath, pclass = row["path"], row["path_class"]
        cell_map = None
        if fpath.endswith(".ipynb"):
            raw = repo.read(fpath, snapshot or "HEAD") or ""
            source, cell_map, dropped = notebook_to_python(raw)
            if dropped:
                ctx.count("notebook_cells_dropped", dropped)
        else:
            source = sources.get(fpath) or repo.read(fpath, snapshot or "HEAD") or ""
        if not source:
            continue
        cross = cross_module_bindings(source, repo_exports)
        recs, err = extract(source, import_names, repo_id=repo_id, file_path=fpath,
                            path_class=pclass or classify_path(fpath),
                            cross_module=cross, sdk_call_pairs=call_pairs)
        if err:
            ctx.db.execute(
                "UPDATE files SET parse_ok=0, parse_error=? WHERE repo_id=? AND path=?",
                (err[:400], repo_id, fpath))
            ctx.count("parse_failed")
            continue
        ctx.db.execute("UPDATE files SET parse_ok=1 WHERE repo_id=? AND path=?",
                       (repo_id, fpath))
        if cell_map:
            for rec in recs:
                ctx.count("notebook_records")
        records.extend(recs)

    if not records:
        return 0

    # History: one batched prefetch, then blame. Never the other way around.
    by_file: dict[str, list[int]] = {}
    for rec in records:
        by_file.setdefault(rec["file_path"], []).append(rec["line"])
    blame: dict[tuple[str, int], dict] = {}
    file_dates: dict[str, tuple] = {}
    try:
        try:
            repo.prefetch(list(by_file), history=True)
        except PrefetchUnavailable:
            ctx.count("history_degraded")
        for fpath, lines in by_file.items():
            file_dates[fpath] = repo.file_history(fpath)
            for line, info in repo.blame_lines(fpath, lines).items():
                blame[(fpath, line)] = info
    except GitError as exc:
        ctx.issue(repo_id, "blame_unavailable", str(exc)[:300])
    except Exception as exc:
        ctx.issue(repo_id, "history_failed", str(exc)[:300])

    # Re-parsing must replace this repo's records wholesale: an extractor change
    # can stop producing a record, and INSERT OR REPLACE alone would leave the
    # old row behind, quietly inflating every count that follows.
    ctx.db.execute("DELETE FROM usage_records WHERE repo_id=?", (repo_id,))

    rows = []
    for rec in records:
        info = blame.get((rec["file_path"], rec["line"]), {})
        first, last, _ = file_dates.get(rec["file_path"], (None, None, 0))
        rows.append((
            rec["record_id"], rec["repo_id"], snapshot, rec["file_path"], rec["language"],
            rec["adapter_version"], SCHEMA_VERSION, rec["path_class"], rec["symbol"],
            rec["symbol_kind"], rec["receiver_chain"], rec["receiver_resolution"],
            rec["resolution_confidence"], rec["line"], rec["end_line"], rec["args_json"],
            rec["context_json"], rec["language_detail_json"],
            info.get("authored_at") or first, last, info.get("commit")))
    ctx.db.executemany(INSERT, rows)
    for fpath, dates in file_dates.items():
        ctx.db.execute(
            "UPDATE files SET first_commit_at=?, last_commit_at=? WHERE repo_id=? AND path=?",
            (dates[0], dates[1], repo_id, fpath))
    return len(rows)


def parse_all(ctx: Ctx, import_names: list[str]) -> None:
    call_pairs = _sdk_call_pairs(ctx)
    ctx.count("sdk_call_pairs", len(call_pairs))
    repos = ctx.db.query(
        "SELECT repo_id FROM repos WHERE clone_status='cloned' AND uses_sdk=1"
        " AND (vendors_sdk IS NULL OR vendors_sdk=0)")
    for i, row in enumerate(repos, 1):
        try:
            n = parse_repo(ctx, row["repo_id"], import_names, call_pairs)
            ctx.count("records", n)
            if n:
                ctx.count("repos_with_records")
        except Exception as exc:
            ctx.issue(row["repo_id"], "parse_repo_failed", str(exc)[:400])
        if i % 20 == 0:
            ctx.db.commit()
            ctx.log(f"{i}/{len(repos)} repos parsed")
    ctx.db.commit()
    for res in ("certain", "inferred", "unknown"):
        ctx.count(f"confidence:{res}", ctx.db.scalar(
            "SELECT COUNT(*) FROM usage_records WHERE resolution_confidence=?", (res,)) or 0)
