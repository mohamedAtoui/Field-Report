"""Stage 5 - real usage against the documented way.

Both sides are already in the same table in the same shape, so this is a diff
rather than a judgement call. Four buckets:

  as documented        used, and the docs show it
  differs from docs    used, documented, but called with different arguments
  undocumented         used by real repositories, no example shows it
  unused               documented, nobody has ever called it

Arguments are compared by **name, not value**. Documentation is full of
placeholders - "sk-...", "<YOUR_TOKEN>", "usr_1" - so comparing values would
compare fake data. Which arguments get passed is the real signal.

One caution is built into the output rather than left implicit: a symbol being
absent from the docs is only as trustworthy as the documentation extractor. A
missed binding pattern makes real examples invisible and the undocumented list
too long, which has already happened once. So the report states how much
canonical material was found and the `unused` list is described as a candidate
list, never a conclusion.
"""

from __future__ import annotations

import json

from ..core import ui
from ..core.store import Store

STAGE = "compare"

# Below this many repositories, "everyone does X" is not a claim worth making.
MIN_REPOS = 3

# An argument counts as "the documented way" only if most examples pass it...
DOC_MAJORITY = 0.5
# ...across several independent examples. Generated SDKs ship exactly one
# maximal example per method that passes every optional parameter, so with a
# single example "documented but rarely passed" fires on every argument the
# method has. Measured here: users.create had 1 example and 20+ such "findings".
# One example is a data point, not a recommendation.
MIN_DOC_EXAMPLES = 3


def _args(raw: str | None) -> set[str]:
    """Named arguments in one call. Positional ones carry no name to compare."""
    try:
        return {a["name"] for a in json.loads(raw or "[]") if a.get("name")}
    except (ValueError, TypeError):
        return set()


def gather(store: Store) -> dict:
    target = store.metadata("package_version")
    wild: dict[str, dict] = {}
    for row in store.query(
        "SELECT symbol, repo, args FROM usage"
        " WHERE source='wild' AND resolved='certain' AND symbol IS NOT NULL"
        " AND (? IS NULL OR repo IN (SELECT repo FROM dependencies WHERE version=?))",
        (target, target),
    ):
        entry = wild.setdefault(
            row["symbol"], {"repos": set(), "calls": 0, "args": {}, "arg_calls": 0}
        )
        entry["repos"].add(row["repo"])
        entry["calls"] += 1
        entry["arg_calls"] += 1
        for name in _args(row["args"]):
            entry["args"][name] = entry["args"].get(name, 0) + 1

    docs: dict[str, dict] = {}
    for row in store.query(
        "SELECT symbol, args FROM usage"
        " WHERE source='docs' AND resolved='certain' AND symbol IS NOT NULL"
    ):
        entry = docs.setdefault(row["symbol"], {"calls": 0, "args": {}})
        entry["calls"] += 1
        for name in _args(row["args"]):
            entry["args"][name] = entry["args"].get(name, 0) + 1
    return {"wild": wild, "docs": docs}


def buckets(data: dict) -> dict:
    wild, docs = data["wild"], data["docs"]
    out = {"as_documented": [], "differs": [], "undocumented": [], "unused": []}

    for symbol, use in sorted(wild.items(), key=lambda kv: -len(kv[1]["repos"])):
        repos, calls = len(use["repos"]), use["calls"]
        if symbol not in docs:
            out["undocumented"].append({"symbol": symbol, "repos": repos, "calls": calls})
            continue

        documented = docs[symbol]["args"]
        doc_calls = docs[symbol]["calls"] or 1
        divergences = []
        for name, shown in sorted(documented.items()):
            used = use["args"].get(name, 0)
            share = used / calls if calls else 0
            # The argument has to be something the docs *consistently* show,
            # not merely mention. A generated SDK's reference lists every
            # optional parameter once; flagging each of those as a divergence
            # buries the real ones under dozens of "nobody passes debug_logger".
            if doc_calls >= MIN_DOC_EXAMPLES and shown / doc_calls >= DOC_MAJORITY and share < 0.25:
                divergences.append(
                    {"arg": name, "kind": "documented, rarely passed", "used": used, "of": calls}
                )
        for name, used in sorted(use["args"].items(), key=lambda kv: -kv[1]):
            if name not in documented and used / calls >= 0.25 and repos >= MIN_REPOS:
                divergences.append(
                    {"arg": name, "kind": "passed, never documented", "used": used, "of": calls}
                )

        record = {"symbol": symbol, "repos": repos, "calls": calls, "divergences": divergences}
        (out["differs"] if divergences else out["as_documented"]).append(record)

    for symbol, shown in sorted(docs.items(), key=lambda kv: -kv[1]["calls"]):
        if symbol not in wild:
            out["unused"].append({"symbol": symbol, "doc_mentions": shown["calls"]})
    return out


def run(store: Store) -> dict:
    store.clear_problems(STAGE)
    doc_calls = store.count("SELECT COUNT(*) FROM usage WHERE source='docs' AND resolved='certain'")
    wild_calls = store.count(
        "SELECT COUNT(*) FROM usage WHERE source='wild' AND resolved='certain'"
    )

    ui.header(STAGE, "real usage vs the documented way")
    if not wild_calls:
        ui.nothing_found("real usage recorded", "run: usage read")
        return {}
    if not doc_calls:
        ui.nothing_found(
            "documented usage recorded",
            "run `usage canon` first. Without it there is no yardstick, and\n"
            "    this can only report what is popular - not what is correct.",
        )
        return {}

    result = buckets(gather(store))
    ui.row("as documented", len(result["as_documented"]))
    ui.row(
        "differs from docs",
        len(result["differs"]),
        "different argument usage; correctness not established",
    )
    ui.row("not in captured examples", len(result["undocumented"]), "not a correctness finding")
    ui.row("unused", len(result["unused"]), "documented, never called")
    ui.rule()

    if result["differs"]:
        ui.note("where real code and the docs disagree:")
        for item in result["differs"][:6]:
            ui.note(f"  {item['symbol']}  ({item['repos']} repos)")
            for div in item["divergences"][:3]:
                ui.note(f"      {div['arg']}: {div['kind']}  ({div['used']}/{div['of']} calls)")
    if result["undocumented"]:
        ui.note("")
        ui.note("used but undocumented:")
        for item in result["undocumented"][:6]:
            if item["repos"] >= MIN_REPOS:
                ui.note(f"  {item['symbol']}  ({item['repos']} repos)")

    ui.next_step("usage report")
    return result
