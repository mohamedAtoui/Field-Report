# Field Report

Find Python library call sites across GitHub and compare their argument usage
with the library's own examples. The CLI is named `usage`; its output is a
Markdown report backed by SQLite and source permalinks.

## Start

Python 3.11+ and Git are required.

```bash
uv sync --extra dev
uv run pytest -q
uv run python examples/sample_report.py  # offline replay; no credentials needed
```

Read the [complete sample report](docs/sample-report.md). It replays a saved scan
of 119 repositories that import `clerk-backend-api`. The snapshot omits literal
argument values and explicitly marks its missing version/documentation provenance.

## Scan a library

Create a JSON config containing `{"package":"your-package"}`, or use the shipped
example. Each stage saves its output; failed items remain visible in `problems`.

```bash
uv run usage --config examples/clerk.json find
uv run usage --config examples/clerk.json fetch
uv run usage --config examples/clerk.json read
uv run usage --config examples/clerk.json canon
uv run usage compare
uv run usage --config examples/clerk.json report
uv run usage problems
```

Use `--db PATH` to keep separate libraries or version comparisons in separate
databases. Repository discovery and cloning need network access. An optional
[Modal runner](modal_app.py) provides parallel extraction and incurs hosting costs.

## Match documentation versions

Set both `package_version` and `docs_ref` in the config to compare only consumers
with that exact dependency pin against the specified documentation tag or commit.
The report records the resolved documentation commit. Unknown or conflicting pins
are excluded from version-specific comparisons. [Details](docs/methodology.md).

## What the numbers mean

A difference from captured examples is **not evidence of incorrect usage**. The
extractor does not validate runtime signatures, security impact or intent. It uses
file-level bindings and can miss dynamic or inline call chains; notebooks are not
parsed. Agent authorship counts explicit commit markers only.

The [reference evaluation](docs/extraction-evaluation.json) currently records
9 correct detections, 0 extra detections and 1 missed call across seven synthetic
files: precision 100%, recall 90%. This is a small authored fixture, not an
independently human-labelled real-world accuracy study.

```bash
uv run python -m usage.evaluate  # exact labels, source hashes and missed calls
```

## Layout

- `src/usage/core/`: extraction, Git access, version pins and SQLite.
- `src/usage/steps/`: discovery through reporting, one module per stage.
- `tests/`: offline checks and reviewable reference cases.
- `examples/`: configs and historical report replay.
- `cache/` and `out/`: ignored working data; safe to delete.
