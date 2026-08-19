"""Layer B exists to make accusations. These tests are about NOT making bad ones."""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from sdkintel.analyze.layer_b import _test, _version_applies, load_pack, RuleError
from pathlib import Path
import pytest


def rec(**kw):
    base = {"symbol": "clerk_backend_api.Clerk.authenticate_request",
            "args_json": "[]", "context_json": "{}", "path_class": "executed",
            "sdk_version": "7.0.0", "version_resolution": "exact",
            "sdk_version_spec": None}
    base.update(kw)
    return base


# ---------------------------------------------------------------- predicates
def test_kwarg_absent_and_exists():
    with_arg = rec(args_json=json.dumps([{"name": "authorized_parties",
                                          "literal_value": None}]))
    without = rec(args_json="[]")
    p_absent = {"field": "call.kwargs.authorized_parties", "op": "absent"}
    assert _test(without, p_absent)
    assert not _test(with_arg, p_absent)


def test_kwarg_matches_value():
    r = rec(args_json=json.dumps([{"name": "bearer_auth", "literal_value": "sk_live_abc"}]))
    assert _test(r, {"field": "call.kwargs.bearer_auth", "op": "matches", "value": "^sk_"})
    r2 = rec(args_json=json.dumps([{"name": "bearer_auth", "literal_value": None}]))
    assert not _test(r2, {"field": "call.kwargs.bearer_auth", "op": "matches", "value": "^sk_"})


def test_context_predicates_and_combinators():
    r = rec(context_json=json.dumps({"in_loop": True, "error_handled": "none"}))
    assert _test(r, {"all": [
        {"field": "context.in_loop", "op": "eq", "value": True},
        {"field": "context.error_handled", "op": "eq", "value": "none"}]})
    assert not _test(r, {"not": {"field": "context.in_loop", "op": "eq", "value": True}})


def test_rules_cannot_read_raw_syntax():
    """language_detail is language-specific; rules must stay language-neutral."""
    with pytest.raises(RuleError):
        _test(rec(), {"field": "language_detail.decorators", "op": "exists"})


# ---------------------------------------------------------------- version gating
VERSIONS = ["1.0.0", "2.0.0", "3.0.0", "5.0.0", "7.0.0"]


def test_exact_version_in_range_fires():
    rule = {"id": "r", "applies": {"sdk_versions": ">=5.0"}}
    assert _version_applies(rule, rec(sdk_version="7.0.0", version_resolution="exact"), VERSIONS)


def test_exact_version_outside_range_does_not_fire():
    rule = {"id": "r", "applies": {"sdk_versions": ">=5.0"}}
    assert not _version_applies(rule, rec(sdk_version="2.0.0", version_resolution="exact"), VERSIONS)


def test_indeterminate_version_never_fires():
    """The single biggest false-accusation risk: a repo whose version is unknown."""
    rule = {"id": "r", "applies": {"sdk_versions": ">=5.0"}}
    r = rec(sdk_version=None, version_resolution="indeterminate")
    assert not _version_applies(rule, r, VERSIONS)


def test_range_fires_only_when_whole_range_qualifies():
    rule = {"id": "r", "applies": {"sdk_versions": ">=5.0"}}
    # declared ">=5.0" -> every allowed version qualifies -> may fire
    spanning_ok = rec(version_resolution="range", sdk_version_spec=">=5.0")
    assert _version_applies(rule, spanning_ok, VERSIONS)
    # declared ">=1.0" -> could be running 1.0, where the rule does not apply
    spanning_bad = rec(version_resolution="range", sdk_version_spec=">=1.0")
    assert not _version_applies(rule, spanning_bad, VERSIONS)


def test_rule_without_version_condition_always_applies():
    assert _version_applies({"id": "r", "applies": {}}, rec(), VERSIONS)


# ---------------------------------------------------------------- pack schema
def test_pack_requires_evidence():
    bad = """
schema: rulepack/v1
pack: {sdk: x, registry: pypi, language: python, version: "1"}
rules:
  - id: no-evidence
    title: t
    severity: defect
    match: {field: call.symbol, op: exists}
    finding: {message: "m"}
"""
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as fh:
        fh.write(bad)
    with pytest.raises(RuleError, match="evidence"):
        load_pack(Path(fh.name))


def test_shipped_clerk_pack_is_valid():
    pack = load_pack(Path(__file__).parent.parent / "rulepacks" / "clerk-python" / "pack.yaml")
    assert pack["pack"]["sdk"] == "clerk-backend-api"
    for rule in pack["rules"]:
        assert rule["finding"]["evidence"][0].get("quote"), \
            f"{rule['id']}: evidence must quote the source, links rot"
        assert rule["finding"]["evidence"][0].get("retrieved_at")
