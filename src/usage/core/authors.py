"""Who wrote a line - as far as commit metadata can honestly say.

Only hard evidence counts: an explicit agent trailer in the commit message, or a
known agent bot identity. No stylometry, no "this looks generated". A false
accusation is the one error this tool cannot afford, so everything else is
`unmarked`, which means exactly "no marker found" and not "a human wrote it".

Most agent-written code carries no marker, and stripping markers is more common
in professional repositories, so the agent count is a **lower bound**. The report
says so rather than implying a measurement of AI authorship.
"""

from __future__ import annotations

import re
from pathlib import Path

import yaml

MARKERS = Path(__file__).parent.parent / "data" / "agent-markers.yaml"


class Markers:
    def __init__(self, path: Path = MARKERS):
        data = yaml.safe_load(path.read_text()) if path.exists() else {}
        self.version = str(data.get("version", "none"))
        self.trailers = [
            (t["tool"], re.compile(t["pattern"], re.I | re.M)) for t in data.get("trailers", [])
        ]
        self.identities = [
            (i["tool"], re.compile(i["pattern"], re.I)) for i in data.get("identities", [])
        ]
        self.not_agents = [re.compile(p, re.I) for p in data.get("not_agents", [])]

    def classify(self, commit: dict) -> tuple[str, str | None]:
        """-> ("agent" | "unmarked", tool). Never returns "human"."""
        identity = " ".join(
            filter(
                None,
                [
                    commit.get("author_name"),
                    commit.get("author_email"),
                    commit.get("committer_name"),
                    commit.get("committer_email"),
                ],
            )
        )

        # Ordinary automation first, or dependabot would dominate the column.
        for pattern in self.not_agents:
            if pattern.search(identity):
                return "unmarked", None

        for tool, pattern in self.identities:
            if pattern.search(identity):
                return "agent", tool
        for tool, pattern in self.trailers:
            if pattern.search(commit.get("message") or ""):
                return "agent", tool
        return "unmarked", None
