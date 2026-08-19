"""The two structural promises of this system.

1. Adding an SDK means writing a rule pack - never touching engine code.
2. Adding a language means writing an adapter - nothing downstream changes.

Both are easy to claim and easy to quietly break, so they are tested.
"""
import json, os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from pathlib import Path

from sdkintel.config import Config
from sdkintel.pipeline import Ctx
from sdkintel.store.db import open_db
from sdkintel.analyze.layer_b import run_layer_b


def make_ctx(tmp):
    db = open_db(f"sqlite:///{tmp}/t.sqlite")
    cfg = Config(package="totally-made-up-sdk")
    ctx = Ctx(cfg=cfg, db=db, run_id="t1", cache_dir=Path(tmp), out_dir=Path(tmp))
    db.execute("INSERT INTO runs (run_id, package, registry, language, created_at)"
               " VALUES ('t1','totally-made-up-sdk','pypi','python','now')")
    db.execute("INSERT INTO repos (repo_id, host, owner, name, discovered_via,"
               " clone_status, uses_sdk, corpus, sdk_version, version_resolution)"
               " VALUES ('github.com/a/b','github.com','a','b','test','cloned',1,'wild',"
               " '2.0.0','exact')")
    db.execute("INSERT INTO releases (package, version, ordinal) VALUES"
               " ('totally-made-up-sdk','1.0.0',0)")
    db.execute("INSERT INTO releases (package, version, ordinal) VALUES"
               " ('totally-made-up-sdk','2.0.0',1)")
    return ctx


def add_record(ctx, record_id, symbol, args, context=None, version="2.0.0",
               path_class="executed", stale=0):
    ctx.db.execute(
        "INSERT INTO usage_records (record_id, repo_id, file_path, language,"
        " adapter_version, schema_version, path_class, symbol, symbol_kind,"
        " receiver_resolution, resolution_confidence, line, args_json, context_json,"
        " sdk_version, version_resolution, authorship, stale)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (record_id, "github.com/a/b", "app.py", "python", "x-1", "1", path_class,
         symbol, "method", "assignment", "certain", 10, json.dumps(args),
         json.dumps(context or {}), version, "exact", "unknown", stale))


SYNTHETIC_PACK = """
schema: rulepack/v1
pack:
  sdk: totally-made-up-sdk
  registry: pypi
  language: python
  version: "0.1"
rules:
  - id: made-up.missing-safety-flag
    title: call without the safety flag
    severity: defect
    confidence: high
    status: active
    applies:
      symbols: ["Widget.launch"]
      path_class: [executed]
    match:
      all:
        - {field: call.kwargs.safety, op: absent}
    finding:
      message: "launch() without safety= silently skips validation"
      suggested_owner_action: api_change
      evidence:
        - kind: doc
          url: "https://example.invalid/docs"
          quote: "safety defaults to False for backwards compatibility"
          retrieved_at: "2026-08-19"
"""


def test_new_sdk_needs_only_a_pack():
    """A pack for an SDK the engine has never heard of must work as-is."""
    with tempfile.TemporaryDirectory() as tmp:
        ctx = make_ctx(tmp)
        add_record(ctx, "r1", "totally-made-up-sdk.Widget.launch", [{"name": "power"}])
        add_record(ctx, "r2", "totally-made-up-sdk.Widget.launch",
                   [{"name": "safety", "literal_value": True}])
        ctx.db.commit()
        pack = Path(tmp) / "pack.yaml"
        pack.write_text(SYNTHETIC_PACK)

        findings = run_layer_b(ctx, pack)
        assert len(findings) == 1, "the pack should produce exactly one finding"
        assert findings[0][3] == "made-up.missing-safety-flag"
        assert findings[0][11] == 1, "only the call missing safety= should match"
        occ = ctx.db.query("SELECT record_id FROM finding_occurrences")
        assert [o["record_id"] for o in occ] == ["r1"]
        ctx.db.close()


def test_stale_usage_is_never_reported_as_misuse():
    """Code that cannot run on the pinned version is stale, not misuse."""
    with tempfile.TemporaryDirectory() as tmp:
        ctx = make_ctx(tmp)
        add_record(ctx, "r1", "totally-made-up-sdk.Widget.launch", [{"name": "power"}],
                   stale=1)
        ctx.db.commit()
        pack = Path(tmp) / "pack.yaml"
        pack.write_text(SYNTHETIC_PACK)
        assert run_layer_b(ctx, pack) == []
        ctx.db.close()


def test_unresolved_receivers_are_never_accused():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = make_ctx(tmp)
        add_record(ctx, "r1", "totally-made-up-sdk.Widget.launch", [{"name": "power"}])
        ctx.db.execute("UPDATE usage_records SET resolution_confidence='unknown'")
        ctx.db.commit()
        pack = Path(tmp) / "pack.yaml"
        pack.write_text(SYNTHETIC_PACK)
        assert run_layer_b(ctx, pack) == []
        ctx.db.close()


def test_peripheral_paths_excluded_when_rule_says_executed_only():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = make_ctx(tmp)
        add_record(ctx, "r1", "totally-made-up-sdk.Widget.launch", [{"name": "power"}],
                   path_class="test")
        ctx.db.commit()
        pack = Path(tmp) / "pack.yaml"
        pack.write_text(SYNTHETIC_PACK)
        assert run_layer_b(ctx, pack) == []
        ctx.db.close()


def test_language_adapter_contract_is_stable():
    """A record from a hypothetical second language must satisfy the same schema
    and flow through Layer B untouched - no Python-specific field required."""
    with tempfile.TemporaryDirectory() as tmp:
        ctx = make_ctx(tmp)
        ctx.db.execute(
            "INSERT INTO usage_records (record_id, repo_id, file_path, language,"
            " adapter_version, schema_version, path_class, symbol, symbol_kind,"
            " receiver_resolution, resolution_confidence, line, args_json, context_json,"
            " sdk_version, version_resolution, authorship, stale)"
            " VALUES ('ts1','github.com/a/b','app.ts','typescript','ts-1','1','executed',"
            " 'totally-made-up-sdk.Widget.launch','method','assignment','certain',5,"
            " '[{\"name\": \"power\"}]',"
            " '{\"is_async\": true, \"retry_wrapped\": false, \"error_handled\": \"none\"}',"
            " '2.0.0','exact','unknown',0)")
        ctx.db.commit()
        pack = Path(tmp) / "pack.yaml"
        pack.write_text(SYNTHETIC_PACK)
        findings = run_layer_b(ctx, pack)
        assert len(findings) == 1, "a TypeScript record must match the same rule"
        ctx.db.close()
