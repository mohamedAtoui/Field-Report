"""Catalog stage - build the per-version symbol table.

Cataloguing every release of a large generated SDK would store millions of
near-identical rows, so we catalogue the versions that actually matter:

  * the latest release (the coverage baseline)
  * the first release of each major (where surfaces really change)
  * every version a repository in the corpus actually pins

Symbol lifetimes (introduced_in / removed_in / deprecated_in) are then computed
by diffing consecutive catalogued versions. That is what lets the analysis say
"this call did not exist at the version this repo pins" without a rule.
"""
from __future__ import annotations

from packaging.version import InvalidVersion, Version

from ..http import Http
from ..pipeline import Ctx
from .catalog import (download_and_unpack, import_names, list_releases, surface_of)


def _parse(v: str):
    try:
        return Version(v)
    except InvalidVersion:
        return None


def choose_versions(releases, pinned: set[str], limit: int = 14) -> list:
    """Latest + first-of-major + versions in real use, oldest first."""
    keep, seen_majors = {}, {}
    parsed = [(r, _parse(r.version)) for r in releases]
    valid = [(r, v) for r, v in parsed if v and not v.is_prerelease]
    for r, v in valid:
        seen_majors.setdefault(v.major, r)
    for r in seen_majors.values():
        keep[r.version] = r
    if valid:
        keep[valid[-1][0].version] = valid[-1][0]
    for r, v in valid:
        if r.version in pinned:
            keep[r.version] = r
    out = sorted(keep.values(), key=lambda r: r.ordinal)
    if len(out) > limit:                      # keep newest, they matter most
        out = out[-limit:]
    return out


def build_catalog(ctx: Ctx) -> list[str]:
    """Returns the SDK's import names (needed by every later stage)."""
    http = Http(ctx.cache_dir, ctx.cfg.frozen)
    package = ctx.cfg.package
    releases = list_releases(package, http)
    if not releases:
        ctx.issue(package, "registry_unreachable", "no releases from PyPI")
        return ctx.cfg.import_names or [package.replace("-", "_")]
    ctx.count("releases_total", len(releases))

    ctx.db.executemany(
        "INSERT OR REPLACE INTO releases (package, version, released_at, yanked, ordinal)"
        " VALUES (?,?,?,?,?)",
        [(package, r.version, r.released_at, int(r.yanked), r.ordinal) for r in releases])
    ctx.db.commit()

    pinned = {row["sdk_version"] for row in ctx.db.query(
        "SELECT DISTINCT sdk_version FROM repos WHERE sdk_version IS NOT NULL")
        if row["sdk_version"]}
    chosen = choose_versions(releases, pinned)
    ctx.count("versions_catalogued", len(chosen))

    ctx.db.execute("DELETE FROM catalog_honesty WHERE package=?", (package,))
    names = list(ctx.cfg.import_names)
    per_version: dict[str, dict] = {}
    for release in chosen:
        unpacked = download_and_unpack(release, package, ctx.cache_dir, http)
        if not unpacked:
            ctx.issue(f"{package}=={release.version}", "wheel_unavailable", "")
            continue
        if not names:
            names = import_names(unpacked)
        if not names:
            ctx.issue(f"{package}=={release.version}", "no_import_name", "")
            continue
        rows, notes = surface_of(unpacked, names[0], names[0])
        if not rows:
            ctx.issue(f"{package}=={release.version}", "surface_extraction_failed", "")
            continue
        per_version[release.version] = {r["public_path"]: r for r in rows}
        for note in notes:
            ctx.db.execute(
                "INSERT INTO catalog_honesty (package, version, note_kind, detail)"
                " VALUES (?,?,?,?)", (package, release.version, "static_limit", note))
        ctx.count("symbols_seen", len(rows))
        ctx.debug(f"{release.version}: {len(rows)} symbols")

    if not per_version:
        ctx.issue(package, "catalog_empty", "no version could be catalogued")
        return names or [package.replace("-", "_")]

    # Symbol lifetimes across the catalogued versions.
    ordered = [r.version for r in chosen if r.version in per_version]
    lifetimes: dict[str, dict] = {}
    for version in ordered:
        for path, row in per_version[version].items():
            entry = lifetimes.setdefault(path, {
                "row": row, "introduced_in": version, "last_seen": version,
                "deprecated_in": None})
            entry["last_seen"] = version
            entry["row"] = row
            if row["deprecated"] and not entry["deprecated_in"]:
                entry["deprecated_in"] = version
    newest = ordered[-1]
    out_rows = []
    for path, entry in lifetimes.items():
        row = entry["row"]
        removed_in = None
        if entry["last_seen"] != newest:
            idx = ordered.index(entry["last_seen"])
            removed_in = ordered[idx + 1] if idx + 1 < len(ordered) else None
        out_rows.append((
            package, path, row["canonical_path"], row["kind"],
            int(bool(row["is_private"])), int(bool(row["is_type_only"])),
            row["params"], entry["introduced_in"], removed_in, entry["deprecated_in"]))

    # Record which versions were actually catalogued. Symbol lifetimes are only
    # meaningful relative to these; for a version we never opened we simply do
    # not know whether a symbol existed, and must not claim otherwise.
    ctx.db.execute("UPDATE releases SET surface_hash=NULL WHERE package=?", (package,))
    for version in ordered:
        ctx.db.execute(
            "UPDATE releases SET surface_hash=? WHERE package=? AND version=?",
            ("catalogued", package, version))

    ctx.db.execute("DELETE FROM symbols WHERE package=?", (package,))
    ctx.db.executemany(
        "INSERT INTO symbols (package, public_path, canonical_path, kind, is_private,"
        " is_type_only, params_json, introduced_in, removed_in, deprecated_in)"
        " VALUES (?,?,?,?,?,?,?,?,?,?)", out_rows)
    ctx.db.commit()
    ctx.count("symbols_stored", len(out_rows))
    ctx.count("symbols_removed_at_some_point", sum(1 for r in out_rows if r[8]))
    ctx.count("symbols_deprecated", sum(1 for r in out_rows if r[9]))
    ctx.count("import_names", 0)
    ctx.log(f"import names: {names}")
    return names
