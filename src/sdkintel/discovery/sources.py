"""Stage 1 - find candidate repositories.

Three selection modes, all producing the same rows in ``repos``:

  auto  - enumerate dependents of the package. Two channels are tried in order:
          1. ecosyste.ms  (full dependent-repo list API, server-side filters)
          2. GitHub's dependents page (server-rendered HTML, cursor paginated)
          If both are unreachable the stage says so loudly and falls back to
          ``seeds/<package>.txt`` if one exists - a checked-in repo list keeps
          the pipeline runnable in restricted networks.
  list  - explicit repositories from the config.
  org   - every repository in a GitHub organisation.

Nothing here decides whether the SDK is *really* used: that is confirmed in
stage 2 against actual source, because a manifest entry proves nothing.
"""
from __future__ import annotations

import re
from pathlib import Path

from ..pipeline import Ctx

ECOSYSTEMS = "https://repos.ecosyste.ms/api/v1/usage/{registry}/{package}/dependent_repositories"
DEPENDENTS_URL = "https://github.com/{repo}/network/dependents"

_REPO_ROW = re.compile(
    r'data-repository-hovercards-enabled>\s*<a[^>]*href="/([^/"]+)/([^/"]+)"[^>]*>.*?'
    r'(?:<span class="color-fg-muted text-bold pl-3">(\d+)</span>)?',
    re.S,
)
_SIMPLE_ROW = re.compile(r'<a[^>]+data-hovercard-type="repository"[^>]+href="/([^/"]+)/([^/"]+)"')
_NEXT_CURSOR = re.compile(r'dependents_after=([A-Za-z0-9%._-]+)')


def _add(ctx: Ctx, full_name: str, via: str, stars=None, fork=None, archived=None,
         corpus: str = "wild") -> bool:
    owner, _, name = full_name.partition("/")
    if not owner or not name:
        return False
    repo_id = f"github.com/{owner}/{name}"
    if ctx.db.scalar("SELECT 1 FROM repos WHERE repo_id=?", (repo_id,)):
        return False
    ctx.db.execute(
        "INSERT INTO repos (repo_id, host, owner, name, discovered_via, stars,"
        " is_fork, is_archived, clone_status, corpus) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (repo_id, "github.com", owner, name, via, stars,
         int(bool(fork)) if fork is not None else None,
         int(bool(archived)) if archived is not None else None,
         "pending", corpus),
    )
    return True


def from_ecosystems(ctx: Ctx) -> int:
    """Primary auto-discovery channel. Returns number of repos added."""
    from ..http import Http

    http = Http(ctx.cache_dir, ctx.cfg.frozen)
    url = ECOSYSTEMS.format(registry=ctx.cfg.registry, package=ctx.cfg.package)
    added, page = 0, 1
    while True:
        data = http.get_json(url, {"per_page": 100, "page": page})
        if data is None:
            if page == 1:
                ctx.issue(url, "source_unreachable", "ecosyste.ms did not answer")
                return 0
            break
        if not data:
            break
        for row in data:
            if not ctx.cfg.include_forks and row.get("fork"):
                ctx.count("filtered:fork")
                continue
            if not ctx.cfg.include_archived and row.get("archived"):
                ctx.count("filtered:archived")
                continue
            if (row.get("stargazers_count") or 0) < ctx.cfg.min_stars:
                ctx.count("filtered:min_stars")
                continue
            if _add(ctx, row.get("full_name", ""), "ecosystems",
                    row.get("stargazers_count"), row.get("fork"), row.get("archived")):
                added += 1
        page += 1
        if page > 200:
            break
    return added


def from_dependents_page(ctx: Ctx, source_repo: str) -> int:
    """Backstop channel: GitHub's own dependents page. Polite and low volume."""
    from ..http import Http

    http = Http(ctx.cache_dir, ctx.cfg.frozen)
    url = DEPENDENTS_URL.format(repo=source_repo)
    added, cursor, pages = 0, None, 0
    while pages < 60:
        params = {"dependent_type": "REPOSITORY"}
        if cursor:
            params["dependents_after"] = cursor
        res = http.get(url, params)
        if not res or res.get("status") != 200:
            if pages == 0:
                ctx.issue(url, "source_unreachable",
                          f"dependents page status={res.get('status') if res else 'none'}")
            break
        html = res["text"]
        found = _SIMPLE_ROW.findall(html)
        for owner, name in found:
            if _add(ctx, f"{owner}/{name}", "dependents_page"):
                added += 1
        pages += 1
        nxt = _NEXT_CURSOR.search(html)
        if not nxt or not found:
            break
        cursor = nxt.group(1)
    return added


