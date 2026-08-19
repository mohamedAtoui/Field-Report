# SDK Usage Intelligence

Tells the owner of an SDK how it is **actually** used across public repositories, and
where that usage diverges from how it is supposed to be used.

The output is a report, not a dashboard. It is aimed at a developer-experience or
developer-relations lead, and every section is meant to end in a decision: which doc to
rewrite, which error message to add, which default to change.

## The two layers

This split is the core design decision, and everything else follows from it.

**The generic layer** works from nothing but a package name. It has no idea what your SDK
*means*. It answers:

- which versions people are on, and how far behind
- which parts of your API surface are used, and which nobody has ever touched
- what people pass, and which options nobody overrides
- which parts get used together — the workflows people actually build
- the shape of the calling code: sync vs async, in loops, error handling, retries
- what changed over time
- what looks statistically strange and deserves a human's attention

**The rule-pack layer** knows what "correct" means for one specific SDK. It is a YAML
file supplied by the SDK owner. It answers the one question the generic layer cannot:
where is this being used *incorrectly*, in ways that still run without erroring.

Adding support for a new SDK means writing a new rule pack. It never means modifying the
engine — there is a test that enforces this (`tests/test_invariants.py`).

## Running it on your machine

Everything runs locally. There is no server, no hosted database, and no account to create.

**Requirements:** Python 3.11+ and `git`. That is the whole list.

```bash
git clone <this repo>
cd Field-Report

python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate

pip install -r requirements.txt    # exact versions this was verified against
pip install -e .

pytest tests/                      # 30 tests, ~1s, no network needed
```

Then run the pipeline:

```bash
sdkintel --config runs/clerk.json run --pack rulepacks/clerk-python/pack.yaml
```

It writes `out/report-clerk-backend-api-<run>.md`. A full first run on the Clerk corpus takes
roughly 10 minutes and downloads about 1 GB of git history into `cache/`. Re-runs are far
faster because nothing is fetched twice.

If you would rather read the output before running anything, a generated report is committed
at [`examples/report-clerk-backend-api.md`](examples/report-clerk-backend-api.md).

### What touches the network, and when

| Stage | Needs network | Talks to |
|---|---|---|
| discover | only in `auto` mode | ecosyste.ms, github.com (falls back to `seeds/`) |
| catalog | first run only | pypi.org, files.pythonhosted.org |
| retrieve | first run only | github.com over plain git |
| parse, profile, attribute, analyze, report | never | nothing |

So rule development - the part you repeat - is entirely offline. Add `--frozen` to forbid
network access outright; the run then uses only what is already cached.

### Where local state lives

```
cache/repos/    blobless git clones (the raw-bytes cache; ~1 GB for Clerk)
cache/http/     cached API responses
cache/wheels/   downloaded SDK wheels, by content hash
out/sdkintel.sqlite   every derived table
out/report-*.md       generated reports
```

Both directories are gitignored and safe to delete: removing them costs re-fetch time and
nothing else. To start completely clean, `rm -rf cache out`.

Each stage is also a command of its own, and they only communicate through the database,
so you can re-run any one in isolation while debugging:

```bash
sdkintel --config runs/clerk.json discover    # find candidate repositories
sdkintel --config runs/clerk.json catalog     # build the per-version API surface
sdkintel --config runs/clerk.json retrieve    # clone + confirm the SDK is really used
sdkintel --config runs/clerk.json parse       # extract usage records
sdkintel --config runs/clerk.json profile     # repository dimensions
sdkintel --config runs/clerk.json attribute   # authorship
sdkintel --config runs/clerk.json analyze     # metrics, outliers, rule findings
sdkintel --config runs/clerk.json report      # render the report
sdkintel status                               # what ran, what broke, where
```

## Where things go wrong

Debuggability is a design goal, not an afterthought:

- **`sdkintel status`** shows every stage of the last run with its row counts, plus a
  breakdown of every problem encountered.
- **`stage_runs`** table: one row per stage execution — status, duration, counts, and the
  traceback if it failed.
- **`issues`** table: one row per *item* that failed, with the repository, the kind of
  failure, and the detail. A repository that fails to clone never kills a run; it shows up
  here and in the report's honesty section.
- Every stage writes exactly one main table, so "which stage produced this row" is never
  ambiguous.

```sql
SELECT stage, kind, COUNT(*) FROM issues WHERE run_id = ? GROUP BY stage, kind;
```

## Database

**Local SQLite, by default and with no setup.** The file is `out/sdkintel.sqlite`; you can
open it with the `sqlite3` CLI or any SQLite browser while the pipeline is running.

