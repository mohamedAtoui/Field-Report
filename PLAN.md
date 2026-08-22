# Library usage on GitHub — plan v2

## What this answers

Point it at one library (`clerk-backend-api`, `openai`, anything on PyPI) and it tells you:

1. **Who uses it**, and which parts of it they actually touch
2. **How they call it** — arguments, patterns, the shapes that recur
3. **Whether that is the best way** — where real usage diverges from how the library is
   meant to be used
4. *(secondary)* how much of that code carries AI-agent authorship markers

Point 3 is the interesting one and the hard one. Points 1 and 2 are mechanical.

## The crux: what "best" means

"Is it the best way" needs a yardstick, and the choice of yardstick decides the whole build.
Three options:

| Yardstick | "Best" means | Cost | Catch |
|---|---|---|---|
| **Docs-anchored** ← recommended | what the library's own docs, README and examples show | low — no per-library authoring | docs can be thin, or wrong |
| Consensus | what most repos do | lowest | popular ≠ correct; can't find collective mistakes |
| Hand-written rules | what an expert declares correct | high — someone writes them per library | precise, but only as good as the author |

**Recommendation: docs-anchored.** The library's own documentation is the closest thing to
an objective authority on intended use, it needs no per-library work, and "everyone does X
but the docs say Y" is exactly the finding worth having. Consensus comes free alongside it
as a second column — and where consensus and docs disagree, that disagreement *is* the
result, pointing at either a docs problem or an API design problem.

Hand-written rules stay available later for the few things docs can't express, but nothing
in v1 depends on anyone writing them.

## The four steps

Each is one command printing one table. Nothing chains automatically.

| # | Command | Does | Output |
|---|---|---|---|
| 1 | `find` | repos that depend on the package | list of repos |
| 2 | `read` | extract every call site: symbol, arguments, surrounding shape | one row per call, authorship as a column |
| 3 | `canon` | extract the same shape of data from the library's own docs and examples | the yardstick |
| 4 | `compare` | real usage vs canonical usage | the report |

The point of steps 2 and 3 producing **the same shape of record** is that the comparison is
then a straightforward diff rather than a judgement call.

## What the report says

- which parts of the API are used, and which nobody has ever touched
- the common call patterns, ranked
- **used differently from the docs** — same call, different arguments
- **common but undocumented** — lots of people do this, no doc shows it
- **documented but unused** — the docs push something nobody adopts
- share of usage carrying agent markers, as a column on each of the above

## Form: CLI first

A small installable Python package with a command-line entry point. The workflow is "point
it at a package name, read a report", which is a CLI. An importable library API is easy to
add later if you want to embed it; building for that first would cost design time for a
use case that may not exist.

## Deliberately not in v1

- no rule-pack DSL — the docs are the yardstick
- no per-version API surface catalog (wheel downloads, static analysis of the library)
- no per-revision history walk
- no coverage/outlier statistics machinery
- no Postgres
- authorship is one column from commit markers, not a subsystem

## How you check it works

```bash
usage find --package clerk-backend-api   # how many repos, from where
usage read                               # call sites extracted
usage canon                              # what the docs say
usage compare                            # the report
```

Two hand-checks, because everything rests on them:

1. Pick five extracted call sites and confirm the arguments match the real source.
2. Pick three "differs from docs" findings and confirm the docs really do say otherwise.

Build steps 1 and 2 first, look at the output, then decide whether the yardstick in step 3
is worth the effort for this library.
