# SDK Usage Intelligence — `clerk-backend-api`

Generated 2026-08-19 16:11 UTC · run `20260819T161154`

> How this was built: public repositories that depend on `clerk-backend-api` were cloned,
> every place the SDK is called was extracted statically, and each usage was tied to
> the SDK version the repository pins, the commit that introduced it, and the kind of
> file it lives in. Nothing was executed. Where the system could not determine
> something it says so rather than guessing — see **What this report cannot tell you**.

## At a glance

| | |
|---|---|
| Repositories analysed | 177 (177 retrieved, 120 genuinely using the SDK) |
| Usage sites extracted | 1001 |
| Latest release | `7.0.0` |
| Median releases behind | 24 |
| API surface used | 64 of 1233 public callables |
| Rule findings | 3 |
| Outlier candidates for review | 13 |

---

## 1. Which versions are people on

| Version | Repos | Releases behind | How the version was determined |
|---|---:|---:|---|
| _not determinable_ | 22 | — | indeterminate |
| 2.2.0 | 13 | 29 | exact |
| _not determinable_ | 12 | — | range |
| 1.8.0 | 10 | 34 | exact |
| 4.2.0 | 9 | 8 | exact |
| 6.0.1 | 8 | 1 | exact |
| 2.0.2 | 7 | 31 | exact |
| 3.3.1 | 5 | 13 | exact |
| 5.0.6 | 5 | 4 | exact |
| 1.6.0 | 3 | 37 | exact |
| 2.1.0 | 3 | 30 | exact |
| 1.1.2 | 2 | 44 | exact |
| 1.4.1 | 2 | 39 | exact |
| 1.7.2 | 2 | 35 | exact |
| 3.1.11 | 2 | 17 | exact |
| 4.0.0 | 2 | 12 | exact |
| 4.1.2 | 2 | 10 | exact |
| 7.0.0 | 2 | 0 | exact |
| 0.5.0a10 | 1 | 55 | exact |
| 1.0.2 | 1 | 48 | exact |
| 3.0.1 | 1 | 27 | exact |
| 3.0.3 | 1 | 25 | exact |
| 3.0.5 | 1 | 24 | exact |
| 3.1.1 | 1 | 22 | exact |
| 3.2.1 | 1 | 15 | exact |
| 5.0.0 | 1 | 7 | exact |
| 5.0.7 | 1 | 3 | exact |

**22 repositories pin no resolvable version.** They declare a
range with no lockfile, so their exact version is unknowable from the repository alone.
They are excluded from every version-conditioned conclusion rather than assumed to be on
the latest release.

## 2. What the surface coverage looks like

64 of 1233 public callables and resources are used
anywhere in this corpus. 22324 generated request/response model classes are
excluded from the denominator — counting them would make coverage look tiny for reasons
that tell you nothing about your API design.

### Most used

| Symbol | Repos | Calls |
|---|---:|---:|
| `clerk_backend_api.Clerk` | 112 | 165 |
| `clerk_backend_api.Clerk.authenticate_request` | 58 | 70 |
| `clerk_backend_api.Clerk.users.get` | 31 | 39 |
| `clerk_backend_api.security.types.AuthenticateRequestOptions` | 24 | 27 |
| `clerk_backend_api.AuthenticateRequestOptions` | 20 | 22 |
| `clerk_backend_api.Clerk.users.get_async` | 14 | 15 |
| `clerk_backend_api.Clerk.users.delete_async` | 7 | 7 |
| `clerk_backend_api.security.types.RequestState` | 6 | 12 |
| `clerk_backend_api.Clerk.sessions.get` | 6 | 8 |
| `clerk_backend_api.authenticate_request` | 5 | 5 |
| `clerk_backend_api.Clerk.users.get_organization_memberships` | 4 | 8 |
| `clerk_backend_api.Clerk.users.list` | 4 | 6 |
| `clerk_backend_api.security.AuthenticateRequestOptions` | 4 | 5 |
| `clerk_backend_api.Clerk.sessions.create` | 4 | 4 |
| `clerk_backend_api.Clerk.sessions.create_token` | 4 | 4 |
| `clerk_backend_api.Clerk.users.update_metadata` | 3 | 6 |
| `clerk_backend_api.Clerk.users.create` | 3 | 5 |
| `clerk_backend_api.Clerk.organizations.get` | 3 | 4 |
| `clerk_backend_api.security.types.VerifyTokenOptions` | 3 | 3 |
| `clerk_backend_api.Clerk.sessions.revoke` | 2 | 3 |

