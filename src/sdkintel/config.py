"""Run configuration: what SDK, which repos, what limits."""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

SCHEMA_VERSION = "1"


@dataclass
class Config:
    package: str = "clerk-backend-api"
    registry: str = "pypi"
    language: str = "python"
    # import names the package provides; auto-detected from the wheel if empty
    import_names: list[str] = field(default_factory=list)
    # repo selection ------------------------------------------------------
    selection: str = "auto"                    # auto | list | org
    repo_list: list[str] = field(default_factory=list)
    org: str | None = None
    max_repos: int | None = None
    # official examples corpus (goal 3: real usage vs documented usage)
    examples_repos: list[str] = field(default_factory=list)
    # the SDK owner's own repos, excluded from the wild corpus
    owner_orgs: list[str] = field(default_factory=list)
    # filters -------------------------------------------------------------
    include_forks: bool = False
    include_archived: bool = False
    min_stars: int = 0
    abandoned_after_days: int = 1095           # no push in 3 years => abandoned
    # limits --------------------------------------------------------------
    max_repo_mb: int = 400
    max_file_kb: int = 2048
    clone_workers: int = 8
    # behaviour -----------------------------------------------------------
    frozen: bool = False                       # reuse pinned snapshots, no network

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        data = json.loads(Path(path).read_text())
        known = {f for f in cls.__dataclass_fields__}
        unknown = set(data) - known
        if unknown:
            raise SystemExit(f"unknown config keys: {sorted(unknown)}")
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)
