"""Stage 6 - the deliverable.

A Markdown report. Three slices are mandatory everywhere because leaving any of
them out makes the numbers misleading: SDK version, authorship tier, and
executed vs peripheral path. Any other dimension can be applied as a filter to
the whole analysis.

Two rules the report never breaks:
  * every number links back to specific repositories and lines
  * anything the system could not determine is stated, not hidden
"""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path

from ..analyze.layer_a import MIN_SUPPORT, wilson
from ..pipeline import Ctx

TEMPLATE_DIR = Path(__file__).parent / "templates"


def _pct(n, d):
    return f"{100 * n / d:.0f}%" if d else "n/a"


def _slice_counts(ctx: Ctx, column: str, where: str = "", params=()) -> list[dict]:
    return ctx.db.query(f"""
        SELECT COALESCE({column}, 'unknown') AS bucket,
               COUNT(*) AS records, COUNT(DISTINCT u.repo_id) AS repos
        FROM usage_records u JOIN repos r ON r.repo_id = u.repo_id
        WHERE r.corpus='wild' AND (r.vendors_sdk IS NULL OR r.vendors_sdk=0) {where}
        GROUP BY bucket ORDER BY records DESC
    """, params)


def mandatory_slices(ctx: Ctx) -> dict:
    return {
        "by_version": _slice_counts(ctx, "r.sdk_version"),
        "by_authorship": _slice_counts(ctx, "u.authorship"),
        "by_path_class": _slice_counts(ctx, "u.path_class"),
    }


def trends(ctx: Ctx) -> list[dict]:
    """When surviving usage was introduced, by quarter.

    This is a surviving-code trend: usage that was added and later removed is
    invisible here, so a flat line means "no new adoption in surviving code",
    not necessarily "nobody tried it". Stated in the report.
    """
    rows = ctx.db.query("""
        SELECT substr(u.introduced_at, 1, 4) AS year,
               CASE
                 WHEN substr(u.introduced_at, 6, 2) IN ('01','02','03') THEN 'Q1'
                 WHEN substr(u.introduced_at, 6, 2) IN ('04','05','06') THEN 'Q2'
                 WHEN substr(u.introduced_at, 6, 2) IN ('07','08','09') THEN 'Q3'
                 ELSE 'Q4' END AS quarter,
               COUNT(*) AS records, COUNT(DISTINCT u.repo_id) AS repos
        FROM usage_records u JOIN repos r ON r.repo_id = u.repo_id
        WHERE r.corpus='wild' AND u.introduced_at IS NOT NULL
        GROUP BY year, quarter ORDER BY year, quarter
    """)
    return [r for r in rows if r["year"]]


def documented_vs_real(ctx: Ctx) -> dict:
    """Goal 3: what the official examples show versus what people build.

    'Documented' is operationalised as the SDK's own example corpus, which is
    honest and cheap; full docs-site prose is a different project and the report
    says so rather than pretending otherwise.
    """
    def symbol_set(corpus):
        return {r["symbol"]: r["repos"] for r in ctx.db.query("""
            SELECT u.symbol, COUNT(DISTINCT u.repo_id) AS repos
            FROM usage_records u JOIN repos r ON r.repo_id = u.repo_id
            WHERE r.corpus=? AND u.symbol IS NOT NULL AND u.in_catalog=1
              AND u.resolution_confidence='certain' AND u.symbol_kind != 'import_only'
            GROUP BY u.symbol
        """, (corpus,))}
    docs, wild = symbol_set("official_examples"), symbol_set("wild")
    return {
        "available": bool(docs),
        "documented_only": sorted(set(docs) - set(wild)),
        "wild_only": sorted(set(wild) - set(docs), key=lambda s: -wild[s])[:25],
        "shared": sorted(set(docs) & set(wild)),
    }


