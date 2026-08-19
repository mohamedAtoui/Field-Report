"""Stage 3b - the dimensions every metric can be sliced by.

Almost everything here is derived from the clone rather than from an API: commit
counts, contributors, activity dates, tests, CI, containerisation, frameworks,
co-dependencies, and how long the SDK has been present. That keeps the stage
free of rate limits and works for any git host.

Version resolution deserves its own note, because it is the main source of
false accusations in the whole system. A repo declaring ``clerk-backend-api>=2``
with no lockfile could be running anything from 2.0 to 7.0, and a rule gated on
"version >= 5" must not fire on it. So:

    lockfile pin  >  exact manifest pin  >  range

and anything that stays a range is marked ``indeterminate`` and excluded from
version-conditioned findings rather than guessed.
"""
from __future__ import annotations

import datetime as dt
import json
import re

from packaging.version import InvalidVersion, Version

from ..pipeline import Ctx
from ..retrieval.gitio import Repo

FRAMEWORKS = {
    "django": "django", "flask": "flask", "fastapi": "fastapi", "starlette": "starlette",
    "aiohttp": "aiohttp", "tornado": "tornado", "sanic": "sanic", "quart": "quart",
    "streamlit": "streamlit", "gradio": "gradio", "celery": "celery", "litestar": "litestar",
    "chalice": "chalice", "pyramid": "pyramid", "bottle": "bottle",
}
TEST_MARKERS = ("pytest", "unittest", "tox.ini", "conftest.py")
CI_PATHS = (".github/workflows", ".gitlab-ci.yml", ".circleci", "azure-pipelines.yml",
            "Jenkinsfile", ".travis.yml")
CONTAINER_PATHS = ("Dockerfile", "docker-compose.yml", "docker-compose.yaml",
                   "fly.toml", "Procfile", "kubernetes", "k8s", "helm", "vercel.json",
                   "render.yaml", "railway.json")
LIB_MARKERS = ("setup.py", "setup.cfg", "pyproject.toml")

