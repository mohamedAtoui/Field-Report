"""Stage 1 - which repositories depend on this package.

Three sources, and **all of them run**. The results are unioned rather than
stopping at the first source that answers, because a source can succeed and
still be badly incomplete: GitHub's dependents page returned 59 repositories for
a package whose real corpus was 178, which looked exactly like success. Whatever
each source contributed is printed, failures included, so a thin corpus is
visible instead of silent.
"""
from __future__ import annotations

import re
from pathlib import Path

import httpx

from ..core import ui
from ..core.config import Config
from ..core.store import Store

ECOSYSTEMS = "https://repos.ecosyste.ms/api/v1/usage/{registry}/{package}/dependent_repositories"
DEPENDENTS = "https://github.com/{repo}/network/dependents"

_ROW = re.compile(r'<a[^>]+data-hovercard-type="repository"[^>]+href="/([^/"]+)/([^/"]+)"')
_NEXT = re.compile(r'dependents_after=([A-Za-z0-9%._-]+)')

STAGE = "find"


def _add(store: Store, repo: str, found_by: str, stars=None) -> bool:
    owner, _, name = repo.partition("/")
    if not owner or not name:
        return False
    if store.one("SELECT 1 FROM repos WHERE repo=?", (repo,)):
        return False
    store.execute(
        "INSERT INTO repos (repo, stars, found_by, clone_status) VALUES (?,?,?,'pending')",
        (repo, stars, found_by))
    return True


def from_ecosystems(cfg: Config, store: Store) -> tuple[int, str]:
    url = ECOSYSTEMS.format(registry=cfg.registry, package=cfg.package)
    added, page = 0, 1
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        while page <= 20:
            try:
                r = client.get(url, params={"per_page": 100, "page": page})
            except Exception as exc:
                return added, f"unreachable: {type(exc).__name__}"
            if r.status_code != 200:
                return added, f"HTTP {r.status_code}"
            rows = r.json()
            if not rows:
                break
            for row in rows:
                if row.get("fork") or row.get("archived"):
                    continue
                if _add(store, row.get("full_name", ""), "ecosystems",
                        row.get("stargazers_count")):
                    added += 1
            page += 1
    return added, ""


def from_dependents_page(source_repo: str, store: Store) -> tuple[int, str]:
    """GitHub's own dependents list. Server-rendered HTML, so it can break when
    GitHub changes its markup - which is why a zero here is reported, not
    silently absorbed."""
    if not source_repo:
        return 0, "library's own repo unknown"
    url = DEPENDENTS.format(repo=source_repo)
    added, cursor, pages = 0, None, 0
    with httpx.Client(timeout=30, follow_redirects=True) as client:
        while pages < 40:
            params = {"dependent_type": "REPOSITORY"}
            if cursor:
                params["dependents_after"] = cursor
            try:
                r = client.get(url, params=params)
            except Exception as exc:
                return added, f"unreachable: {type(exc).__name__}"
            if r.status_code != 200:
                return added, f"HTTP {r.status_code}"
            found = _ROW.findall(r.text)
            for owner, name in found:
                if _add(store, f"{owner}/{name}", "dependents_page"):
                    added += 1
            pages += 1
            nxt = _NEXT.search(r.text)
            if not found or not nxt:
                break
            cursor = nxt.group(1)
    return added, ""


def from_list(cfg: Config, store: Store) -> tuple[int, str]:
    if not cfg.repo_list_file:
        return 0, "none configured"
    path = Path(cfg.repo_list_file)
    if not path.exists():
        return 0, f"{path} not found"
    added = 0
    for line in path.read_text().splitlines():
        line = line.split("#")[0].strip()
        if line and _add(store, line.split()[0], "list"):
            added += 1
    return added, ""


def library_repo(cfg: Config) -> str:
    """Where the library itself lives. Config first, then registry metadata -
    never a per-package table, so a new library needs no code change."""
    if cfg.source_repo:
        return cfg.source_repo
    try:
        with httpx.Client(timeout=20, follow_redirects=True) as client:
            data = client.get(f"https://pypi.org/pypi/{cfg.package}/json").json()
    except Exception:
        return ""
    urls = (data.get("info") or {}).get("project_urls") or {}
    for value in urls.values():
        m = re.search(r"github\.com/([^/]+)/([^/#?]+)", value or "")
        if m:
            return f"{m.group(1)}/{m.group(2).removesuffix('.git')}"
    return ""


def run(cfg: Config, store: Store) -> None:
    store.clear_problems(STAGE)
    before = store.count("SELECT COUNT(*) FROM repos")
    ui.header(STAGE, f"{cfg.package} ({cfg.registry})")

    results = [
        ("ecosyste.ms", *from_ecosystems(cfg, store)),
        ("dependents page", *from_dependents_page(library_repo(cfg), store)),
        ("checked-in list", *from_list(cfg, store)),
    ]
    for name, added, why in results:
        ui.row(name, added, why)
        if why:
            store.problem(STAGE, name, "source_failed", why)

    # The library's own repositories are the library, not usage of it.
    excluded = 0
    for org in cfg.owner_orgs:
        excluded += store.execute(
            "DELETE FROM repos WHERE lower(repo) LIKE ?", (f"{org.lower()}/%",)).rowcount
    store.commit()

    total = store.count("SELECT COUNT(*) FROM repos")
    ui.rule()
    if excluded:
        ui.row("excluded", excluded, "the library's own repos")
    ui.row("repos", total, f"{total - before} new" if before else "")

    if total == 0:
        ui.nothing_found(
            "repositories found",
            "every source came back empty. Check the package name, or point\n"
            "    repo_list_file at a checked-in list to work offline.")
        return
    ui.next_step("usage fetch", "out/usage.db")
