"""Layer A - everything computable from a package name alone.

No SDK knowledge, no rules, no configuration. This layer must be useful on its
own, so it answers: what versions are people on, what surface do they touch,
what do they pass, what do they use together, in what shape of code, and what
looks statistically strange.

Two guardrails run through all of it:
  * minimum support - a share computed over 4 observations is not a finding, so
    thin cells report "insufficient data" instead of a number
  * outliers are candidates, never findings. Pattern-mining misuse detectors
    score 0-11% precision in the literature; the only known fix is a human
    labelling them, which is what the feedback loop is for.
"""
from __future__ import annotations

import json
import math

from ..pipeline import Ctx
from ..store.db import dumps

MIN_SUPPORT = 5          # below this we do not report a share at all
OUTLIER_MAX_SHARE = 0.05  # "long tail" = at most this share of observations


def wilson(successes: int, total: int) -> tuple[float, float]:
    """95% Wilson interval - honest about small samples."""
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = successes / total
    denom = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denom
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return max(0.0, centre - margin), min(1.0, centre + margin)


def _base_where(scope: str = "wild") -> str:
    """Records that may carry conclusions.

    Excludes unresolved receivers (we could not prove they are the SDK) and
    repos vendoring the SDK's own source (its internal calls are not usage).
    """
    return (
        " FROM usage_records u JOIN repos r ON r.repo_id = u.repo_id"
        f" WHERE r.corpus = '{scope}' AND (r.vendors_sdk IS NULL OR r.vendors_sdk = 0)"
        "   AND u.resolution_confidence = 'certain'"
        # The symbol must exist in the SDK's own surface. Attribute chains can run
        # off the end of it - state.payload.items() is a dict method on returned
        # data, not API surface - and counting those invents symbols.
        "   AND u.in_catalog = 1"
    )


