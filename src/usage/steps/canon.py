"""Stage 4 - how the library says it should be used.

The yardstick. Without it, "is this the best way" has nothing to measure
against and the tool can only report what is popular, which is not the same
thing.

Canonical code comes from the library's own repository: the README, anything
under docs/, and anything under examples/. Fenced code blocks are pulled out of
Markdown and reStructuredText and parsed by **the same extractor used on real
repositories**, so stage 5 compares like with like.

Two things make documentation harder to read than real code, and both are
handled here rather than hidden:

  * Snippets are frequently not valid Python. `<your-api-key>`, elided bodies,
    shell commands in a block tagged python. Those are counted as skipped, not
    silently dropped - if most of a library's examples fail to parse, that is
    something you need to see, because it means the yardstick is weak.
  * Snippets usually omit their imports. Under the ordinary evidence rules
    almost every one would resolve to `unknown` and the yardstick would come
    out empty. So the extractor runs in `relaxed` mode here: inside a snippet
    that is *about* library X, a bare `Client(...)` matching a name X exports is
    X. That is sound because the subject is known, and it is exactly why the
    flag exists rather than being on by default.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..core import ui
from ..core.config import Config
from ..core.extract import extract
from ..core.gitio import GitError, Repo
from ..core.store import Store
from .find import library_repo

STAGE = "canon"

# ```python ... ```  and  ~~~python ... ~~~
_FENCE = re.compile(
    r"^[ \t]*(?P<fence>```+|~~~+)[ \t]*(?P<lang>[\w+-]*)[^\n]*\n(?P<body>.*?)^[ \t]*(?P=fence)",
    re.S | re.M,
)
# .. code-block:: python  /  .. sourcecode:: python
_RST = re.compile(
    r"^\.\.[ \t]+(?:code-block|sourcecode)::[ \t]*(?P<lang>\w*)[^\n]*\n"
    r"(?P<body>(?:\n|[ \t]+[^\n]*\n)+)",
    re.M,
)

PYTHONISH = {"", "py", "python", "python3", "pycon"}
DOC_SUFFIXES = (".md", ".markdown", ".rst", ".txt")


def code_blocks_with_lines(text: str, suffix: str) -> list[tuple[str, int]]:
    """Return snippets with their source-file starting line, not snippet offsets."""
    blocks = []
    matchers = [_RST, _FENCE] if suffix == ".rst" else [_FENCE]
    for matcher in matchers:
        for match in matcher.finditer(text):
            if match.group("lang").lower() not in PYTHONISH:
                continue
            body = match.group("body")
            if matcher is _RST:
                body = _dedent(body)
            if body.strip():
                blocks.append((body, text.count("\n", 0, match.start("body")) + 1))
    return blocks


def code_blocks(text: str, suffix: str) -> list[str]:
    return [body for body, _line in code_blocks_with_lines(text, suffix)]


def _dedent(body: str) -> str:
    lines = [l for l in body.splitlines() if l.strip()]
    if not lines:
        return ""
    indent = min(len(l) - len(l.lstrip()) for l in lines)
    return "\n".join(l[indent:] if len(l) > indent else l.lstrip() for l in body.splitlines())


def _clean(snippet: str) -> str:
    """Make a documentation snippet parseable where the fix is unambiguous.

    Only two transformations, both safe: drop console prompts (`>>>`), and drop
    shell lines that were tagged as python. Anything else that fails to parse is
    reported as a failure rather than guessed at - a snippet rewritten until it
    parses is no longer evidence of what the docs say.
    """
    lines = []
    for line in snippet.splitlines():
        stripped = line.strip()
        if stripped.startswith((">>> ", "... ")):
            lines.append(line[line.index(stripped) + 4 :])
            continue
        if stripped in (">>>", "..."):
            lines.append("")
            continue
        if stripped.startswith(("$ ", "% ", "pip ", "poetry ", "npm ", "uv ")):
            lines.append("")
            continue
        lines.append(line)
    return "\n".join(lines)


def doc_files(repo: Repo, ref: str = "HEAD") -> list[str]:
    """README, docs/ and examples/ - where a library keeps its worked examples."""
    wanted = []
    for path in repo.files(ref=ref):
        lower = path.lower()
        name = lower.rsplit("/", 1)[-1]
        if lower.endswith(".py") and (
            lower.startswith("examples/") or "/examples/" in lower or lower.startswith("samples/")
        ):
            wanted.append(path)
        elif lower.endswith(DOC_SUFFIXES):
            if (
                name.startswith("readme")
                or lower.startswith("docs/")
                or lower.startswith("examples/")
                or "/docs/" in lower
            ):
                wanted.append(path)
    return wanted


def harvest(repo: Repo, paths: list[str], packages: list[str], ref: str = "HEAD") -> dict:
    """Records from one library's own documentation."""
    out = {
        "records": [],
        "blocks": 0,
        "unparseable": 0,
        "documents": 0,
        "examples": 0,
        "failures": [],
    }
    repo.prefetch(paths)
    for path in paths:
        text = repo.read(path, ref=ref)
        if text is None:
            continue
        suffix = Path(path).suffix.lower()
        if suffix == ".py":
            snippets = [(text, 1)]
            out["examples"] += 1
        else:
            snippets = code_blocks_with_lines(text, suffix)
            if snippets:
                out["documents"] += 1
        for index, (snippet, first_line) in enumerate(snippets):
            out["blocks"] += 1
            records, error = extract(_clean(snippet), packages, relaxed=True)
            if error:
                out["unparseable"] += 1
                out["failures"].append({"path": f"{path}#{index}", "error": error[:200]})
                continue
            for record in records:
                out["records"].append(
                    {**record, "path": path, "line": record["line"] + first_line - 1}
                )
    return out