```bash
sqlite3 out/sdkintel.sqlite "SELECT symbol, COUNT(*) FROM usage_records GROUP BY symbol"
```

Nothing is sent anywhere. If you ever want the results in a shared Postgres or Supabase
instead, that path exists and uses the identical schema and queries:

```bash
pip install -e '.[postgres]'
sdkintel --db postgresql://... run     # or set DATABASE_URL
```

It is strictly opt-in - omit it and the project never opens a network connection to a
database at all.

There is no ORM. Every query is plain SQL with `?` placeholders (rewritten to `%s` for
Postgres), so anything you see in the code can be pasted straight into `sqlite3` or `psql`.

## How re-runs stay cheap

Rule development means running the pipeline over and over. It must not re-fetch:

- the blobless git clone **is** the raw-bytes cache; an unchanged repository transfers
  nothing on a re-run
- HTTP responses (registry, discovery) are cached by URL
- wheels and extracted API surfaces are cached by content hash
- derived rows are keyed by `(repo, snapshot_sha, path, blob_sha, adapter_version)`, so
  nothing expires by time — a new commit re-parses only the files that changed
- `--frozen` refuses to touch the network at all

Rule iteration touches neither the network nor the parser: Layer B reads only stored
records.

## Pipeline

```
discover → retrieve → parse → profile → attribute → analyze → report
              ↑                                        ↑
          catalog (SDK surface, per version) ──────────┘
```

1. **discover** — find repositories that depend on the package (dependents graph,
   ecosyste.ms, an explicit list, or an organisation).
2. **retrieve** — blobless clone, pin a snapshot SHA, and confirm the SDK is *genuinely
   imported* rather than merely declared in a manifest.
3. **catalog** — extract the SDK's public API per released version, statically, without
   importing it.
4. **parse** — turn SDK-touching files into normalised usage records, then blame the call
   lines for introduction dates.
5. **profile** — the dimensions everything can be sliced by, derived from the clone.
6. **attribute** — mark commits carrying explicit AI-agent authorship markers.
7. **analyze** — Layer A metrics and outliers, then Layer B rules if a pack is given.
8. **report** — Markdown, with an honesty section.

## Writing a rule pack

Not from a blank page. The intended flow is to let the generic layer find the strange
things first, then label them:

```bash
sdkintel outliers list
sdkintel outliers label rare_argument_value:123 --label wrong --by you@company.com
sdkintel rules scaffold rare_argument_value:123 >> rulepacks/mysdk/pack.yaml
```

The scaffold arrives with the scope and the predicate already filled in from the outlier.
What you add is the part only you know: what actually goes wrong, and a quote from your
own documentation saying what should happen instead.

Then validate:

```bash
sdkintel --config runs/clerk.json rules validate --pack rulepacks/clerk-python/pack.yaml
```

A rule that fires on your own official examples is rejected. That is deliberate: either
the rule is wrong, or your documentation is — and both are worth knowing before you tell
a customer their code is wrong.

## Precision over recall

A missed finding costs a bullet point. A false accusation costs the client's trust. So:

- a receiver that cannot be *proven* to come from the SDK is recorded as `unknown` and
  never attributed — an unannotated `client.users.get()` is not evidence
- a rule gated on versions only fires when the version is exactly resolved, or when the
  rule holds across the repository's entire declared range
- usage that cannot execute on the pinned version is reported as **stale**, never as
  misuse — code that crashes on first run gets fixed before it is ever pushed
- repositories that vendor a copy of the SDK are excluded; the SDK's own internal calls
  are not user code
- statistical outliers are never reported as findings. Pattern-mining misuse detectors
  score 0–11% precision in the published literature; a human labelling them is the only
  known fix, which is exactly what the feedback loop is for

## What it cannot tell you

Stated in every report, measured rather than estimated: receiver-resolution rate, parse
failures, repositories with no resolvable version, declared-but-unused dependencies,
stale usage, and the limits of the API-surface extraction.

Authorship deserves its own warning. Agent-written code is detected **only** from explicit
markers — commit trailers and known agent bot identities. Most agent-written code carries
no marker, and marker stripping is more common in professional repositories. So the report
says "marked-agent vs unmarked", never "AI vs human", and treats the marked share as a
strict lower bound. `unknown` is its own band and is never folded into "human".

## Tests

```bash
pytest tests/
```

The tests worth knowing about:

- `test_extractor.py` — every receiver-binding idiom, and the precision case: an
  unannotated parameter must **not** be attributed to the SDK
- `test_layer_b.py` — version gating, including that an unresolvable version never fires
- `test_invariants.py` — a pack for an SDK the engine has never heard of works unchanged,
  and a record from a second language flows through Layer B untouched