def from_seed_file(ctx: Ctx) -> int:
    """Checked-in repo list; used when live discovery channels are blocked."""
    seed = Path("seeds") / f"{ctx.cfg.package}.txt"
    if not seed.exists():
        return 0
    added = 0
    for line in seed.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        stars = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else None
        if _add(ctx, parts[0], "seed_file", stars):
            added += 1
    return added


def from_org(ctx: Ctx, org: str) -> int:
    from ..http import Http

    http = Http(ctx.cache_dir, ctx.cfg.frozen)
    added, page = 0, 1
    while True:
        data = http.get_json(f"https://api.github.com/orgs/{org}/repos",
                             {"per_page": 100, "page": page, "type": "sources"})
        if not data:
            break
        for row in data:
            if _add(ctx, row.get("full_name", ""), "org",
                    row.get("stargazers_count"), row.get("fork"), row.get("archived")):
                added += 1
        page += 1
        if page > 20:
            break
    return added


def discover(ctx: Ctx) -> None:
    cfg = ctx.cfg
    added = 0
    if cfg.selection == "list":
        for full in cfg.repo_list:
            if _add(ctx, full, "explicit_list"):
                added += 1
    elif cfg.selection == "org":
        added = from_org(ctx, cfg.org or "")
    else:
        added = from_ecosystems(ctx)
        ctx.count("from_ecosystems", added)
        if added == 0:
            ctx.log("ecosyste.ms yielded nothing; trying GitHub dependents page")
            n = from_dependents_page(ctx, _sdk_repo(cfg.package))
            ctx.count("from_dependents_page", n)
            added += n
        if added == 0:
            n = from_seed_file(ctx)
            ctx.count("from_seed_file", n)
            if n:
                ctx.log(f"live discovery unavailable; using checked-in seed list ({n} repos)")
            added += n

    # The SDK owner's own repositories are not "the wild".
    owner_orgs = {o.lower() for o in cfg.owner_orgs}
    if owner_orgs:
        removed = 0
        for row in ctx.db.query("SELECT repo_id, owner FROM repos WHERE corpus='wild'"):
            if row["owner"].lower() in owner_orgs:
                ctx.db.execute("DELETE FROM repos WHERE repo_id=?", (row["repo_id"],))
                removed += 1
        ctx.count("removed:sdk_owner_repos", removed)

    # Official examples are analysed too, but kept in their own corpus so they
    # can be compared against the wild (goal 3) and used to validate rules.
    for full in cfg.examples_repos:
        _add(ctx, full, "examples", corpus="official_examples")

    if cfg.max_repos:
        keep = [r["repo_id"] for r in ctx.db.query(
            "SELECT repo_id FROM repos WHERE corpus='wild'"
            " ORDER BY COALESCE(stars,0) DESC, repo_id LIMIT ?", (cfg.max_repos,))]
        if keep:
            placeholders = ",".join("?" for _ in keep)
            ctx.db.execute(
                f"DELETE FROM repos WHERE corpus='wild' AND repo_id NOT IN ({placeholders})",
                keep)

    ctx.db.commit()
    ctx.count("repos_wild", ctx.db.scalar("SELECT COUNT(*) FROM repos WHERE corpus='wild'"))
    ctx.count("repos_examples",
              ctx.db.scalar("SELECT COUNT(*) FROM repos WHERE corpus='official_examples'"))


def _sdk_repo(package: str) -> str:
    """Best-effort map from package name to its source repo (for the dependents page)."""
    from ..http import Http
    import json as _json

    known = {"clerk-backend-api": "clerk/clerk-sdk-python"}
    if package in known:
        return known[package]
    http = Http(Path("cache"))
    data = http.get_json(f"https://pypi.org/pypi/{package}/json")
    urls = ((data or {}).get("info", {}) or {}).get("project_urls") or {}
    for value in urls.values():
        m = re.search(r"github\.com/([^/]+)/([^/#?]+)", value or "")
        if m:
            return f"{m.group(1)}/{m.group(2).removesuffix('.git')}"
    return ""