### Never touched by anyone

1182 public callables have no usage anywhere in this corpus.
First 60:
- `clerk_backend_api.AsyncHttpClient.aclose`
- `clerk_backend_api.AsyncHttpClient.build_request`
- `clerk_backend_api.AsyncHttpClient.send`
- `clerk_backend_api.BaseSDK.do_request`
- `clerk_backend_api.BaseSDK.do_request_async`
- `clerk_backend_api.BaseSDK.sdk_configuration.debug_logger`
- `clerk_backend_api.BaseSDK.sdk_configuration.debug_logger.debug`
- `clerk_backend_api.BaseSDK.sdk_configuration.get_server_details`
- `clerk_backend_api.Clerk.actor_tokens.create_async`
- `clerk_backend_api.Clerk.actor_tokens.revoke`
- `clerk_backend_api.Clerk.actor_tokens.revoke_async`
- `clerk_backend_api.Clerk.admin_portal_link_tokens.create_admin_portal_link_token`
- `clerk_backend_api.Clerk.admin_portal_link_tokens.create_admin_portal_link_token_async`
- `clerk_backend_api.Clerk.admin_portal_link_tokens.revoke_admin_portal_link_token`
- `clerk_backend_api.Clerk.admin_portal_link_tokens.revoke_admin_portal_link_token_async`
- `clerk_backend_api.Clerk.agent_tasks.create`
- `clerk_backend_api.Clerk.agent_tasks.create_async`
- `clerk_backend_api.Clerk.agent_tasks.revoke`
- `clerk_backend_api.Clerk.agent_tasks.revoke_async`
- `clerk_backend_api.Clerk.allowlist_identifiers.create`
- `clerk_backend_api.Clerk.allowlist_identifiers.create_async`
- `clerk_backend_api.Clerk.allowlist_identifiers.delete`
- `clerk_backend_api.Clerk.allowlist_identifiers.delete_async`
- `clerk_backend_api.Clerk.allowlist_identifiers.list`
- `clerk_backend_api.Clerk.allowlist_identifiers.list_async`
- `clerk_backend_api.Clerk.api_keys.create_api_key`
- `clerk_backend_api.Clerk.api_keys.create_api_key_async`
- `clerk_backend_api.Clerk.api_keys.delete_api_key`
- `clerk_backend_api.Clerk.api_keys.delete_api_key_async`
- `clerk_backend_api.Clerk.api_keys.get_api_key`
- `clerk_backend_api.Clerk.api_keys.get_api_key_async`
- `clerk_backend_api.Clerk.api_keys.get_api_key_secret`
- `clerk_backend_api.Clerk.api_keys.get_api_key_secret_async`
- `clerk_backend_api.Clerk.api_keys.get_api_keys`
- `clerk_backend_api.Clerk.api_keys.get_api_keys_async`
- `clerk_backend_api.Clerk.api_keys.revoke_api_key`
- `clerk_backend_api.Clerk.api_keys.revoke_api_key_async`
- `clerk_backend_api.Clerk.api_keys.update_api_key`
- `clerk_backend_api.Clerk.api_keys.update_api_key_async`
- `clerk_backend_api.Clerk.api_keys.verify_api_key`
- `clerk_backend_api.Clerk.api_keys.verify_api_key_async`
- `clerk_backend_api.Clerk.authenticate_request_async`
- `clerk_backend_api.Clerk.aws_credentials.create`
- `clerk_backend_api.Clerk.aws_credentials.create_async`
- `clerk_backend_api.Clerk.aws_credentials.delete`
- `clerk_backend_api.Clerk.aws_credentials.delete_async`
- `clerk_backend_api.Clerk.aws_credentials.get`
- `clerk_backend_api.Clerk.aws_credentials.get_async`
- `clerk_backend_api.Clerk.aws_credentials.list`
- `clerk_backend_api.Clerk.aws_credentials.list_async`
- `clerk_backend_api.Clerk.aws_credentials.update`
- `clerk_backend_api.Clerk.aws_credentials.update_async`
- `clerk_backend_api.Clerk.beta_features.update_instance_settings`
- `clerk_backend_api.Clerk.beta_features.update_instance_settings_async`
- `clerk_backend_api.Clerk.beta_features.update_production_instance_domain`
- `clerk_backend_api.Clerk.beta_features.update_production_instance_domain_async`
- `clerk_backend_api.Clerk.billing.cancel_subscription_item`
- `clerk_backend_api.Clerk.billing.cancel_subscription_item_async`
- `clerk_backend_api.Clerk.billing.create_price`
- `clerk_backend_api.Clerk.billing.create_price_async`

