"""Pipeline plumbing shared by every stage.

The whole point of this module is debuggability:

  * every stage runs inside ``stage()``, which writes a stage_runs row
    (status, duration, counts) whether it succeeds or blows up;
  * every per-item problem goes to ``ctx.issue(...)`` instead of a traceback,
    so one repo failing never kills a run and is still visible afterwards;
  * ``sdkintel status`` reads those two tables back.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path

from .config import Config
from .store.db import Db, dumps

STAGES = [
    "discover",
    "retrieve",
    "catalog",
    "parse",
    "profile",
    "attribute",
    "analyze",
    "report",
]


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class Ctx:
    """Everything a stage needs: config, db, run id, cache dir, logging."""

    cfg: Config
    db: Db
    run_id: str
    cache_dir: Path
    out_dir: Path
    verbose: bool = False
    counts: dict = field(default_factory=dict)
    _stage: str = "-"

    # -- logging ----------------------------------------------------------
    def log(self, msg: str) -> None:
        print(f"[{self._stage}] {msg}", flush=True)

    def debug(self, msg: str) -> None:
        if self.verbose:
            print(f"[{self._stage}]   {msg}", flush=True)

    def count(self, key: str, n: int = 1) -> None:
        self.counts[key] = self.counts.get(key, 0) + n

    def issue(self, subject: str, kind: str, detail: str = "") -> None:
        """Record a per-item problem. Never raises, always visible later."""
        self.count(f"issue:{kind}")
        self.db.execute(
            "INSERT INTO issues (run_id, stage, subject, kind, detail, created_at)"
            " VALUES (?,?,?,?,?,?)",
            (self.run_id, self._stage, subject, kind, detail[:2000], now()),
        )
        self.debug(f"issue {kind} on {subject}: {detail[:160]}")

    # -- paths ------------------------------------------------------------
    def repo_dir(self, repo_id: str) -> Path:
        return self.cache_dir / "repos" / f"{repo_id}.git"


@contextlib.contextmanager
def stage(ctx: Ctx, name: str):
    """Run one stage, recording start/end/counts/errors no matter what."""
    started = now()
    prev, ctx._stage = ctx._stage, name
    ctx.counts = {}
    ctx.db.execute(
        "INSERT INTO stage_runs (run_id, stage, started_at, status) VALUES (?,?,?,?)",
        (ctx.run_id, name, started, "running"),
    )
    ctx.db.commit()
    t0 = dt.datetime.now()
    try:
        yield ctx
    except Exception as exc:  # stage-level failure: record, then re-raise
        ctx.db.execute(
            "UPDATE stage_runs SET status=?, finished_at=?, counts_json=?, error=?"
            " WHERE run_id=? AND stage=? AND started_at=?",
            ("failed", now(), dumps(ctx.counts), traceback.format_exc()[-4000:],
             ctx.run_id, name, started),
        )
        ctx.db.commit()
        print(f"[{name}] FAILED: {exc}", file=sys.stderr, flush=True)
        raise
    else:
        secs = (dt.datetime.now() - t0).total_seconds()
        ctx.counts["seconds"] = round(secs, 1)
        ctx.db.execute(
            "UPDATE stage_runs SET status=?, finished_at=?, counts_json=?"
            " WHERE run_id=? AND stage=? AND started_at=?",
            ("ok", now(), dumps(ctx.counts), ctx.run_id, name, started),
        )
        ctx.db.commit()
        summary = "  ".join(f"{k}={v}" for k, v in sorted(ctx.counts.items()))
        print(f"[{name}] done in {secs:.1f}s  {summary}", flush=True)
    finally:
        ctx._stage = prev
