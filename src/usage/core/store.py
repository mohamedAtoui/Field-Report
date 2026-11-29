"""The store: one SQLite file, plain SQL, no ORM.

Every query in this project can be pasted straight into `sqlite3 out/usage.db`.
Each stage owns one table and overwrites its own rows, so "which stage produced
this row" is never ambiguous and re-running a stage is always safe.

The `problems` table is the reason a bad run is diagnosable: a repo that fails
to clone never kills the run, it lands here and shows up in the stage summary
and in `usage problems`.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS repos (
  repo          TEXT PRIMARY KEY,      -- owner/name
  stars         INTEGER,
  found_by      TEXT NOT NULL,         -- ecosystems | dependents_page | list
  -- filled by fetch
  clone_status  TEXT,                  -- cloned | failed | too_big
  commit_sha    TEXT,                  -- the snapshot everything else refers to
  imports_it    INTEGER,               -- genuinely imports the library, not just declares it
  vendored      INTEGER                -- ships a copy of the library itself
);

CREATE TABLE IF NOT EXISTS dependencies (
  repo TEXT PRIMARY KEY,
  version TEXT,
  evidence TEXT
);
CREATE TABLE IF NOT EXISTS run_metadata (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS files (
  repo        TEXT NOT NULL,
  path        TEXT NOT NULL,
  parsed      INTEGER,
  parse_error TEXT,
  PRIMARY KEY (repo, path)
);

-- One row per call site. `source` separates real-world usage from the library's
-- own documented examples: both are extracted by the same code into the same
-- shape, which is what lets `compare` be a diff rather than a judgement call.
CREATE TABLE IF NOT EXISTS usage (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  source      TEXT NOT NULL,           -- wild | docs
  repo        TEXT,
  path        TEXT,
  line        INTEGER,
  symbol      TEXT,                    -- e.g. some_sdk.Client.users.get
  kind        TEXT,                    -- constructor | method | function | attribute
  resolved    TEXT NOT NULL,           -- certain | unknown   (unknown is never counted)
  how         TEXT,                    -- import | assignment | annotation | attribute | ...
  args        TEXT,                    -- JSON: [{name, value?}]
  shape       TEXT,                    -- JSON: {is_async, in_loop, in_try, retry}
  commit_sha  TEXT,                    -- the commit that introduced this line
  authored_at TEXT,
  author      TEXT                     -- agent | unmarked | unknown
);
CREATE INDEX IF NOT EXISTS usage_symbol ON usage (symbol);
CREATE INDEX IF NOT EXISTS usage_source ON usage (source);

CREATE TABLE IF NOT EXISTS problems (
  stage   TEXT NOT NULL,
  subject TEXT NOT NULL,               -- the repo, file or url that failed
  kind    TEXT NOT NULL,
  detail  TEXT
);
CREATE INDEX IF NOT EXISTS problems_stage ON problems (stage, kind);
"""


class Store:
    def __init__(self, path: str | Path = "out/usage.db"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.path, timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.db.commit()

    def execute(self, sql: str, params=()):
        return self.db.execute(sql, params)

    def executemany(self, sql: str, rows) -> int:
        rows = list(rows)
        if rows:
            self.db.executemany(sql, rows)
        return len(rows)

    def query(self, sql: str, params=()) -> list[sqlite3.Row]:
        return self.db.execute(sql, params).fetchall()

    def one(self, sql: str, params=()):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def count(self, sql: str, params=()) -> int:
        return self.db.execute(sql, params).fetchone()[0] or 0

    def problem(self, stage: str, subject: str, kind: str, detail: str = "") -> None:
        """Record a per-item failure instead of raising. One repo failing must
        never end a run, but it must never vanish either."""
        self.db.execute(
            "INSERT INTO problems (stage, subject, kind, detail) VALUES (?,?,?,?)",
            (stage, subject, kind, detail[:500]),
        )

    def set_metadata(self, key: str, value: str | None) -> None:
        self.execute("INSERT OR REPLACE INTO run_metadata (key,value) VALUES (?,?)", (key, value))

    def metadata(self, key: str) -> str | None:
        row = self.one("SELECT value FROM run_metadata WHERE key=?", (key,))
        return row["value"] if row else None

    def clear_problems(self, stage: str) -> None:
        self.db.execute("DELETE FROM problems WHERE stage=?", (stage,))

    def commit(self) -> None:
        self.db.commit()

    def close(self) -> None:
        self.db.commit()
        self.db.close()
