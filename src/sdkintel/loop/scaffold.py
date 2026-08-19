"""The feedback loop: a labelled outlier becomes a draft rule.

An SDK owner should never write a rule from a blank page. They review the
strangest patterns found in their own ecosystem, mark which ones are actually
wrong, and this turns each label into a rule skeleton with the scope and the
predicate already filled in from the outlier that produced it.

What is left for the human: the message, the evidence (a link and a quote from
their own docs), and the severity. Those are judgements, and they are exactly
what makes a finding trustworthy.
"""
from __future__ import annotations

import json

from ..pipeline import Ctx
from ..store.db import loads

TEMPLATE = """# Draft rule scaffolded from outlier {outlier_id}
# Pattern: {description}
# Observed: {support_n} of {total_n} usage sites ({share:.1f}%)
#
# TO FINISH THIS RULE:
#   1. write the message: what goes wrong, in the user's terms
#   2. add evidence: a link AND a quote from your docs saying what is correct
#      (quote it - documentation URLs rot)
#   3. set severity and confidence honestly
#   4. run: sdkintel rules validate --pack <this file>
#      the rule is rejected if it fires on your own official examples
  - id: {rule_id}
    title: {title}
    severity: advisory          # info | advisory | defect | dangerous
    confidence: medium          # high | medium | low
    status: draft               # flip to 'active' when finished
    applies:
{applies}
    match:
{match}
    finding:
      message: "TODO: explain what actually goes wrong here"
      suggested_owner_action: docs   # docs | error_message | api_change | sdk_default
      evidence:
        - kind: doc
          url: "TODO"
          quote: "TODO: quote the documentation this contradicts"
          retrieved_at: "TODO"
    provenance:
      origin: outlier
      outlier_id: {outlier_id}
      labeled_by: {labeled_by}
      labeled_at: {labeled_at}
    validation:
      must_not_fire_on: official_examples
"""


def scaffold_rule(ctx: Ctx, outlier_id: str) -> str:
    row = ctx.db.one("SELECT * FROM outliers WHERE outlier_id=?", (outlier_id,))
    if not row:
        return f"# no such outlier: {outlier_id}"
    if row["status"] != "wrong":
        return (f"# outlier {outlier_id} is labelled '{row['status']}'.\n"
                f"# Only outliers labelled 'wrong' become rules:\n"
                f"#   sdkintel outliers label {outlier_id} --label wrong --by you@company")

    examples = loads(row["examples_json"]) or []
    symbol = None
    for ex in examples:
        rec = ctx.db.one("SELECT symbol FROM usage_records WHERE record_id=?",
                         (ex.get("record_id"),))
        if rec and rec["symbol"]:
            symbol = rec["symbol"]
            break

    applies, match = _predicate_for(row, symbol)
    slug = "".join(c if c.isalnum() else "-" for c in row["detector"]).strip("-")
    return TEMPLATE.format(
        outlier_id=outlier_id,
        description=row["description"],
        support_n=row["support_n"], total_n=row["total_n"],
        share=(row["share"] or 0) * 100,
        rule_id=f"{ctx.cfg.package}.{slug}",
        title=row["description"][:90],
        applies=applies, match=match,
        labeled_by=row["labeled_by"] or "unknown",
        labeled_at=row["labeled_at"] or "unknown",
    )


def _predicate_for(row: dict, symbol: str | None) -> tuple[str, str]:
    """Mechanically invert the outlier that was labelled into a matcher."""
    detector = row["detector"]
    applies_lines = ["      path_class: [executed]"]
    if symbol:
        applies_lines.insert(0, f'      symbols: ["{symbol}"]')
    applies_lines.append('      # sdk_versions: ">=1.0"   # add if version-conditioned')

    if detector == "calls_in_loop":
        match = ('      all:\n'
                 '        - {field: context.in_loop, op: eq, value: true}')
    elif detector == "no_error_handling":
        match = ('      all:\n'
                 '        - {field: context.error_handled, op: eq, value: "none"}')
    elif detector == "private_api_usage":
        match = ('      all:\n'
                 '        - {field: call.symbol, op: matches, value: "\\\\._"}')
    elif detector == "rare_argument_value":
        match = ('      all:\n'
                 '        # TODO: name the argument and value this rule is about\n'
                 '        - {field: call.kwargs.TODO, op: eq, value: TODO}')
    else:
        match = ('      all:\n'
                 '        # TODO: express the pattern over the usage record\n'
                 '        - {field: call.symbol, op: exists}')
    return "\n".join(applies_lines), match