This is the list to read before deprecating anything, and the list to read when deciding
what needs better documentation.


## 3. How people actually call it

### Arguments and defaults

**`clerk_backend_api.Clerk`** — 141 calls
- `bearer_auth` set in 134 calls
- `client` set in 1 calls
- `secret_key` set in 1 calls
- `api_key` set in 2 calls
- `debug_logger` set in 1 calls

**`clerk_backend_api.Clerk.authenticate_request`** — 70 calls
- `authenticate_request_options` set in 3 calls
- `options` set in 1 calls
- `bearer_token` set in 2 calls
- _Never overridden by anyone:_ `request`

**`clerk_backend_api.Clerk.users.get`** — 39 calls
- `user_id` set in 38 calls
- _Never overridden by anyone:_ `retries`, `server_url`, `timeout_ms`, `http_headers`

**`clerk_backend_api.security.types.AuthenticateRequestOptions`** — 27 calls
- `authorized_parties` set in 13 calls
- `secret_key` set in 9 calls
- `jwt_key` set in 1 calls
- `accepts_token` set in 7 calls
- `clock_skew_in_ms` set in 7 calls

**`clerk_backend_api.AuthenticateRequestOptions`** — 22 calls
- `authorized_parties` set in 12 calls
- `jwt_key` set in 10 calls
- `secret_key` set in 5 calls
- `accepts_token` set in 1 calls

**`clerk_backend_api.Clerk.users.get_async`** — 15 calls
- `user_id` set in 15 calls
- _Never overridden by anyone:_ `retries`, `server_url`, `timeout_ms`, `http_headers`

**`clerk_backend_api.security.types.RequestState`** — 12 calls
- `status` set in 12 calls
- `token` set in 6 calls (values: `t`×6)
- `payload` set in 6 calls

**`clerk_backend_api.Clerk.sessions.get`** — 8 calls
- `session_id` set in 8 calls
- _Never overridden by anyone:_ `retries`, `server_url`, `timeout_ms`, `http_headers`

**`clerk_backend_api.Clerk.users.get_organization_memberships`** — 8 calls
- `user_id` set in 8 calls
- `limit` set in 1 calls (values: `20`×1)
- `offset` set in 1 calls (values: `0`×1)
- _Never overridden by anyone:_ `retries`, `server_url`, `timeout_ms`, `http_headers`

**`clerk_backend_api.Clerk.users.delete_async`** — 7 calls
- `user_id` set in 7 calls
- _Never overridden by anyone:_ `retries`, `server_url`, `timeout_ms`, `http_headers`

**`clerk_backend_api.Clerk.users.list`** — 6 calls
- `request` set in 3 calls
- _Never overridden by anyone:_ `retries`, `server_url`, `timeout_ms`, `http_headers`

**`clerk_backend_api.Clerk.users.update_metadata`** — 6 calls
- `user_id` set in 6 calls
- `private_metadata` set in 1 calls
- `public_metadata` set in 5 calls
- `unsafe_metadata` set in 4 calls
- _Never overridden by anyone:_ `retries`, `server_url`, `timeout_ms`, `http_headers`