def run(cfg: Config, store: Store, packages: list[str]) -> None:
    store.clear_problems(STAGE)
    store.execute("DELETE FROM usage WHERE source='docs'")

    source_repo = cfg.source_repo or library_repo(cfg)
    ui.header(STAGE, source_repo or cfg.package)
    if not source_repo:
        ui.nothing_found(
            "source repository for this library",
            'set "source_repo": "owner/name" in the config so the docs can be read.',
        )
        return

    repo = Repo(source_repo)
    try:
        if not repo.exists:
            repo.clone()
    except GitError as exc:
        store.problem(STAGE, source_repo, "clone_failed", str(exc))
        ui.nothing_found("documentation could be fetched", f"{exc}")
        return

    try:
        revision = repo.resolve(cfg.docs_ref or "HEAD")
    except GitError as exc:
        store.problem(STAGE, source_repo, "docs_revision_missing", str(exc))
        store.commit()
        return
    store.set_metadata("docs_ref", cfg.docs_ref or "HEAD")
    store.set_metadata("docs_commit", revision)
    store.set_metadata("docs_repo", source_repo)
    store.set_metadata("package_version", cfg.package_version)
    paths = doc_files(repo, ref=revision)
    if not paths:
        ui.nothing_found(
            "README, docs/ or examples/ in the library's repository",
            "there is no yardstick to compare against for this library.",
        )
        return

    result = harvest(repo, paths, packages, ref=revision)
    for failure in result["failures"]:
        store.problem(STAGE, failure["path"], "unparseable_snippet", failure["error"])

    certain = [r for r in result["records"] if r["resolved"] == "certain"]
    store.executemany(
        "INSERT INTO usage (source, repo, path, line, symbol, kind, resolved, how,"
        " args, shape, commit_sha) VALUES ('docs',?,?,?,?,?,?,?,?,?,?)",
        [
            (
                source_repo,
                r["path"],
                r["line"],
                r["symbol"],
                r["kind"],
                r["resolved"],
                r["how"],
                r["args"],
                r["shape"],
                revision,
            )
            for r in result["records"]
        ],
    )
    store.commit()

    symbols = len({r["symbol"] for r in certain})
    ui.row("documents", result["documents"])
    ui.row("example files", result["examples"])
    ui.row("code blocks", result["blocks"])
    ui.row(
        "unparseable",
        result["unparseable"],
        f"{ui.percent(result['unparseable'], result['blocks'])}  placeholders, elided bodies",
    )
    ui.rule()
    ui.row("documented calls", len(certain))
    ui.row("distinct symbols", symbols)

    if not certain:
        ui.nothing_found(
            "documented calls could be extracted",
            "the library's examples exist but none resolved. Without a yardstick\n"
            "    `compare` can only report what is popular, not what is correct.",
        )
        return
    ui.next_step("usage compare")
