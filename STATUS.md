# SDK Usage Intelligence — plan vs. what exists

Status as of 2026-08-19. Two commits, local only, nothing pushed.

---

## The plan in one page

**The problem.** An SDK owner cannot see how their SDK is really used. They have download
counts and support tickets, and nothing in between.

**The core design decision — two layers.** This is the whole architecture, and everything
else follows from it:

- **The generic layer** works from nothing but a package name. It has no idea what your
  SDK *means*. Versions, surface coverage, argument patterns, workflows, code shape,
  trends, outliers. It must be useful with zero configuration.
- **The rule-pack layer** knows what "correct" means for one SDK. A YAML file, supplied by
  the SDK owner. This is the only place SDK-specific knowledge lives.

Adding an SDK = writing a pack. Never touching the engine.

**The pipeline.**

```
discover → retrieve → parse → profile → attribute → analyze → report
              ↑                                        ↑
          catalog (the SDK's own API, per version) ────┘
```

**The governing principle: precision over recall.** A missed finding costs a bullet point.
A false accusation costs the client's trust. Every design decision below bends that way.

---

## Decisions you made

| Question | Your call |
|---|---|
| First SDK | **Clerk Python** (`clerk-backend-api`) — JS/TS ecosystem is the later target |
| Trends | **HEAD + blame dates**, labelled honestly as surviving-code trends |
| Discovery | **Both channels** — ecosyste.ms and the GitHub dependents page |
| LLM in pipeline | **Narrative only**, off by default |
| Database | **Supabase** — implemented as SQLite by default, Postgres via `DATABASE_URL` |

---

## What is built, stage by stage

| Stage | Status | What it actually does |
|---|---|---|
| discover | done | 3 live channels + a checked-in seed list when they are blocked |
| retrieve | done | blobless clone, pinned snapshot, confirms the SDK is *imported* not just declared |
| catalog | done | reads the SDK's public API per version via griffe, without importing it |
| parse | done | source → usage records, proof-based receiver resolution |
| profile | done | dimensions derived from the clone, not from an API |
| attribute | done | agent markers only, from a dated fingerprint file |
| analyze A | done | versions, coverage, arguments, workflows, code shape, outliers |
| analyze B | done | rule packs, version-gated, with a validation gate |
| report | done | 467-line Markdown with an honesty section |
| feedback loop | **written, not yet tested end to end** | outlier → label → draft rule |

30 tests pass. The one that matters most: a rule pack for an SDK the engine has never heard
of runs unchanged. That is the two-layer promise, enforced rather than claimed.

---

## What it found, on 177 real Clerk repositories

These are real numbers from a real run, not a demo.

- **121 of 177** genuinely use the SDK. **56 declare it and never import it** — which is
  itself a finding about dependency hygiene in the ecosystem.
- **Median user is 24 releases behind.** Latest is 7.0.0; the most common pinned version is
  2.2.0.
- **64 of 1,233 public callables are used at all.** The other 1,169 are the "nobody has ever
  touched this" list — the one to read before deprecating anything.
- **70 of 70 `authenticate_request` calls omit `authorized_parties`**, across 58
  repositories. It runs fine. It also accepts a token replayed from another origin. This is
  exactly the "runs clean but is wrong" class the whole project exists to find.
- **35%** of call sites catch only broad `Exception`; **9%** handle SDK errors specifically.
- **2,243 commits** carry explicit AI-agent markers.
- 22 repositories pin no resolvable version, so they are excluded from every
  version-conditioned conclusion rather than assumed current.

---

## Where precision is actually enforced

Not aspiration — these are mechanisms, each with a test:

- An unannotated `client.users.get()` is recorded as **unknown**, never attributed. Proof,
  not pattern matching.
- A version-gated rule fires only when the version is **exactly** resolved, or when the rule
  holds across the repo's entire declared range.
- Usage that cannot run on the pinned version is **stale**, never misuse.
- Repos that vendor the SDK are excluded — the SDK's own internal calls are not user code.
- Outliers are **never** findings. Pattern-mining misuse detectors score 0–11% precision in
  the literature; a human labelling them is the only known fix, and that is the loop.
- A rule that fires on the SDK's own examples is **rejected**, unless it declares a waiver
  with a reason.

---

## What running it for real changed

Six bugs, found only because the pipeline records per-item failures. Two had produced
**wrong numbers**:

1. **Vendored SDK copies** inflated results by ~6,800 phantom records — the SDK's own
   internal calls counted as user behaviour. Caught because `utils.match_response` appeared
   as the "most used" symbol, which is absurd.
2. **`LIKE '%._%'`** — in SQL, `_` is a wildcard, so "private API usage" matched everything.
3. `git ls-tree --long` fetches every blob in a partial clone: 600s timeouts → 0.02s.
4. `git grep` in degraded mode returned nothing silently, making a repo look unused.
5. Worker threads writing to SQLite (not thread-safe) — moved to single-writer.
6. Re-parsing left superseded records behind, inflating every downstream count.

The lesson worth keeping: the debuggability you asked for is what surfaced these. Without
the `issues` table they would have shipped as confident, wrong numbers.

---

## Not done

- **Feedback loop untested end to end** — the code exists; I was running it when you stopped me.
- **Official-examples validation gate is inert here** — Clerk's SDK repo contains only the
  package itself plus tests, so there is no example corpus to validate against.
- **Not pushed.** Two local commits.
- Second language (TypeScript) — planned as the later milestone, not started.

---

## Open questions for you

1. **Push, hold, or undo** the two local commits?
2. **Is Clerk Python still the right target**, given its corpus is 177 small repos? The
   JS/TS side is ~180k repos and is where Clerk's real usage lives.
3. **Do the three "dangerous"-severity rules read right to you?** They are the part a
   customer would see, and the part where a false positive costs the most.
