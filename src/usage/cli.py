"""Command line entry point.

One subcommand per stage. Each reads the database, writes the database, prints
what it did, and says what to run next. Nothing chains automatically, so you can
look at the output of one stage before paying for the next.

    usage --config examples/<library>.json find
    usage --config examples/<library>.json fetch
    usage --config examples/<library>.json read
    usage --config examples/<library>.json canon
    usage --config examples/<library>.json compare
    usage --config examples/<library>.json report
    usage problems
"""

from __future__ import annotations

import argparse
import io
import re
import sys
import zipfile
from pathlib import Path

import httpx

from .core import ui
from .core.config import Config
from .core.store import Store


def load_config(path: str | None, required: bool = True) -> Config | None:
    """No config, no run. There is no default library on purpose: guessing one
    would make it the privileged example."""
    if path:
        return Config.load(path)
    if not required:
        return None
    available = (
        sorted(p.name for p in Path("examples").glob("*.json")) if Path("examples").is_dir() else []
    )
    hint = (
        "\n  ".join(f"--config examples/{name}" for name in available)
        if available
        else 'write one: {"package": "<name-on-pypi>"}'
    )
    raise SystemExit(f"no config given, and there is no default library.\n  {hint}")


def import_names(cfg: Config, store: Store) -> list[str]:
    """What the library is called in an `import` statement.

    Taken from the distribution's own metadata rather than guessed from the
    project name, so a dash-separated project resolves to its real module name
    with no per-library knowledge anywhere in this package.
    """
    if cfg.import_names:
        return cfg.import_names
    fallback = [cfg.package.replace("-", "_")]
    try:
        with httpx.Client(timeout=30, follow_redirects=True) as client:
            version_path = f"/{cfg.package_version}" if cfg.package_version else ""
            meta = client.get(f"https://pypi.org/pypi/{cfg.package}{version_path}/json").json()
            candidates = (
                meta.get("urls", [])
                if cfg.package_version
                else [item for release in meta.get("releases", {}).values() for item in release]
            )
            wheels = [item for item in candidates if item.get("filename", "").endswith(".whl")]
            if not wheels:
                return fallback
            newest = sorted(wheels, key=lambda f: f.get("upload_time_iso_8601") or "")[-1]
            blob = client.get(newest["url"]).content
        with zipfile.ZipFile(io.BytesIO(blob)) as zf:
            for name in zf.namelist():
                if name.endswith(".dist-info/top_level.txt"):
                    found = [l.strip() for l in zf.read(name).decode().splitlines() if l.strip()]
                    if found:
                        return found
            # No top_level.txt (common with newer build backends): take the
            # top-level package directories out of the wheel itself.
            tops = {
                n.split("/")[0]
                for n in zf.namelist()
                if "/" in n and not n.split("/")[0].endswith(".dist-info")
            }
            found = sorted(t for t in tops if re.fullmatch(r"[A-Za-z_]\w*", t))
            if found:
                return found
    except Exception as exc:
        store.problem("fetch", cfg.package, "import_names_unknown", str(exc)[:200])
    return fallback


def cmd_problems(store: Store) -> None:
    rows = store.query(
        "SELECT stage, kind, COUNT(*) n FROM problems GROUP BY stage, kind ORDER BY n DESC"
    )
    if not rows:
        ui.done("no problems recorded.")
        return
    ui.header("problems", f"{sum(r['n'] for r in rows)} recorded")
    for row in rows:
        ui.row(f"{row['stage']}/{row['kind']}", row["n"])
    ui.rule()
    for row in store.query("SELECT stage, subject, kind, detail FROM problems LIMIT 25"):
        detail = f" — {row['detail']}" if row["detail"] else ""
        ui.note(f"{row['subject']}  [{row['kind']}]{detail}")
    total = store.count("SELECT COUNT(*) FROM problems")
    if total > 25:
        ui.note(f"... and {total - 25} more (sqlite3 out/usage.db 'SELECT * FROM problems')")
    print()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="usage", description=__doc__)
    parser.add_argument("--config", help="run config JSON (see examples/)")
    parser.add_argument("--db", default="out/usage.db")
    parser.add_argument(
        "command", choices=["find", "fetch", "read", "canon", "compare", "report", "problems"]
    )
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    store = Store(args.db)
    try:
        if args.command == "problems":
            cmd_problems(store)
            return 0
        if args.command == "compare":
            from .steps.compare import run

            run(store)  # needs no config: both sides are already stored
            return 0

        cfg = load_config(args.config)
        if args.command == "find":
            from .steps.find import run

            run(cfg, store)
        elif args.command == "fetch":
            from .steps.fetch import run

            run(cfg, store, import_names(cfg, store))
        elif args.command == "read":
            from .steps.read import run

            run(cfg, store, import_names(cfg, store))
        elif args.command == "canon":
            from .steps.canon import run

            run(cfg, store, import_names(cfg, store))
        elif args.command == "report":
            from .steps.report import run

            run(store, cfg.package)
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
