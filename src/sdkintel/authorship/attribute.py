"""Stage 4 - who wrote this: an agent, a human, or (usually) unknown?

Deliberately conservative. Only three kinds of deterministic evidence can move a
commit out of ``unknown``:

  1. an explicit agent marker in the commit message (trailer / generated-by line)
  2. a known agent bot identity as author or committer
  3. a date gate - a commit predating coding agents cannot have been written by one

No stylometry, no "this looks AI-written", no soft scoring. Published detectors
misclassify concise human code, and a false accusation is the one error this
product cannot afford. Everything else stays ``unknown``, and unknown is
reported as its own band rather than folded into "human".
"""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from ..pipeline import Ctx
from ..retrieval.gitio import Repo
from ..store.db import dumps

FINGERPRINTS = Path(__file__).with_name("fingerprints.yaml")


class Fingerprints:
    def __init__(self, path: Path = FINGERPRINTS):
        data = yaml.safe_load(path.read_text())
        self.version = str(data.get("version"))
        self.trailers = [(t["tool"], re.compile(t["pattern"], re.I | re.M))
                         for t in data.get("trailers", [])]
        self.bots = [(b["tool"], re.compile(b["match"], re.I))
                     for b in data.get("bot_identities", [])]
        self.not_agents = [re.compile(p, re.I) for p in data.get("not_agents", [])]
        self.agent_era = data.get("date_gates", {}).get("agent_era_start", "2023-01-01")
        self.repo_artifacts = data.get("repo_artifacts", [])

    def classify(self, commit: dict) -> tuple[str, str | None, list[dict]]:
        """-> (label, tool, evidence). label in marked_agent|likely_human|unknown."""
        identity = " ".join(filter(None, [
            commit.get("author_name"), commit.get("author_email"),
            commit.get("committer_name"), commit.get("committer_email")]))

        for pattern in self.not_agents:
            if pattern.search(identity):
                return "unknown", None, [
                    {"signal": "non_ai_bot", "matched": pattern.pattern}]

        evidence = []
        tool = None
        for name, pattern in self.bots:
            m = pattern.search(identity)
            if m:
                tool = name
                evidence.append({"signal": "bot_identity", "matched": m.group(0)[:120]})
                break
        message = commit.get("message") or ""
        for name, pattern in self.trailers:
            m = pattern.search(message)
            if m:
                tool = tool or name
                evidence.append({"signal": "trailer", "matched": m.group(0)[:120]})
                break

        if evidence:
            # Sanity check: an agent marker on a pre-agent-era commit is a
            # copied template or a joke, not evidence.
            authored = (commit.get("authored_at") or "")[:10]
            if authored and authored < self.agent_era:
                return "unknown", None, [
                    {"signal": "marker_before_agent_era", "matched": authored}]
            return "marked_agent", tool, evidence

        authored = (commit.get("authored_at") or "")[:10]
        if authored and authored < self.agent_era:
            return "likely_human", None, [
                {"signal": "date_gate", "matched": f"authored {authored}"}]
        return "unknown", None, []


def attribute(ctx: Ctx) -> None:
    fp = Fingerprints()
    ctx.count("fingerprints_version", 0)
    repos = ctx.db.query(
        "SELECT repo_id FROM repos WHERE clone_status='cloned' AND uses_sdk=1")
    rows = []
    for row in repos:
        repo_id = row["repo_id"]
        path = ctx.repo_dir(repo_id)
        if not path.exists():
            continue
        try:
            commits = Repo(path).commit_log(limit=4000)
        except Exception as exc:
            ctx.issue(repo_id, "commit_log_failed", str(exc)[:300])
            continue
        for commit in commits:
            label, tool, evidence = fp.classify(commit)
            ctx.count(f"label:{label}")
            rows.append((repo_id, commit["sha"], commit["authored_at"],
                         commit["author_name"], commit["author_email"],
                         commit["committer_name"], label, tool,
                         dumps(evidence), fp.version))
        if len(rows) > 5000:
            ctx.db.executemany(
                "INSERT OR REPLACE INTO commits (repo_id, commit_sha, authored_at,"
                " author_name, author_email, committer_name, label, tool,"
                " evidence_json, fingerprints_version) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
            ctx.db.commit()
            rows = []
    if rows:
        ctx.db.executemany(
            "INSERT OR REPLACE INTO commits (repo_id, commit_sha, authored_at,"
            " author_name, author_email, committer_name, label, tool,"
            " evidence_json, fingerprints_version) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    ctx.db.commit()

    # Propagate commit labels to the usage records via their blame commit.
    ctx.db.execute("""
        UPDATE usage_records SET authorship = COALESCE((
            SELECT c.label FROM commits c
            WHERE c.repo_id = usage_records.repo_id
              AND c.commit_sha = usage_records.commit_sha), 'unknown')
    """)
    ctx.db.execute("""
        UPDATE usage_records SET authorship_tool = (
            SELECT c.tool FROM commits c
            WHERE c.repo_id = usage_records.repo_id
              AND c.commit_sha = usage_records.commit_sha)
    """)
    ctx.db.commit()
    for label in ("marked_agent", "likely_human", "unknown"):
        ctx.count(f"records:{label}", ctx.db.scalar(
            "SELECT COUNT(*) FROM usage_records WHERE authorship=?", (label,)) or 0)
