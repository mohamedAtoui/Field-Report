# usage

Point it at a library and it tells you **how that library is actually used across
GitHub**, and whether that matches how it is meant to be used.

The only input is a package name. Nothing in the code knows about any particular
library — there is a test that enforces it.

## Install

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt && pip install -e .
pytest tests/          # 31 tests, no network needed
```

## Use

Write a config naming the package:

```json
{ "package": "some-library-on-pypi" }
```

Then run the stages. Each one prints what it did and tells you what to run next;
nothing chains automatically, so you can look before paying for the next step.

```bash
usage --config examples/clerk.json find     # which repos depend on it
usage --config examples/clerk.json fetch    # clone them, confirm they import it
usage --config examples/clerk.json read     # extract every call site
usage problems                              # anything that failed, and why
```

### Faster, on Modal

`find` and `fetch` are network-bound; on a few hundred repositories they take
about fifteen minutes locally at eight clones at a time. Modal runs one container
per repository instead:

```bash
pip install modal && modal setup
modal run modal_app.py --config examples/clerk.json
```

About five minutes for 181 repositories, and flat as the corpus grows — a
thousand repositories takes roughly the same wall-clock as a hundred.

Note this is **CPU and network fan-out, not GPU work**. Nothing in this pipeline
is GPU-shaped: it is `git clone` and `ast.parse`. A GPU would sit idle at 0%.

The Modal path imports the same extractor as the local path rather than
reimplementing it, so the two cannot drift apart. Running both and diffing them
is in fact how the silent `git grep` failure below was found.

Results land in `out/usage.db` — plain SQLite, plain SQL, no ORM:

```bash
sqlite3 out/usage.db "SELECT symbol, COUNT(*) FROM usage GROUP BY symbol ORDER BY 2 DESC"
```

## The pipeline

```
find → fetch → read → canon → compare → report
                        ↑         ↑
        the library's own docs ───┘
```

`find`, `fetch` and `read` are built. `canon`, `compare` and `report` are next:
they take the library's own README and examples, extract them **with the same
extractor** used on real code, and diff the two. That shared record shape is what
turns "is this the best way" into a comparison rather than an opinion.

## What it refuses to say

The extractor only credits a call to the library when it can trace the receiver
back to it — an import, a constructor, a type annotation, a factory. An
unannotated parameter is not evidence:

```python
def handler(client):        # could be anything
    client.users.get(...)   # -> unknown, never counted
```

Those unresolved calls are counted and reported rather than dropped, so you can
see what was missed. On the example corpus it is 9 of 520 (2%).

The same principle applies to failures. `git grep` once returned an empty result
for both "nothing matched" and "this timed out", so a repository that was merely
slow was recorded as one that does not use the library — and the count moved
between runs (111, then 117, on an identical corpus) with nothing saying why.
A failure and an absence must be distinguishable, and now they are.

Authorship works the same way. An agent-marked commit is one carrying an explicit
marker — a `Co-Authored-By` trailer, a known agent bot identity. Most
agent-written code carries no marker at all, so that count is a **lower bound**,
and the other side is reported as `unmarked`, never as "human".

## Layout

```
src/usage/
  extract.py   source -> call records. Pure, and shared with the docs stage.
  gitio.py     blobless clones, and the batched prefetch that makes them usable
  find.py  fetch.py  read.py
  ui.py        every line the tool prints
  store.py  config.py  cli.py
examples/      configs, not code
data/          agent commit-marker patterns, dated
```

`cache/` holds the clones and `out/` the database. Both are gitignored and safe
to delete; removing them costs re-fetch time and nothing else.
