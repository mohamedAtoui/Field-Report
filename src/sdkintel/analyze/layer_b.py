"""Layer B - the rule-pack layer. The only place SDK-specific knowledge lives.

A pack is a YAML file. Rules are declarative predicates over the normalised
usage records: they never see source code and never re-parse, which is what
keeps them language-neutral and makes rule iteration instant (no network, no
parsing - just SQL over records that are already stored).

Adding an SDK means adding a pack. Nothing in this module knows what Clerk,
Stripe or anything else means.

Three protections against false accusations are enforced here, not left to the
pack author:
  * version conditioning - a rule gated on versions only fires when the repo's
    version is exactly resolved, or when the rule holds across the repo's whole
    allowed range
  * unresolved receivers and stale usage are excluded
  * the validation gate - a rule that fires on the SDK's own official examples
    is rejected, unless it explicitly declares a waiver with a reason
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import yaml
from packaging.specifiers import InvalidSpecifier, SpecifierSet
from packaging.version import InvalidVersion, Version

from ..pipeline import Ctx
from ..store.db import dumps

SEVERITIES = ("info", "advisory", "defect", "dangerous")


class RuleError(Exception):
    pass


def load_pack(path: Path) -> dict:
    pack = yaml.safe_load(Path(path).read_text())
    if pack.get("schema") != "rulepack/v1":
        raise RuleError(f"{path}: unsupported schema {pack.get('schema')!r}")
    for rule in pack.get("rules", []):
        for field in ("id", "title", "severity", "match", "finding"):
            if field not in rule:
                raise RuleError(f"{path}: rule {rule.get('id')} missing '{field}'")
        if rule["severity"] not in SEVERITIES:
            raise RuleError(f"{path}: rule {rule['id']} bad severity")
        if not rule["finding"].get("evidence"):
            raise RuleError(
                f"{path}: rule {rule['id']} has no evidence - every finding must be "
                "traceable to a source of truth")
    return pack


# ---------------------------------------------------------------- predicates
def _field(record: dict, path: str):
    """Read a dotted field from the record. Only the closed vocabulary is visible."""
    args = json.loads(record.get("args_json") or "[]")
    context = json.loads(record.get("context_json") or "{}")
    if path.startswith("call.kwargs."):
        name = path.split(".", 2)[2]
        for arg in args:
            if arg.get("name") == name:
                return arg.get("literal_value", "__present__")
        return None
    if path == "call.symbol":
        return record.get("symbol")
    if path == "call.args_count":
        return len(args)
    if path == "call.positional_count":
        return len([a for a in args if a.get("name") is None])
    if path.startswith("context."):
        return context.get(path.split(".", 1)[1])
    if path.startswith("record."):
        return record.get(path.split(".", 1)[1])
    raise RuleError(f"unknown predicate field: {path}")


def _has_kwarg(record: dict, name: str) -> bool:
    args = json.loads(record.get("args_json") or "[]")
    return any(a.get("name") == name for a in args)


def _test(record: dict, node: dict) -> bool:
    if "all" in node:
        return all(_test(record, n) for n in node["all"])
    if "any" in node:
        return any(_test(record, n) for n in node["any"])
    if "not" in node:
        return not _test(record, node["not"])

    field, op = node.get("field"), node.get("op")
    if not field or not op:
        raise RuleError(f"malformed predicate: {node}")
    if op == "exists":
        if field.startswith("call.kwargs."):
            return _has_kwarg(record, field.split(".", 2)[2])
        return _field(record, field) is not None
    if op == "absent":
        if field.startswith("call.kwargs."):
            return not _has_kwarg(record, field.split(".", 2)[2])
        return _field(record, field) is None

    value = _field(record, field)
    want = node.get("value")
    if op == "eq":
        return value == want
    if op == "ne":
        return value != want
    if op == "in":
        return value in (want or [])
    if op == "matches":
        return value is not None and re.search(str(want), str(value)) is not None
    if op == "gt":
        return isinstance(value, (int, float)) and value > want
    if op == "lt":
        return isinstance(value, (int, float)) and value < want
    raise RuleError(f"unknown operator: {op}")


# ---------------------------------------------------------------- gating
def _version_applies(rule: dict, record: dict, all_versions: list[str]) -> bool:
    """Version conditioning, erring towards not firing.

    Fires when the repo's version is exactly known and matches, or when the
    rule's condition holds for EVERY version the repo's declared range allows.
    An unresolvable version never produces a finding.
    """
    spec_text = (rule.get("applies") or {}).get("sdk_versions")
    if not spec_text:
        return True
    try:
        spec = SpecifierSet(spec_text)
    except InvalidSpecifier:
        raise RuleError(f"rule {rule['id']}: bad version specifier {spec_text!r}")
    version, resolution = record.get("sdk_version"), record.get("version_resolution")
    if resolution == "exact" and version:
        try:
            return Version(version) in spec
        except InvalidVersion:
            return False
    if resolution == "range" and record.get("sdk_version_spec"):
        try:
            declared = SpecifierSet(record["sdk_version_spec"])
        except InvalidSpecifier:
            return False
        allowed = [v for v in all_versions if _safe_in(v, declared)]
        return bool(allowed) and all(_safe_in(v, spec) for v in allowed)
    return False


def _safe_in(version: str, spec: SpecifierSet) -> bool:
    try:
        return Version(version) in spec
    except InvalidVersion:
        return False


def _scope_applies(rule: dict, record: dict) -> bool:
    applies = rule.get("applies") or {}
    symbols = applies.get("symbols")
    if symbols:
        symbol = record.get("symbol") or ""
        if not any(symbol == s or symbol.endswith("." + s) for s in symbols):
            return False
    classes = applies.get("path_class")
    if classes and record.get("path_class") not in classes:
        return False
    return True


def evaluate(ctx: Ctx, pack: dict, corpus: str = "wild") -> list[dict]:
    """Run one pack over the stored records. Returns findings."""
    all_versions = [r["version"] for r in ctx.db.query(
        "SELECT version FROM releases WHERE package=? ORDER BY ordinal",
        (ctx.cfg.package,))]
    records = ctx.db.query("""
        SELECT u.*, r.sdk_version_spec, r.seriousness_tier
        FROM usage_records u JOIN repos r ON r.repo_id = u.repo_id
        WHERE r.corpus = ? AND (r.vendors_sdk IS NULL OR r.vendors_sdk = 0)
          AND u.resolution_confidence = 'certain'
          AND (u.stale IS NULL OR u.stale = 0)
    """, (corpus,))

    findings = []
    for rule in pack.get("rules", []):
        if rule.get("status") == "draft":
            continue
        hits = []
        for record in records:
            try:
                if not _scope_applies(rule, record):
                    continue
                if not _version_applies(rule, record, all_versions):
                    continue
                if _test(record, rule["match"]):
                    hits.append(record)
            except RuleError as exc:
                ctx.issue(rule["id"], "rule_error", str(exc))
                hits = []
                break
        if hits:
            findings.append({"rule": rule, "hits": hits})
    return findings


def validate_pack(ctx: Ctx, pack: dict) -> list[str]:
    """A rule that fires on the SDK's own examples is rejected.

    Exception: rules about absent hardening (no timeout, no retry tuning). Sample
    code legitimately omits those, so such a rule must declare a waiver with a
    reason and restrict itself to executed paths - otherwise the gate would
    systematically kill the very findings a DX lead most wants.
    """
    problems = []
    have_examples = ctx.db.scalar(
        "SELECT COUNT(*) FROM repos WHERE corpus='official_examples' AND uses_sdk=1") or 0
    if not have_examples:
        return ["no official example corpus available - validation gate not enforced"]
    for finding in evaluate(ctx, pack, corpus="official_examples"):
        rule = finding["rule"]
        validation = rule.get("validation") or {}
        if validation.get("gate") == "waived":
            if not validation.get("reason"):
                problems.append(f"{rule['id']}: waiver without a reason")
            elif (rule.get("applies") or {}).get("path_class") != ["executed"]:
                problems.append(f"{rule['id']}: waived rules must target executed paths only")
            elif rule["severity"] not in ("info", "advisory"):
                problems.append(f"{rule['id']}: waived rules must not exceed 'advisory'")
            continue
        problems.append(
            f"{rule['id']}: fires on the SDK's own examples ({len(finding['hits'])} times)"
            " - either the rule is wrong, or the SDK's documentation is")
    return problems


def run_layer_b(ctx: Ctx, pack_path: Path | None) -> list[dict]:
    if not pack_path:
        return []
    pack = load_pack(pack_path)
    problems = validate_pack(ctx, pack)
    rejected = set()
    for problem in problems:
        ctx.issue(pack.get("pack", {}).get("sdk", "pack"), "validation", problem)
        ctx.log(f"validation: {problem}")
        if ": fires on the SDK's own examples" in problem:
            rejected.add(problem.split(":")[0])

    findings = evaluate(ctx, pack)
    rows, occ_rows = [], []
    for entry in findings:
        rule = entry["rule"]
        if rule["id"] in rejected:
            ctx.count("rules_rejected_by_gate")
            continue
        hits = entry["hits"]
        repos = {h["repo_id"] for h in hits}
        finding_id = f"{ctx.run_id}:{rule['id']}"
        rows.append((
            finding_id, ctx.run_id, "B", rule["id"], rule["severity"],
            rule.get("confidence", "medium"), rule["title"],
            rule["finding"]["message"], rule["finding"].get("suggested_owner_action"),
            dumps(rule["finding"].get("evidence", [])),
            dumps(rule.get("provenance", {})), len(hits), len(repos)))
        for hit in hits:
            occ_rows.append((finding_id, hit["record_id"], hit["repo_id"],
                             hit["file_path"], hit["line"], hit["sdk_version"],
                             hit["authorship"], hit["path_class"]))
        ctx.count(f"rule:{rule['id']}", len(hits))
    ctx.db.execute("DELETE FROM findings WHERE run_id=?", (ctx.run_id,))
    ctx.db.executemany(
        "INSERT INTO findings (finding_id, run_id, layer, rule_id, severity, confidence,"
        " title, message, owner_action, evidence_json, provenance_json, occurrences,"
        " repos_affected) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    ctx.db.executemany(
        "INSERT INTO finding_occurrences (finding_id, record_id, repo_id, file_path,"
        " line, sdk_version, authorship, path_class) VALUES (?,?,?,?,?,?,?,?)", occ_rows)
    ctx.db.commit()
    ctx.count("findings", len(rows))
    return rows
