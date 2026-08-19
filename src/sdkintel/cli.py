"""Command line entry point.

One subcommand per pipeline stage, plus ``run`` for all of them. Stages are
resumable and independent: they communicate only through the database, so you
can re-run any one of them alone while debugging.

    sdkintel run --config runs/clerk.json         # everything
    sdkintel parse --config runs/clerk.json       # just re-extract
    sdkintel status                               # what ran, what broke
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

from .config import Config
from .pipeline import Ctx, stage
from .store.db import loads, open_db


def _ctx(args) -> Ctx:
    cfg = Config.load(args.config) if args.config else Config()
    if getattr(args, "frozen", False):
        cfg.frozen = True
    if getattr(args, "max_repos", None):
        cfg.max_repos = args.max_repos
    db = open_db(args.db)
    run_id = args.run or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S")
    existing = db.one("SELECT run_id FROM runs WHERE run_id=?", (run_id,))
    if not existing:
        db.execute(
            "INSERT INTO runs (run_id, package, registry, language, created_at, config_json)"
            " VALUES (?,?,?,?,?,?)",
            (run_id, cfg.package, cfg.registry, cfg.language,
             dt.datetime.now(dt.timezone.utc).isoformat(), json.dumps(cfg.to_dict())))
        db.commit()
    return Ctx(cfg=cfg, db=db, run_id=run_id, cache_dir=Path(args.cache),
               out_dir=Path(args.out), verbose=args.verbose)


def _import_names(ctx: Ctx) -> list[str]:
    if ctx.cfg.import_names:
        return ctx.cfg.import_names
    guess = ctx.cfg.package.replace("-", "_")
    row = ctx.db.one("SELECT public_path FROM symbols WHERE package=? LIMIT 1",
                     (ctx.cfg.package,))
    if row:
        return [row["public_path"].split(".")[0]]
    return [guess]


# ---------------------------------------------------------------- stages
def cmd_discover(ctx: Ctx) -> None:
    from .discovery.sources import discover
    with stage(ctx, "discover"):
        discover(ctx)


def cmd_catalog(ctx: Ctx) -> list[str]:
    from .surface.build import build_catalog
    with stage(ctx, "catalog"):
        return build_catalog(ctx)


def cmd_retrieve(ctx: Ctx, names: list[str]) -> None:
    from .retrieval.fetch import retrieve
    with stage(ctx, "retrieve"):
        retrieve(ctx, names)


def cmd_parse(ctx: Ctx, names: list[str]) -> None:
    from .parsing.run import parse_all
    with stage(ctx, "parse"):
        parse_all(ctx, names)


def cmd_profile(ctx: Ctx) -> None:
    from .dimensions.profile import profile_all
    with stage(ctx, "profile"):
        profile_all(ctx)


def cmd_attribute(ctx: Ctx) -> None:
    from .authorship.attribute import attribute
    with stage(ctx, "attribute"):
        attribute(ctx)


def cmd_analyze(ctx: Ctx, pack: Path | None):
    from .analyze.layer_a import run_layer_a
    from .analyze.layer_b import run_layer_b
    with stage(ctx, "analyze"):
        metrics = run_layer_a(ctx)
        findings = run_layer_b(ctx, pack)
    return metrics, findings


def cmd_report(ctx: Ctx, metrics, findings) -> Path:
    from .report.build import build_report
    with stage(ctx, "report"):
        path = ctx.out_dir / f"report-{ctx.cfg.package}-{ctx.run_id}.md"
        build_report(ctx, metrics, findings, path)
    return path


def cmd_status(ctx: Ctx) -> None:
    print(f"\nRuns in {ctx.db.url}:")
    for row in ctx.db.query(
            "SELECT run_id, package, created_at FROM runs ORDER BY created_at DESC LIMIT 10"):
        print(f"  {row['run_id']}  {row['package']}  {row['created_at']}")
    print("\nStages (latest run):")
    latest = ctx.db.one("SELECT run_id FROM runs ORDER BY created_at DESC LIMIT 1")
    if not latest:
        return
    for row in ctx.db.query(
            "SELECT stage, status, started_at, counts_json, error FROM stage_runs"
            " WHERE run_id=? ORDER BY started_at", (latest["run_id"],)):
        counts = loads(row["counts_json"]) or {}
        summary = " ".join(f"{k}={v}" for k, v in sorted(counts.items())
                           if not k.startswith("issue:"))
        mark = {"ok": "ok  ", "failed": "FAIL", "running": "... "}.get(row["status"], "?")
        print(f"  [{mark}] {row['stage']:10} {summary}")
        if row["error"]:
            print(f"         error: {row['error'].strip().splitlines()[-1][:160]}")
    print("\nProblems:")
    rows = ctx.db.query(
        "SELECT stage, kind, COUNT(*) n FROM issues WHERE run_id=?"
        " GROUP BY stage, kind ORDER BY n DESC LIMIT 20", (latest["run_id"],))
    if not rows:
        print("  none")
    for row in rows:
        print(f"  {row['n']:5}  {row['stage']}/{row['kind']}")


def cmd_outliers(ctx: Ctx, args) -> None:
    if args.action == "list":
        rows = ctx.db.query(
            "SELECT outlier_id, detector, description, support_n, total_n, status"
            " FROM outliers ORDER BY support_n DESC LIMIT ?", (args.limit,))
        for row in rows:
            print(f"[{row['status']:10}] {row['outlier_id']}")
            print(f"    {row['description']}  ({row['support_n']}/{row['total_n']})")
    elif args.action == "label":
        ctx.db.execute(
            "UPDATE outliers SET status=?, labeled_at=?, labeled_by=? WHERE outlier_id=?",
            (args.label, dt.datetime.now(dt.timezone.utc).isoformat(),
             args.by or "unknown", args.outlier_id))
        ctx.db.commit()
        print(f"{args.outlier_id} -> {args.label}")


def cmd_scaffold(ctx: Ctx, args) -> None:
    from .loop.scaffold import scaffold_rule
    print(scaffold_rule(ctx, args.outlier_id))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="sdkintel", description=__doc__)
    parser.add_argument("--config", help="run config JSON")
    parser.add_argument("--db", help="sqlite:///path or postgresql://... (Supabase)")
    parser.add_argument("--cache", default="cache", help="cache directory")
    parser.add_argument("--out", default="out", help="output directory")
    parser.add_argument("--run", help="run id (defaults to a timestamp)")
    parser.add_argument("--pack", help="rule pack YAML (Layer B)")
    parser.add_argument("--frozen", action="store_true",
                        help="never touch the network; use cached data only")
    parser.add_argument("--max-repos", type=int)
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="cmd", required=True)
    for name in ("run", "discover", "catalog", "retrieve", "parse", "profile",
                 "attribute", "analyze", "report", "status"):
        sub.add_parser(name)
    p_out = sub.add_parser("outliers")
    p_out.add_argument("action", choices=["list", "label"])
    p_out.add_argument("outlier_id", nargs="?")
    p_out.add_argument("--label", choices=["wrong", "fine", "unreviewed"])
    p_out.add_argument("--by")
    p_out.add_argument("--limit", type=int, default=30)
    p_rule = sub.add_parser("rules")
    p_rule.add_argument("action", choices=["scaffold", "validate"])
    p_rule.add_argument("outlier_id", nargs="?")

    args = parser.parse_args(argv)
    ctx = _ctx(args)
    pack = Path(args.pack) if args.pack else None

    try:
        if args.cmd == "status":
            cmd_status(ctx)
        elif args.cmd == "outliers":
            cmd_outliers(ctx, args)
        elif args.cmd == "rules":
            if args.action == "scaffold":
                cmd_scaffold(ctx, args)
            else:
                from .analyze.layer_b import load_pack, validate_pack
                problems = validate_pack(ctx, load_pack(pack))
                print("\n".join(problems) if problems else "pack validates cleanly")
        elif args.cmd == "run":
            cmd_discover(ctx)
            names = cmd_catalog(ctx)
            cmd_retrieve(ctx, names)
            cmd_parse(ctx, names)
            cmd_profile(ctx)
            cmd_attribute(ctx)
            metrics, findings = cmd_analyze(ctx, pack)
            path = cmd_report(ctx, metrics, findings)
            print(f"\nReport: {path}")
        elif args.cmd == "discover":
            cmd_discover(ctx)
        elif args.cmd == "catalog":
            cmd_catalog(ctx)
        elif args.cmd == "retrieve":
            cmd_retrieve(ctx, _import_names(ctx))
        elif args.cmd == "parse":
            cmd_parse(ctx, _import_names(ctx))
        elif args.cmd == "profile":
            cmd_profile(ctx)
        elif args.cmd == "attribute":
            cmd_attribute(ctx)
        elif args.cmd == "analyze":
            cmd_analyze(ctx, pack)
        elif args.cmd == "report":
            metrics, findings = cmd_analyze(ctx, pack)
            print(f"\nReport: {cmd_report(ctx, metrics, findings)}")
    finally:
        ctx.db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
