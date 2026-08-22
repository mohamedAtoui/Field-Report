# usage

Point it at any library on PyPI and it tells you **how that library is actually used
across GitHub**, and where real usage diverges from how the library says it should be
used.

The only input is a package name. Nothing in the code knows about any particular
library — a test enforces it.

![pipeline](docs/pipeline.svg)

## Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
pytest tests/
```

## Use

Write a config naming the package:

```json
{ "package": "some-library-on-pypi" }
```

Then run the stages. Each prints what it did and says what to run next — nothing
chains automatically, so you can look before paying for the next step.

```bash
usage --config examples/clerk.json find      # which repos depend on it
usage --config examples/clerk.json fetch     # clone them, confirm they import it
usage --config examples/clerk.json read      # extract every call site
usage --config examples/clerk.json canon     # the same, from the library's own docs
usage --config examples/clerk.json compare   # real usage vs documented usage
usage --config examples/clerk.json report    # out/report-<package>.md
usage problems                               # anything that failed, and why
```

Results are plain SQLite:

```bash
sqlite3 out/usage.db "SELECT symbol, COUNT(*) FROM usage GROUP BY symbol ORDER BY 2 DESC"
```

**Faster:** `modal run modal_app.py --config examples/clerk.json` runs one container per
repository — about five minutes for 181 repos instead of fifteen, and roughly flat as
the corpus grows. It imports the same extractor, so the two paths cannot drift apart.

## What it refuses to say

A call is credited to the library only when the receiver can be traced back to it — an
import, a constructor, an annotation, a factory. An unannotated parameter is not
evidence, so `client.users.get()` on an untyped `client` is recorded as unknown and
never counted. Unresolved calls are reported, never dropped; a search that times out is
recorded as a failure, not silently as "this library isn't used here".

The report also states its own two limits: the yardstick is only as good as the
library's examples, and **severity is not measured** — an argument half of callers omit
may be a security control or a formatting preference, and nothing here can tell which.

## Layout

`src/usage/` — `extract.py` turns source into records and is shared by both `read` and
`canon`, which is what makes the comparison a diff rather than an opinion. `gitio.py`
holds the blobless clones and the batched prefetch. One module per stage.
`modal_app.py` is the parallel path, `examples/` are configs, `data/` holds the
agent commit-marker patterns. `cache/` and `out/` are gitignored working data.

## Example: `clerk-backend-api`

The shipped config is one worked example. Across 119 repositories that genuinely import
it, 52 call `authenticate_request` and half of those call nothing else — it is used as a
token verifier, not an API client. `AuthenticateRequestOptions` has five import paths in
the wild and the most popular appears in no example. None of the 544 calls are
retry-wrapped.

A full run writes `out/report-<package>.md`.