_REQ_LINE = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*([<>=!~^]{1,2}\s*[0-9][^\s;#]*)?", re.M)


def _norm(name: str) -> str:
    return name.lower().replace("_", "-").strip()


def parse_requirements(text: str) -> dict[str, str | None]:
    out = {}
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line or line.startswith("-"):
            continue
        m = _REQ_LINE.match(line)
        if m:
            out[_norm(m.group(1))] = (m.group(2) or "").replace(" ", "") or None
    return out


# TOML keys that are project metadata, not dependencies. Without this list a
# regex-based read of pyproject.toml reports "name" and "description" as if they
# were popular packages.
_TOML_METADATA = {
    "name", "version", "description", "readme", "license", "requires-python",
    "authors", "maintainers", "keywords", "classifiers", "homepage", "repository",
    "documentation", "packages", "include", "exclude", "build-backend", "requires",
    "python", "urls", "scripts", "dynamic", "dependencies", "optional-dependencies",
}


def parse_pyproject(text: str) -> dict[str, str | None]:
    """Dependencies from PEP 621 and poetry sections, without a toml dependency.

    Only the [project.dependencies] / [tool.poetry.dependencies] regions are read;
    scanning the whole file picks up metadata keys as if they were packages.
    """
    out: dict[str, str | None] = {}
    regions = re.findall(
        r"(?:^|\n)\s*(?:dependencies\s*=\s*\[|\[[^\]]*dependencies[^\]]*\])(.*?)"
        r"(?=\n\s*\[|\Z)", text, re.S)
    for region in regions or [text]:
        for m in re.finditer(r'"([A-Za-z0-9._-]+)\s*([<>=!~][^"]*)?"', region):
            name = _norm(m.group(1))
            if name in _TOML_METADATA or name.replace(".", "").isdigit():
                continue
            out.setdefault(name, (m.group(2) or "").replace(" ", "") or None)
        for m in re.finditer(r'^\s*([A-Za-z0-9._-]+)\s*=\s*"([^"]+)"', region, re.M):
            name = _norm(m.group(1))
            if name in _TOML_METADATA:
                continue
            out.setdefault(name, m.group(2))
    return out


def _exact_from_spec(spec: str | None) -> tuple[str | None, str]:
    """(version, resolution) from a specifier string."""
    if not spec:
        return None, "indeterminate"
    spec = spec.strip()
    m = re.match(r"^==\s*([0-9][^,;\s]*)$", spec)
    if m and "*" not in m.group(1):
        return m.group(1), "exact"
    return None, "range"


def _lock_version(text: str, package: str) -> str | None:
    """Pinned version from poetry.lock / uv.lock / Pipfile.lock / requirements lock."""
    pat = re.compile(
        rf'name\s*=\s*"{re.escape(package)}"[^\[]*?version\s*=\s*"([^"]+)"', re.S | re.I)
    m = pat.search(text)
    if m:
        return m.group(1)
    m = re.search(rf'"{re.escape(package)}"\s*:\s*{{[^}}]*"version"\s*:\s*"==?([^"]+)"',
                  text, re.S | re.I)
    if m:
        return m.group(1)
    m = re.search(rf"^{re.escape(package)}==([0-9][^\s;#]*)", text, re.M | re.I)
    return m.group(1) if m else None


def _days(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    try:
        da = dt.datetime.fromisoformat(a.replace("Z", "+00:00"))
        db = dt.datetime.fromisoformat(b.replace("Z", "+00:00"))
        return abs((db - da).days)
    except ValueError:
        return None


def profile_repo(ctx: Ctx, repo_id: str, releases: list[dict]) -> None:
    path = ctx.repo_dir(repo_id)
    if not path.exists():
        return
    repo = Repo(path)
    snapshot = ctx.db.scalar("SELECT snapshot_sha FROM repos WHERE repo_id=?", (repo_id,))
    paths = [r["path"] for r in ctx.db.query(
        "SELECT path FROM files WHERE repo_id=?", (repo_id,))]
    pathset = set(paths)

    has_ci = any(p.startswith(CI_PATHS) or p.split("/")[0] in CI_PATHS for p in paths)
    has_container = any(
        p.split("/")[-1] in CONTAINER_PATHS or p.split("/")[0] in CONTAINER_PATHS
        for p in paths)
    has_tests = any(ctx.db.query(
        "SELECT 1 FROM files WHERE repo_id=? AND path_class='test' LIMIT 1", (repo_id,)))
    is_library = any(p in LIB_MARKERS for p in paths)

    # dependencies + version resolution
    deps: dict[str, str | None] = {}
    lock_version = None
    package = _norm(ctx.cfg.package)
    for p in paths:
        base = p.split("/")[-1]
        if base in ("requirements.txt", "requirements-dev.txt", "Pipfile"):
            deps.update(parse_requirements(repo.read(p, snapshot or "HEAD") or ""))
        elif base == "pyproject.toml":
            deps.update(parse_pyproject(repo.read(p, snapshot or "HEAD") or ""))
        elif base in ("poetry.lock", "uv.lock", "Pipfile.lock"):
            lock_version = lock_version or _lock_version(
                repo.read(p, snapshot or "HEAD") or "", package)
    spec = deps.get(package)
    if lock_version:
        version, resolution, source = lock_version, "exact", "lockfile"
    else:
        version, resolution = _exact_from_spec(spec)
        source = "manifest" if spec else "unknown"
        if version is None and spec is None:
            resolution = "indeterminate"

    releases_behind = version_age = None
    if version:
        ordinals = {r["version"]: r["ordinal"] for r in releases}
        dates = {r["version"]: r["released_at"] for r in releases}
        if version in ordinals:
            releases_behind = max(ordinals.values()) - ordinals[version]
            version_age = _days(dates.get(version), dt.datetime.now(dt.timezone.utc).isoformat())

    # activity, contributors, SDK integration history
    try:
        created = repo.first_commit_at()
        pushed = repo.last_commit_at()
        contributors = repo.contributors()
        commits_total = repo.count_commits()
        year_ago = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=365)).date().isoformat()
        commits_year = repo.count_commits(since=year_ago)
    except Exception as exc:
        ctx.issue(repo_id, "history_unavailable", str(exc)[:200])
        created = pushed = None
        contributors = commits_total = commits_year = 0

    sdk_dates = ctx.db.query(
        "SELECT MIN(first_commit_at) a, MAX(last_commit_at) b FROM files"
        " WHERE repo_id=? AND sdk_touching=1", (repo_id,))
    sdk_first = sdk_dates[0]["a"] if sdk_dates else None
    sdk_last = sdk_dates[0]["b"] if sdk_dates else None
    churn = ctx.db.scalar(
        "SELECT COUNT(DISTINCT commit_sha) FROM usage_records WHERE repo_id=?", (repo_id,)) or 0

    # runtime style from the extracted records
    async_n = ctx.db.scalar(
        "SELECT COUNT(*) FROM usage_records WHERE repo_id=? AND context_json LIKE '%\"is_async\": true%'",
        (repo_id,)) or 0
    total_n = ctx.db.scalar(
        "SELECT COUNT(*) FROM usage_records WHERE repo_id=?", (repo_id,)) or 0
    runtime = "unknown"
    if total_n:
        runtime = "async" if async_n == total_n else ("sync" if async_n == 0 else "mixed")

    frameworks = sorted({v for k, v in FRAMEWORKS.items() if k in deps})
    co_deps = sorted(k for k in deps if k != package)[:60]
    agent_artifacts = sorted({p for p in pathset if p in (
        "CLAUDE.md", "AGENTS.md", ".cursorrules", ".windsurfrules", ".clinerules",
        "GEMINI.md", ".github/copilot-instructions.md", ".aider.conf.yml")})

    stars = ctx.db.scalar("SELECT stars FROM repos WHERE repo_id=?", (repo_id,)) or 0
    tier = seriousness_tier(stars, contributors, commits_year, has_tests, has_ci,
                            has_container)
    owner = repo_id.split("/")[1]
    maintained = 1 if (commits_year or 0) > 0 else 0

    ctx.db.execute("""
        UPDATE repos SET created_at=?, pushed_at=?, contributor_count=?, commits_last_year=?,
          commits_total=?, has_tests=?, has_ci=?, has_container=?, is_library=?,
          seriousness_tier=?, owner_type=?, frameworks_json=?, runtime_style=?,
          co_deps_json=?, sdk_version_spec=?, sdk_version=?, version_resolution=?,
          version_source=?, releases_behind=?, version_age_days=?, sdk_first_seen_at=?,
          sdk_last_touched_at=?, sdk_days_present=?, sdk_churn_commits=?, sdk_maintained=?,
          agent_artifacts_json=? WHERE repo_id=?
    """, (created, pushed, contributors, commits_year, commits_total, int(has_tests),
          int(has_ci), int(has_container), int(is_library), tier, "unknown",
          json.dumps(frameworks), runtime, json.dumps(co_deps), spec, version, resolution,
          source, releases_behind, version_age, sdk_first,
          sdk_last, _days(sdk_first, pushed), churn, maintained,
          json.dumps(agent_artifacts), repo_id))

    # every usage record inherits its repo's version context
    ctx.db.execute(
        "UPDATE usage_records SET sdk_version=?, version_resolution=? WHERE repo_id=?",
        (version, resolution, repo_id))
    ctx.count(f"version_resolution:{resolution}")
    ctx.count(f"tier:{tier}")


def seriousness_tier(stars, contributors, commits_year, has_tests, has_ci,
                     has_container) -> str:
    """Deliberately simple and transparent: the report prints these thresholds."""
    score = 0
    score += 2 if stars >= 100 else (1 if stars >= 10 else 0)
    score += 2 if contributors >= 5 else (1 if contributors >= 2 else 0)
    score += 1 if (commits_year or 0) >= 12 else 0
    score += 1 if has_tests else 0
    score += 1 if has_ci else 0
    score += 1 if has_container else 0
    if score >= 6:
        return "T3_production"
    if score >= 4:
        return "T2_active"
    if score >= 2:
        return "T1_hobby"
    return "T0_experiment"


def profile_all(ctx: Ctx) -> None:
    releases = ctx.db.query(
        "SELECT version, released_at, ordinal FROM releases WHERE package=?",
        (ctx.cfg.package,))
    repos = ctx.db.query("SELECT repo_id FROM repos WHERE clone_status='cloned'")
    for i, row in enumerate(repos, 1):
        try:
            profile_repo(ctx, row["repo_id"], releases)
            ctx.count("profiled")
        except Exception as exc:
            ctx.issue(row["repo_id"], "profile_failed", str(exc)[:400])
        if i % 25 == 0:
            ctx.db.commit()
    ctx.db.commit()