### Workflows — what gets used together

| Used together | Repos |
|---|---:|
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.authenticate_request` | 58 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.users.get` | 31 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.security.types.AuthenticateRequestOptions` | 23 |
| `clerk_backend_api.Clerk.authenticate_request` + `clerk_backend_api.Clerk.users.get` | 20 |
| `clerk_backend_api.AuthenticateRequestOptions` + `clerk_backend_api.Clerk` | 17 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.users.get_async` | 14 |
| `clerk_backend_api.AuthenticateRequestOptions` + `clerk_backend_api.Clerk.authenticate_request` | 13 |
| `clerk_backend_api.Clerk.authenticate_request` + `clerk_backend_api.security.types.AuthenticateRequestOptions` | 13 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.users.delete_async` | 7 |
| `clerk_backend_api.Clerk.users.delete_async` + `clerk_backend_api.Clerk.users.get_async` | 7 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.sessions.get` | 6 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.security.types.RequestState` | 6 |
| `clerk_backend_api.Clerk.users.delete_async` + `clerk_backend_api.security.types.AuthenticateRequestOptions` | 6 |
| `clerk_backend_api.Clerk.users.delete_async` + `clerk_backend_api.security.types.RequestState` | 6 |
| `clerk_backend_api.Clerk.users.get_async` + `clerk_backend_api.security.types.AuthenticateRequestOptions` | 6 |
| `clerk_backend_api.Clerk.users.get_async` + `clerk_backend_api.security.types.RequestState` | 6 |
| `clerk_backend_api.security.types.AuthenticateRequestOptions` + `clerk_backend_api.security.types.RequestState` | 6 |
| `clerk_backend_api.AuthenticateRequestOptions` + `clerk_backend_api.Clerk.users.get` | 6 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.users.get_organization_memberships` | 4 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.security.AuthenticateRequestOptions` | 4 |
| `clerk_backend_api.Clerk.users.get` + `clerk_backend_api.security.types.AuthenticateRequestOptions` | 4 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.users.list` | 4 |
| `clerk_backend_api.AuthenticateRequestOptions` + `clerk_backend_api.authenticate_request` | 4 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.sessions.create` | 4 |
| `clerk_backend_api.Clerk` + `clerk_backend_api.Clerk.sessions.create_token` | 4 |

### Shape of the calling code

| Pattern | Share of usage sites |
|---|---|
| Asynchronous | 185 / 477 (39%) |
| Inside a loop | 9 / 477 (2%) |
| Handles SDK exceptions specifically | 42 / 477 (9%) |
| Catches broad `Exception` only | 168 / 477 (35%) |
| Wrapped in external retry logic | 1 / 477 (0%) |
| In a concurrent construct | 0 / 477 (0%) |
| Client created at module level | 54 / 477 (11%) |

## 4. Documented usage versus real usage

_No official example corpus was configured, so documented-versus-real cannot be computed.
Add the SDK's examples repository to `examples_repos` in the run config._

## 5. The three mandatory slices

Every number above is an aggregate. These three splits are shown always, because
omitting any of them makes the aggregate misleading.

### By SDK version
| Version | Usage sites | Repos |
|---|---:|---:|
| unknown | 220 | 34 |
| 4.2.0 | 173 | 9 |
| 2.2.0 | 117 | 12 |
| 6.0.1 | 56 | 8 |
| 1.8.0 | 56 | 9 |
| 3.3.1 | 48 | 5 |
| 2.0.2 | 45 | 7 |
| 5.0.6 | 41 | 5 |
| 7.0.0 | 40 | 2 |
| 4.1.2 | 30 | 2 |
| 2.1.0 | 21 | 3 |
| 1.7.2 | 19 | 2 |
| 3.0.5 | 17 | 1 |
| 3.1.11 | 16 | 2 |
| 3.0.1 | 16 | 1 |
| 4.0.0 | 13 | 2 |
| 1.6.0 | 12 | 3 |
| 1.1.2 | 11 | 2 |
| 1.4.1 | 10 | 2 |
| 5.0.0 | 9 | 1 |
| 5.0.7 | 8 | 1 |
| 0.5.0a10 | 6 | 1 |
| 3.0.3 | 5 | 1 |
| 1.0.2 | 5 | 1 |
| 3.1.1 | 4 | 1 |
| 3.2.1 | 3 | 1 |

### By authorship
| Authorship | Usage sites | Repos |
|---|---:|---:|
| unknown | 939 | 110 |
| marked_agent | 62 | 12 |

Agent authorship is detected only from explicit markers (commit trailers and known agent bot identities). Most agent-written code carries no marker, and marker stripping is more common in professional repositories, so the marked-agent share is a strict lower bound. 'unknown' is reported as its own band and never folded into 'human'.

### By path class (executed versus peripheral)
| Path class | Usage sites | Repos |
|---|---:|---:|
| executed | 886 | 118 |
| test | 89 | 15 |
| script | 25 | 2 |
| example | 1 | 1 |

## 6. Trend — when surviving usage was introduced

| Quarter | Usage sites introduced | Repos |
|---|---:|---:|
| 2024 Q3 | 6 | 1 |
| 2024 Q4 | 39 | 8 |
| 2025 Q1 | 146 | 28 |
| 2025 Q2 | 253 | 37 |
| 2025 Q3 | 117 | 18 |
| 2025 Q4 | 78 | 14 |
| 2026 Q1 | 221 | 20 |
| 2026 Q2 | 76 | 16 |
| 2026 Q3 | 65 | 11 |

These are **surviving-code trends**: they show when code that still exists today was
written. Usage that was added and later removed does not appear, so a decline means
"less new adoption in surviving code", not necessarily abandonment.

## 7. Who these users are

| Seriousness tier | Repos |
|---|---:|
| T0_experiment | 48 |
| T1_hobby | 47 |
| T2_active | 25 |

Tiers are scored from stars, contributor count, commit activity, and the presence of
tests, CI and deployment configuration. The thresholds are in `dimensions/profile.py`
and deliberately simple, so you can disagree with them explicitly.

**Frameworks present:** fastapi (80), starlette (31), aiohttp (25), flask (20), celery (8), django (7), tornado (5), streamlit (1)
**Most common co-installed packages:** fastapi (79), python-dotenv (74), httpx (70), pydantic (58), uvicorn (50), cryptography (47), pydantic-settings (39), alembic (36), jinja2 (36), pytest (34), requests (33), sqlalchemy (33), openai (32), click (32), anyio (30)
These are raw frequencies with no interpretation. Which of them are competitors,
complements or wrappers is SDK-specific knowledge that belongs in your rule pack, not
in the engine.

## 8. Findings

### 1. authenticate_request without authorized_parties accepts tokens from any origin

- **Severity:** dangerous · **Confidence:** high
- **Occurrences:** 70 across 58 repositories
- **What to change:** api_change

This call verifies a session token but does not restrict which origins may present it. The signature check still passes, so everything works in development and in production - which is exactly why this is easy to miss. A token issued for one origin is accepted when replayed from another.

### 2. Use of an endpoint the SDK marks as deprecated

- **Severity:** advisory · **Confidence:** high
- **Occurrences:** 1 across 1 repositories
- **What to change:** error_message

This endpoint is documented in the SDK source as being deprecated and slated for removal. It still works today, so nothing signals the problem until the removal lands.

### 3. Session verification makes a network call on every request

- **Severity:** advisory · **Confidence:** medium
- **Occurrences:** 70 across 58 repositories
- **What to change:** docs

Without jwt_key this verification fetches the JWKS over the network instead of verifying locally. It is correct, just slower - a latency cost on every authenticated request that never shows up as an error.


## 9. Outlier candidates — for review, not conclusions

These are statistically unusual patterns. **They are not findings.** Pattern-mining
misuse detectors that treat "unusual" as "wrong" achieve 0–11% precision in the
published literature, which is why nothing here is reported as a defect until a human
labels it. Label the ones that are genuinely wrong and each becomes a rule.

| Pattern | Occurrences | Share | 95% interval |
|---|---:|---:|---|
| SDK calls inside a loop (possible N+1 request pattern) | 9 / 477 | 1.9% | 1.0–3.5% |
| clerk_backend_api.Clerk.sessions.get used by only 6 repositories | 6 / 120 | 5.0% | 2.3–10.5% |
| clerk_backend_api.security.types.RequestState used by only 6 repositories | 6 / 120 | 5.0% | 2.3–10.5% |
| clerk_backend_api.authenticate_request used by only 5 repositories | 5 / 120 | 4.2% | 1.8–9.4% |
| clerk_backend_api.Clerk.sessions.create used by only 4 repositories | 4 / 120 | 3.3% | 1.3–8.3% |
| clerk_backend_api.Clerk.sessions.create_token used by only 4 repositories | 4 / 120 | 3.3% | 1.3–8.3% |
| clerk_backend_api.Clerk.users.get_organization_memberships used by only 4 repositories | 4 / 120 | 3.3% | 1.3–8.3% |
| clerk_backend_api.Clerk.users.list used by only 4 repositories | 4 / 120 | 3.3% | 1.3–8.3% |
| clerk_backend_api.security.AuthenticateRequestOptions used by only 4 repositories | 4 / 120 | 3.3% | 1.3–8.3% |
| clerk_backend_api.Clerk.organizations.get used by only 3 repositories | 3 / 120 | 2.5% | 0.9–7.1% |
| clerk_backend_api.Clerk.users.create used by only 3 repositories | 3 / 120 | 2.5% | 0.9–7.1% |
| clerk_backend_api.Clerk.users.update_metadata used by only 3 repositories | 3 / 120 | 2.5% | 0.9–7.1% |
| clerk_backend_api.security.types.VerifyTokenOptions used by only 3 repositories | 3 / 120 | 2.5% | 0.9–7.1% |

Review them with `sdkintel outliers list`, label with `sdkintel outliers label <id> wrong`,
and generate a draft rule with `sdkintel rules scaffold <id>`.

---

## What this report cannot tell you

Honesty section. Every limitation below is measured, not estimated.

- **Receiver resolution.** 1001 usage sites were extracted.
`certain`: 974, `unknown`: 27.
  Only `certain` records are used for conclusions. 3% could not be
  proven to belong to this SDK — usually a client passed in without a type annotation —
  and are counted but never attributed.
- **Parsing.** 413 files parsed, 2 failed to parse and are
  excluded (they are counted here rather than silently dropped).
- **Version certainty.** 22 repositories have no resolvable SDK version.
- **Declared but unused.** 57 repositories list the SDK as a dependency but never
  import it. They are excluded from usage metrics.
- **Retrieval.** 0 repositories could not be retrieved.
  2 vendor a copy of the SDK itself and are excluded, since the SDK's own
  internal calls are not user code.
- **Stale usage.** 28 usage sites reference symbols that do not exist in the
  version the repository pins. These are reported as stale or unexecuted code, never as
  misuse — code that crashes on first run gets fixed before it reaches a public
  repository, so it says nothing about how your SDK is understood.
- **Authorship.** Agent authorship is detected only from explicit markers (commit trailers and known agent bot identities). Most agent-written code carries no marker, and marker stripping is more common in professional repositories, so the marked-agent share is a strict lower bound. 'unknown' is reported as its own band and never folded into 'human'.
- **Trends** are surviving-code trends (see section 6).
- **Documented usage** means the SDK's official example corpus, not its prose
  documentation. Workflows described only in guides are invisible to section 4.
- **Wrapper-mediated usage** is not counted: if someone calls your SDK through a
  framework integration, only direct calls appear here.
- **Surface catalog:** 322-1510 symbols per catalogued version are re-exports of dependency types (typing, httpx). They are not counted as this SDK's surface.
- **Surface catalog:** module __getattr__: some exports are resolved dynamically and are invisible to static analysis

