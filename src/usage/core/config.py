"""What to point the tool at.

A config is a small JSON file naming one package. That is the only required
input - everything else (which repos, which import names, where the docs live)
is derived at run time. Nothing in this package knows about any specific
library; the shipped example config is data, not code.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Config:
    # The one required input.
    package: str
    registry: str = "pypi"
    package_version: str | None = None
    docs_ref: str | None = None

    # Import names the distribution provides. Left empty on purpose: they are
    # read from the wheel's own metadata, so a project named "some-library"
    # resolves to the module "some_library" without anyone writing that down.
    import_names: list[str] = field(default_factory=list)

    # Where the library itself lives, for its docs and examples. Discovered from
    # registry metadata when omitted.
    source_repo: str | None = None

    # Repos owned by these orgs are the library's own, not usage of it.
    owner_orgs: list[str] = field(default_factory=list)

    # A checked-in repo list, used alongside the live sources rather than only
    # when they fail.
    repo_list_file: str | None = None

    # Limits, so one enormous repository cannot stall a run.
    max_repo_mb: int = 300
    max_repos: int | None = None

    def __post_init__(self):
        if self.package_version and not self.docs_ref:
            raise ValueError("package_version requires an explicit docs_ref")
        if self.docs_ref and self.docs_ref.startswith("-"):
            raise ValueError("docs_ref cannot start with an option prefix")

    @classmethod
    def load(cls, path: str | Path) -> "Config":
        data = json.loads(Path(path).read_text())
        unknown = set(data) - set(cls.__dataclass_fields__)
        if unknown:
            raise SystemExit(
                f"unknown keys in {path}: {sorted(unknown)}\n"
                f"valid keys: {sorted(cls.__dataclass_fields__)}"
            )
        if not data.get("package"):
            raise SystemExit(f"{path} must name a package")
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)
