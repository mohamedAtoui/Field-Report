"""Tiny database layer.

Two backends, one SQL dialect:
  * SQLite (default) - zero setup, keeps re-runs offline.
  * PostgreSQL / Supabase - pass --db postgresql://... or set DATABASE_URL.

Deliberately not an ORM. Every query in this project is plain SQL written with
``?`` placeholders; for Postgres they are rewritten to ``%s`` on the way out.
When something goes wrong you can copy the SQL straight into psql or sqlite3.

Portability rules followed by schema.sql:
  * types are limited to TEXT / INTEGER / REAL
  * timestamps are ISO-8601 TEXT (sortable, portable)
  * structured values are JSON encoded into TEXT
  * no autoincrement - every id is content-derived or explicit
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any, Iterable, Sequence

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

_PLACEHOLDER = re.compile(r"\?")


class Db:
    """Thin wrapper over sqlite3 / psycopg with a shared query interface."""

    def __init__(self, url: str):
        self.url = url
        self.is_postgres = url.startswith(("postgres://", "postgresql://"))
        if self.is_postgres:
            try:
                import psycopg
            except ImportError as exc:  # pragma: no cover - depends on extras
                raise SystemExit(
                    "Postgres/Supabase support needs the extra: pip install 'sdkintel[postgres]'"
                ) from exc
            self.conn = psycopg.connect(url)
        else:
            path = url[len("sqlite:///"):] if url.startswith("sqlite:///") else url
            Path(path).parent.mkdir(parents=True, exist_ok=True)
            self.conn = sqlite3.connect(path, timeout=60)
            self.conn.row_factory = sqlite3.Row
            # WAL keeps parallel readers happy while one writer commits batches.
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA foreign_keys=ON")

    # -- core -------------------------------------------------------------
    def _sql(self, sql: str) -> str:
        if not self.is_postgres:
            return sql
        return _PLACEHOLDER.sub("%s", sql)

    def execute(self, sql: str, params: Sequence[Any] = ()) -> None:
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), tuple(params))
        cur.close()

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]) -> int:
        rows = [tuple(r) for r in rows]
        if not rows:
            return 0
        cur = self.conn.cursor()
        cur.executemany(self._sql(sql), rows)
        cur.close()
        return len(rows)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[dict]:
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), tuple(params))
        cols = [d[0] for d in cur.description] if cur.description else []
        out = [dict(zip(cols, row)) for row in cur.fetchall()]
        cur.close()
        return out

    def one(self, sql: str, params: Sequence[Any] = ()) -> dict | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: Sequence[Any] = ()) -> Any:
        row = self.one(sql, params)
        return None if row is None else next(iter(row.values()))

    def commit(self) -> None:
        self.conn.commit()

    def close(self) -> None:
        self.conn.commit()
        self.conn.close()

    # -- schema -----------------------------------------------------------
    def init_schema(self) -> None:
        sql = SCHEMA_PATH.read_text()
        cur = self.conn.cursor()
        for statement in [s.strip() for s in sql.split(";\n") if s.strip()]:
            cur.execute(statement)
        cur.close()
        self.conn.commit()


def open_db(url: str | None = None) -> Db:
    url = url or os.environ.get("DATABASE_URL") or "sqlite:///out/sdkintel.sqlite"
    db = Db(url)
    db.init_schema()
    return db


def dumps(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=str)


def loads(value: Any) -> Any:
    if value in (None, ""):
        return None
    if isinstance(value, (dict, list)):
        return value
    return json.loads(value)