def version_metrics(ctx: Ctx) -> dict:
    rows = ctx.db.query("""
        SELECT r.sdk_version AS version, r.version_resolution AS resolution,
               r.releases_behind, r.version_age_days, COUNT(*) AS repos
        FROM repos r WHERE r.corpus='wild' AND r.uses_sdk=1
        GROUP BY r.sdk_version, r.version_resolution, r.releases_behind, r.version_age_days
        ORDER BY repos DESC
    """)
    latest = ctx.db.one(
        "SELECT version FROM releases WHERE package=? ORDER BY ordinal DESC LIMIT 1",
        (ctx.cfg.package,))
    behind = [r["releases_behind"] for r in rows if r["releases_behind"] is not None]
    return {
        "latest": latest["version"] if latest else None,
        "distribution": rows,
        "median_releases_behind": sorted(behind)[len(behind) // 2] if behind else None,
        "indeterminate_repos": sum(r["repos"] for r in rows
                                   if r["resolution"] == "indeterminate"),
    }


def surface_coverage(ctx: Ctx) -> dict:
    """Which exported symbols are used, and which nobody touches.

    The denominator is public, non-type-only callables and resources. Generated
    request/response model classes are excluded by default - counting them would
    make coverage look tiny for reasons that tell an SDK owner nothing - but
    they are reported separately so the choice is visible.
    """
    package = ctx.cfg.package
    total = ctx.db.scalar(
        "SELECT COUNT(*) FROM symbols WHERE package=? AND is_private=0"
        " AND is_type_only=0 AND kind IN ('function','resource')", (package,)) or 0
    used = ctx.db.query(f"""
        SELECT u.symbol, COUNT(DISTINCT u.repo_id) AS repos, COUNT(*) AS calls
        {_base_where()} AND u.symbol IS NOT NULL AND u.symbol_kind != 'import_only'
        GROUP BY u.symbol ORDER BY repos DESC, calls DESC
    """)
    used_paths = {r["symbol"] for r in used}
    never = ctx.db.query("""
        SELECT public_path, deprecated_in FROM symbols
        WHERE package=? AND is_private=0 AND is_type_only=0
          AND kind IN ('function','resource') ORDER BY public_path
    """, (package,))
    never_used = [r["public_path"] for r in never if r["public_path"] not in used_paths]
    type_only = ctx.db.scalar(
        "SELECT COUNT(*) FROM symbols WHERE package=? AND is_type_only=1", (package,)) or 0
    private_used = ctx.db.query(f"""
        SELECT u.symbol, COUNT(DISTINCT u.repo_id) AS repos
        {_base_where()} AND u.symbol IS NOT NULL
        GROUP BY u.symbol
    """)
    private_paths = {r["public_path"] for r in ctx.db.query(
        "SELECT public_path FROM symbols WHERE package=? AND is_private=1", (package,))}
    return {
        "surface_total": total,
        "used": used,
        "used_count": len([s for s in used_paths if s]),
        "never_used": never_used,
        "coverage_pct": round(100 * len(used_paths & {r["public_path"] for r in never})
                              / total, 1) if total else None,
        "type_only_excluded": type_only,
        "private_usage": [r for r in private_used if r["symbol"] in private_paths],
    }


def argument_patterns(ctx: Ctx) -> list[dict]:
    """Which options people pass, and which defaults nobody ever overrides."""
    rows = ctx.db.query(f"""
        SELECT u.symbol, u.args_json {_base_where()}
        AND u.symbol IS NOT NULL AND u.symbol_kind IN ('method','function','constructor')
    """)
    per_symbol: dict[str, dict] = {}
    for row in rows:
        entry = per_symbol.setdefault(row["symbol"], {"calls": 0, "kwargs": {}, "positional": 0})
        entry["calls"] += 1
        try:
            args = json.loads(row["args_json"] or "[]")
        except json.JSONDecodeError:
            continue
        for arg in args:
            if arg.get("name"):
                stats = entry["kwargs"].setdefault(arg["name"], {"n": 0, "value_counts": {}})
                stats["n"] += 1
                val = arg.get("literal_value")
                if val is not None and not isinstance(val, (dict, list)):
                    key = str(val)[:40]
                    stats["value_counts"][key] = stats["value_counts"].get(key, 0) + 1
            else:
                entry["positional"] += 1
    out = []
    for symbol, entry in per_symbol.items():
        if entry["calls"] < MIN_SUPPORT:
            continue
        params = ctx.db.one(
            "SELECT params_json FROM symbols WHERE package=? AND public_path=?",
            (ctx.cfg.package, symbol))
        declared = []
        if params and params["params_json"]:
            try:
                declared = [p["name"] for p in json.loads(params["params_json"])
                            if p["name"] not in ("self", "cls")]
            except json.JSONDecodeError:
                pass
        never_set = [p for p in declared if p not in entry["kwargs"]]
        out.append({"symbol": symbol, "calls": entry["calls"],
                    "kwargs": entry["kwargs"], "never_overridden": never_set,
                    "declared_params": len(declared)})
    out.sort(key=lambda r: -r["calls"])
    return out


def co_occurrence(ctx: Ctx, top: int = 25) -> list[dict]:
    """Which parts of the SDK get used together - the workflows people build."""
    rows = ctx.db.query(f"""
        SELECT DISTINCT u.repo_id, u.symbol {_base_where()}
        AND u.symbol IS NOT NULL AND u.symbol_kind != 'import_only'
    """)
    by_repo: dict[str, set] = {}
    for row in rows:
        by_repo.setdefault(row["repo_id"], set()).add(row["symbol"])
    pairs: dict[tuple, int] = {}
    for symbols in by_repo.values():
        ordered = sorted(symbols)
        for i, a in enumerate(ordered):
            for b in ordered[i + 1:]:
                pairs[(a, b)] = pairs.get((a, b), 0) + 1
    out = [{"a": a, "b": b, "repos": n} for (a, b), n in pairs.items()
           if n >= max(MIN_SUPPORT // 2, 2)]
    out.sort(key=lambda r: -r["repos"])
    return out[:top]


def contextual_patterns(ctx: Ctx) -> dict:
    rows = ctx.db.query(f"SELECT u.context_json, u.path_class {_base_where()}"
                        " AND u.symbol IS NOT NULL AND u.symbol_kind != 'import_only'")
    counts = {"total": 0, "async": 0, "in_loop": 0, "error_handled": 0,
              "broad_except": 0, "retry_wrapped": 0, "concurrent": 0,
              "module_level_client": 0}
    for row in rows:
        try:
            ctxj = json.loads(row["context_json"] or "{}")
        except json.JSONDecodeError:
            continue
        counts["total"] += 1
        counts["async"] += bool(ctxj.get("is_async"))
        counts["in_loop"] += bool(ctxj.get("in_loop"))
        counts["error_handled"] += ctxj.get("error_handled") == "sdk"
        counts["broad_except"] += ctxj.get("error_handled") == "broad"
        counts["retry_wrapped"] += bool(ctxj.get("retry_wrapped"))
        counts["concurrent"] += bool(ctxj.get("in_concurrent_construct"))
        counts["module_level_client"] += ctxj.get("enclosing_kind") == "module"
    return counts


def staleness(ctx: Ctx) -> None:
    """Mark usage that cannot execute on the version the repo pins.

    Code that would crash on first run is stale or unexecuted - it is not misuse,
    and reporting it as such would be a false accusation. It gets its own bucket.
    """
    package = ctx.cfg.package
    ctx.db.execute("UPDATE usage_records SET in_catalog=0, stale=0")
    ctx.db.execute(f"""
        UPDATE usage_records SET in_catalog = 1
        WHERE symbol IS NOT NULL AND EXISTS (
            SELECT 1 FROM symbols s WHERE s.package = '{package}'
              AND s.public_path = usage_records.symbol)
    """)
    rows = ctx.db.query("""
        SELECT u.record_id, u.symbol, u.sdk_version, s.introduced_in, s.removed_in
        FROM usage_records u JOIN symbols s ON s.public_path = u.symbol
        WHERE u.sdk_version IS NOT NULL AND u.version_resolution = 'exact'
    """)
    stale_ids = []
    order = {r["version"]: r["ordinal"] for r in ctx.db.query(
        "SELECT version, ordinal FROM releases WHERE package=?", (package,))}
    # Only versions we actually opened can support a staleness claim: symbol
    # lifetimes are interpolated between catalogued versions, so a version in
    # between might well contain a symbol the interpolation says was gone.
    catalogued = {r["version"] for r in ctx.db.query(
        "SELECT version FROM releases WHERE package=? AND surface_hash IS NOT NULL",
        (package,))}
    for row in rows:
        if row["sdk_version"] not in catalogued:
            continue
        pinned = order.get(row["sdk_version"])
        intro = order.get(row["introduced_in"])
        removed = order.get(row["removed_in"])
        if pinned is None:
            continue
        if (intro is not None and pinned < intro) or \
           (removed is not None and pinned >= removed):
            stale_ids.append(row["record_id"])
    for i in range(0, len(stale_ids), 500):
        chunk = stale_ids[i:i + 500]
        marks = ",".join("?" for _ in chunk)
        ctx.db.execute(f"UPDATE usage_records SET stale=1 WHERE record_id IN ({marks})",
                       chunk)
    ctx.db.commit()
    ctx.count("stale_records", len(stale_ids))


def detect_outliers(ctx: Ctx) -> list[dict]:
    """Long-tail patterns worth a human's attention. Candidates, not findings."""
    out: list[dict] = []

    def add(detector: str, description: str, support: int, total: int, examples: list):
        if support < 2 or total < MIN_SUPPORT:
            return
        share = support / total
        if share > OUTLIER_MAX_SHARE:
            return
        low, high = wilson(support, total)
        out.append({
            "outlier_id": f"{detector}:{abs(hash(description)) % 10**10}",
            "detector": detector, "description": description, "support_n": support,
            "total_n": total, "share": share, "ci_low": low, "ci_high": high,
            "examples": examples[:5],
        })

    # 1. rare argument values on otherwise common calls
    for entry in argument_patterns(ctx):
        for name, stats in entry["kwargs"].items():
            for value, n in stats["value_counts"].items():
                ex = ctx.db.query(f"""
                    SELECT u.record_id, u.repo_id, u.file_path, u.line {_base_where()}
                    AND u.symbol=? AND u.args_json LIKE ? LIMIT 5
                """, (entry["symbol"], f'%"{name}"%{value}%'))
                add("rare_argument_value",
                    f"{entry['symbol']} called with {name}={value} "
                    f"({n} of {entry['calls']} calls)",
                    n, entry["calls"], ex)

    # 2. calls in loops where most callers do not loop
    ctxp = contextual_patterns(ctx)
    if ctxp["total"]:
        add("calls_in_loop", "SDK calls inside a loop (possible N+1 request pattern)",
            ctxp["in_loop"], ctxp["total"],
            ctx.db.query(f"""SELECT u.record_id, u.repo_id, u.file_path, u.line
                             {_base_where()} AND u.context_json LIKE '%"in_loop": true%'
                             LIMIT 5"""))
        add("no_error_handling", "SDK calls with no exception handling at all",
            ctxp["total"] - ctxp["error_handled"] - ctxp["broad_except"], ctxp["total"], [])

    # 3. rarely used symbols
    used = ctx.db.query(f"""
        SELECT u.symbol, COUNT(DISTINCT u.repo_id) AS repos {_base_where()}
        AND u.symbol IS NOT NULL AND u.symbol_kind != 'import_only'
        GROUP BY u.symbol
    """)
    total_repos = ctx.db.scalar(
        "SELECT COUNT(*) FROM repos WHERE corpus='wild' AND uses_sdk=1") or 0
    # Rare-symbol candidates: require a real foothold (used by more than a couple of
    # repositories) so the list is "a few teams do this odd thing", not a dump of
    # every one-off call in the corpus.
    for row in used:
        if row["repos"] < 3:
            continue
        ex = ctx.db.query(f"""SELECT u.record_id, u.repo_id, u.file_path, u.line
                              {_base_where()} AND u.symbol=? LIMIT 5""", (row["symbol"],))
        add("rare_symbol", f"{row['symbol']} used by only {row['repos']} repositories",
            row["repos"], total_repos, ex)

    # 4. private/internal API usage.
    # Joined against the catalog rather than pattern-matched: in SQL LIKE, "_" is
    # a single-character wildcard, so a naive '%._%' matches essentially everything.
    private = ctx.db.query(f"""
        SELECT u.symbol, COUNT(DISTINCT u.repo_id) AS repos {_base_where()}
        AND u.symbol IN (SELECT public_path FROM symbols
                         WHERE package = ? AND is_private = 1)
        GROUP BY u.symbol
    """, (ctx.cfg.package,))
    for row in private:
        add("private_api_usage",
            f"{row['symbol']} reaches into a private/internal path", row["repos"],
            total_repos, [])

    out.sort(key=lambda r: (-r["support_n"], r["description"]))
    return out


def run_layer_a(ctx: Ctx) -> dict:
    # Computes in_catalog and stale flags that every metric below depends on.
    staleness(ctx)
    metrics = {
        "versions": version_metrics(ctx),
        "coverage": surface_coverage(ctx),
        "arguments": argument_patterns(ctx),
        "co_occurrence": co_occurrence(ctx),
        "context": contextual_patterns(ctx),
    }
    outliers = detect_outliers(ctx)
    ctx.db.execute("DELETE FROM outliers WHERE run_id=?", (ctx.run_id,))
    ctx.db.executemany(
        "INSERT OR REPLACE INTO outliers (outlier_id, run_id, detector, description,"
        " support_n, total_n, share, ci_low, ci_high, examples_json, status)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        [(o["outlier_id"], ctx.run_id, o["detector"], o["description"], o["support_n"],
          o["total_n"], o["share"], o["ci_low"], o["ci_high"], dumps(o["examples"]),
          "unreviewed") for o in outliers])
    ctx.db.commit()
    ctx.count("outliers", len(outliers))
    ctx.count("symbols_used", metrics["coverage"]["used_count"])
    ctx.count("symbols_never_used", len(metrics["coverage"]["never_used"]))
    metrics["outliers"] = outliers
    return metrics