def honesty(ctx: Ctx) -> dict:
    total = ctx.db.scalar("SELECT COUNT(*) FROM usage_records") or 0
    by_conf = {r["bucket"]: r["records"] for r in
               _slice_counts(ctx, "u.resolution_confidence")}
    return {
        "records_total": total,
        "resolution": by_conf,
        "unresolved_pct": _pct(by_conf.get("unknown", 0), total),
        "parse_failures": ctx.db.scalar(
            "SELECT COUNT(*) FROM files WHERE parse_ok=0") or 0,
        "files_parsed": ctx.db.scalar(
            "SELECT COUNT(*) FROM files WHERE parse_ok=1") or 0,
        "version_indeterminate": ctx.db.scalar(
            "SELECT COUNT(*) FROM repos WHERE corpus='wild' AND uses_sdk=1"
            " AND version_resolution='indeterminate'") or 0,
        "declared_but_unused": ctx.db.scalar(
            "SELECT COUNT(*) FROM repos WHERE clone_status='cloned' AND uses_sdk=0") or 0,
        "clone_failures": ctx.db.scalar(
            "SELECT COUNT(*) FROM repos WHERE clone_status='failed'") or 0,
        "vendored": ctx.db.scalar(
            "SELECT COUNT(*) FROM repos WHERE vendors_sdk=1") or 0,
        "stale_records": ctx.db.scalar(
            "SELECT COUNT(*) FROM usage_records WHERE stale=1") or 0,
        "catalog_notes": _catalog_notes(ctx),
        "authorship_note": (
            "Agent authorship is detected only from explicit markers (commit "
            "trailers and known agent bot identities). Most agent-written code "
            "carries no marker, and marker stripping is more common in "
            "professional repositories, so the marked-agent share is a strict "
            "lower bound. 'unknown' is reported as its own band and never "
            "folded into 'human'."),
    }


def _catalog_notes(ctx: Ctx) -> list[dict]:
    """One line per kind of limitation, not one per catalogued version."""
    rows = ctx.db.query(
        "SELECT detail FROM catalog_honesty WHERE package=?", (ctx.cfg.package,))
    reexport_counts = []
    others = []
    for row in rows:
        detail = row["detail"]
        m = re.match(r"(\d+) external re-exports", detail or "")
        if m:
            reexport_counts.append(int(m.group(1)))
        elif detail not in others:
            others.append(detail)
    notes = []
    if reexport_counts:
        notes.append({"detail":
            f"{min(reexport_counts)}-{max(reexport_counts)} symbols per catalogued "
            "version are re-exports of dependency types (typing, httpx). They are "
            "not counted as this SDK's surface."})
    notes.extend({"detail": d} for d in others)
    return notes


def build_report(ctx: Ctx, metrics: dict, findings: list, out_path: Path) -> Path:
    from jinja2 import Environment, FileSystemLoader

    env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)),
                      trim_blocks=True, lstrip_blocks=True)
    env.filters["pct"] = _pct
    template = env.get_template("report.md.j2")

    repos = ctx.db.query("""
        SELECT COUNT(*) AS total,
               SUM(CASE WHEN uses_sdk=1 THEN 1 ELSE 0 END) AS using_sdk,
               SUM(CASE WHEN clone_status='cloned' THEN 1 ELSE 0 END) AS cloned
        FROM repos WHERE corpus='wild'
    """)[0]
    tiers = ctx.db.query("""
        SELECT COALESCE(seriousness_tier,'unknown') AS tier, COUNT(*) AS repos
        FROM repos WHERE corpus='wild' AND uses_sdk=1 GROUP BY tier ORDER BY tier
    """)
    frameworks: dict[str, int] = {}
    for row in ctx.db.query("SELECT frameworks_json FROM repos WHERE uses_sdk=1"):
        for fw in json.loads(row["frameworks_json"] or "[]"):
            frameworks[fw] = frameworks.get(fw, 0) + 1
    co_deps: dict[str, int] = {}
    for row in ctx.db.query("SELECT co_deps_json FROM repos WHERE uses_sdk=1"):
        for dep in json.loads(row["co_deps_json"] or "[]"):
            co_deps[dep] = co_deps.get(dep, 0) + 1

    rendered = template.render(
        package=ctx.cfg.package,
        generated_at=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        run_id=ctx.run_id,
        repos=repos,
        tiers=tiers,
        metrics=metrics,
        slices=mandatory_slices(ctx),
        trends=trends(ctx),
        docs=documented_vs_real(ctx),
        honesty=honesty(ctx),
        findings=findings,
        outliers=metrics.get("outliers", [])[:20],
        frameworks=sorted(frameworks.items(), key=lambda kv: -kv[1])[:12],
        co_deps=sorted(co_deps.items(), key=lambda kv: -kv[1])[:15],
        min_support=MIN_SUPPORT,
        issues=ctx.db.query("""
            SELECT kind, COUNT(*) AS n FROM issues WHERE run_id=?
            GROUP BY kind ORDER BY n DESC""", (ctx.run_id,)),
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(rendered)
    return out_path
