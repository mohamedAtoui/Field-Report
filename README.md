# usage

Find out how a Python library is actually used across GitHub, and where real usage
differs from the library's own documentation.

Input is a package name. The tool contains no knowledge of any specific library.

![pipeline](docs/pipeline.svg)

## Install

```bash
uv venv && source .venv/bin/activate
uv pip install -r requirements.txt -e .
uv run pytest tests/
```

## Quick start

Create a config file naming the package:

```json
{ "package": "some-library-on-pypi" }
```

Run the stages in order. Each one prints a summary and the next command to run.

```bash
usage --config examples/clerk.json find      # find repos that depend on it
usage --config examples/clerk.json fetch     # clone them, check they import it
usage --config examples/clerk.json read      # extract call sites
usage --config examples/clerk.json canon     # extract the library's own examples
usage --config examples/clerk.json compare   # diff the two
usage --config examples/clerk.json report    # write out/report-<package>.md
usage problems                               # list anything that failed
```

Output goes to SQLite:

```bash
sqlite3 out/usage.db "SELECT symbol, COUNT(*) FROM usage GROUP BY symbol ORDER BY 2 DESC"
```

## Run it in parallel

```bash
uv pip install -e '.[modal]'
modal run modal_app.py --config examples/clerk.json
```

One container per repository. About 5 minutes for 181 repos instead of 15, and the
time stays roughly flat as the corpus grows. It imports the same extractor as the
local path, so results match.

## Layout

One file per pipeline step, with shared machinery kept separate.

```
src/usage/
  cli.py            entry point
  steps/
    find.py         query ecosyste.ms, GitHub dependents, optional repo list
    fetch.py        blobless clone, confirm the import is real
    read.py         parse each file, record calls and arguments
    canon.py        pull code blocks from the library's README, docs/, examples/
    compare.py      match the two by symbol, then by argument name
    report.py       write the Markdown
  core/
    extract.py      source -> call records. Used by both read and canon.
    gitio.py        clones, batched prefetch, blame
    store.py        SQLite schema and queries
    authors.py      agent commit-marker matching
    config.py  ui.py
modal_app.py        parallel runner
examples/           config files
data/               agent commit-marker patterns
docs/               pipeline diagram (SVG + editable .excalidraw)
```

`read` and `canon` both call `core/extract.py`. That is why `compare` is a diff and
not a heuristic.

`cache/` and `out/` hold working data. Both are gitignored and safe to delete.

## Accuracy

- A call counts only if the receiver traces back to the library: an import, a
  constructor, a type annotation, or a factory. An untyped parameter does not count.
- Unresolved calls are counted and shown, not dropped.
- A search that times out is recorded as a failure, not as "library not used here".
- Agent authorship comes from commit markers only. It is a lower bound. The other
  side is labelled `unmarked`, not `human`.

Two things the tool cannot do. The comparison is only as good as the library's
examples. And it does not rank severity: an argument that half of callers omit might
be a security option or a debug flag, and the output cannot tell them apart.

## Example: clerk-backend-api

Ships as `examples/clerk.json`. Results from 119 repositories that import it:

- 52 call `authenticate_request`. Half of those call nothing else, so the library is
  mostly used as a token verifier rather than an API client.
- `AuthenticateRequestOptions` has five import paths in the wild. The most common one
  appears in no documentation example.
- 0 of 544 calls use retries, though the library ships `RetryConfig`.
