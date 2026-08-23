"""Stage 6 - the report.

One Markdown file. Every number here comes from the database and can be checked
with a SQL query; nothing is estimated.

The design decision worth knowing about is the argument table. An earlier
version only flagged arguments that crossed a threshold - "documented but passed
by under 25% of calls". That reads as objective and is not: it silently decides
which divergences matter. On the example corpus it flagged a debug logger nobody
passes, and said nothing about a security option that 20 of 34 calls omit,
because 41% adoption is not "rare".

Docs-as-yardstick genuinely cannot tell those two apart - it knows what the
documentation shows, not what is dangerous. So the report gives the whole
adoption table for every documented argument and lets a reader who knows the
library judge severity. Deciding that for them, on a threshold, would be the
tool pretending to a judgement it has not earned.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from ..core import ui
from .compare import MIN_REPOS, buckets, gather
from ..core.store import Store

STAGE = "report"


def _argument_table(store: Store, symbol: str) -> list[dict]:
    """Every argument the docs show, and how often real code passes it."""
    def counts(source: str) -> tuple[int, dict]:
        rows = store.query(
            "SELECT args FROM usage WHERE source=? AND symbol=? AND resolved='certain'",
            (source, symbol))
        seen: dict[str, int] = {}
        for row in rows:
            try:
                names = {a["name"] for a in json.loads(row["args"] or "[]")
                         if a.get("name")}
            except (ValueError, TypeError):
                continue
            for name in names:
                seen[name] = seen.get(name, 0) + 1
        return len(rows), seen

    doc_calls, doc_args = counts("docs")
    wild_calls, wild_args = counts("wild")
    table = []
    for name in sorted(set(doc_args) | set(wild_args)):
        table.append({
            "arg": name,
            "docs": doc_args.get(name, 0), "doc_calls": doc_calls,
            "wild": wild_args.get(name, 0), "wild_calls": wild_calls,
        })
    return sorted(table, key=lambda r: -r["wild"])


def build(store: Store, package: str, out_path: Path) -> Path:
    data = gather(store)
    result = buckets(data)

    wild_calls = store.count(
        "SELECT COUNT(*) FROM usage WHERE source='wild' AND resolved='certain'")
    unknown = store.count(
        "SELECT COUNT(*) FROM usage WHERE source='wild' AND resolved='unknown'")
    doc_calls = store.count(
        "SELECT COUNT(*) FROM usage WHERE source='docs' AND resolved='certain'")
    repos_total = store.count("SELECT COUNT(*) FROM repos")
    repos_using = store.count("SELECT COUNT(*) FROM repos WHERE imports_it=1")
    agent = store.count(
        "SELECT COUNT(*) FROM usage WHERE source='wild' AND author='agent'")
    problems = store.query(
        "SELECT stage, kind, COUNT(*) n FROM problems GROUP BY stage, kind"
        " ORDER BY n DESC")

    lines: list[str] = []
    add = lines.append
    add(f"# How `{package}` is used")
    add("")
    add(f"_Generated {dt.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %Z')}_")
    add("")
    add(f"Across **{repos_using} repositories** that genuinely import it, out of "
        f"{repos_total} that declare a dependency on it.")
    add("")
    add("| | |")
    add("|---|---:|")
    add(f"| Call sites found | {wild_calls} |")
    add(f"| Unresolved (never counted) | {unknown} |")
    add(f"| Documented calls, from the library's own examples | {doc_calls} |")
    add(f"| Carrying an AI-agent commit marker | {agent} |")
    add("")

    add("## Where real usage and the documentation disagree")
    add("")
    if not result["differs"]:
        add("_No argument-level divergences met the threshold._")
    for item in result["differs"]:
        add(f"### `{item['symbol']}`")
        add("")
        add(f"{item['repos']} repositories, {item['calls']} calls.")
        add("")
        for div in item["divergences"]:
            add(f"- **{div['arg']}** — {div['kind']} "
                f"({div['used']} of {div['of']} calls)")
        add("")
        table = _argument_table(store, item["symbol"])
        if table:
            add("Every argument, documented and real:")
            add("")
            add("| argument | in docs | in real code |")
            add("|---|---:|---:|")
            for row in table:
                docs_cell = f"{row['docs']}/{row['doc_calls']}" if row["doc_calls"] else "—"
                pct = round(100 * row["wild"] / row["wild_calls"]) if row["wild_calls"] else 0
                add(f"| `{row['arg']}` | {docs_cell} | {row['wild']}/{row['wild_calls']}"
                    f" ({pct}%) |")
            add("")
            add("> Read this table rather than only the flags above. The tool knows "
                "what the documentation shows, not which options are important — "
                "an omitted security option and an omitted debug flag look identical "
                "to it.")
            add("")

    add("## Used, but no example shows it")
    add("")
    shown = [i for i in result["undocumented"] if i["repos"] >= MIN_REPOS]
    if not shown:
        add("_Nothing used by more than a couple of repositories is undocumented._")
    else:
        add("| symbol | repositories | calls |")
        add("|---|---:|---:|")
        for item in shown[:25]:
            add(f"| `{item['symbol']}` | {item['repos']} | {item['calls']} |")
    add("")

    add("## Documented, never used")
    add("")
    add(f"{len(result['unused'])} documented symbols appear in no repository in this "
        "corpus. Read this as a candidate list, not a conclusion: a generated SDK "
        "documents its entire surface, and a small corpus will not exercise all of "
        "it.")
    add("")
    if result["unused"]:
        add("| symbol | doc mentions |")
        add("|---|---:|")
        for item in result["unused"][:20]:
            add(f"| `{item['symbol']}` | {item['doc_mentions']} |")
        add("")

    add("## What this cannot tell you")
    add("")
    add(f"- **{unknown} call sites could not be resolved** and are excluded from every "
        "number above. A receiver that cannot be traced back to the library is never "
        "credited to it.")
    add("- **The yardstick is the library's own examples.** If they are thin, or a "
        "pattern in them is missed, the undocumented list gets longer and this is "
        "indistinguishable from the library genuinely lacking documentation.")
    add("- **Severity is not measured.** An argument passed by half of callers may be "
        "a security control or a formatting preference; nothing here can tell.")
    add("- **Agent authorship is a lower bound.** It counts explicit commit markers "
        "only, and most agent-written code carries none. The other side is reported "
        "as unmarked, never as human.")
    add("- Notebooks are not parsed in this version.")
    add("")
    if problems:
        add("### Problems during the run")
        add("")
        add("| stage | kind | count |")
        add("|---|---|---:|")
        for row in problems:
            add(f"| {row['stage']} | {row['kind']} | {row['n']} |")
        add("")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines))
    return out_path


def run(store: Store, package: str) -> None:
    ui.header(STAGE, package)
    wild = store.count(
        "SELECT COUNT(*) FROM usage WHERE source='wild' AND resolved='certain'")
    if not wild:
        ui.nothing_found("usage recorded", "run: usage read")
        return
    path = build(store, package, Path("out") / f"report-{package}.md")
    ui.row("written", path.stat().st_size // 1024, "KB")
    ui.done(f"→ {path}")
