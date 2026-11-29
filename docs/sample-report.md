> Historical local scan; no new extraction was run. Literal argument values omitted. Documentation revision/offsets and dependency versions were not recorded.

# How `clerk-backend-api` is used

_Generated historical scan replay_

Across **119 repositories** that genuinely import it, out of 181 that declare a dependency on it.

| | |
|---|---:|
| Call sites found | 544 |
| Unresolved (never counted) | 12 |
| Documented calls, from the library's own examples | 535 |
| Carrying an AI-agent commit marker | 34 |

Documentation snapshot: `unrecorded` (`unrecorded`).
Version matching is not enabled. Differences may reflect different library versions.

These are differences from captured examples, not findings of incorrect API usage.

## Where real usage and the documentation disagree

### `clerk_backend_api.security.types.AuthenticateRequestOptions`

25 repositories, 34 calls.

- **accepts_token** — documented, rarely passed (7 of 34 calls)
- **secret_key** — passed, never documented (9 of 34 calls)

Every argument, documented and real:

| argument | in docs | in real code |
|---|---:|---:|
| `authorized_parties` | 2/4 | 14/34 (41%) |
| `secret_key` | 0/4 | 9/34 (26%) |
| `accepts_token` | 2/4 | 7/34 (21%) |
| `clock_skew_in_ms` | 0/4 | 7/34 (21%) |
| `jwt_key` | 0/4 | 1/34 (3%) |

> Read this table rather than only the flags above. The tool knows what the documentation shows, not which options are important — an omitted security option and an omitted debug flag look identical to it.

### `clerk_backend_api.Clerk.users.create`

3 repositories, 4 calls.

- **request** — passed, never documented (1 of 4 calls)

Every argument, documented and real:

| argument | in docs | in real code |
|---|---:|---:|
| `email_address` | 1/1 | 3/4 (75%) |
| `password` | 1/1 | 3/4 (75%) |
| `skip_password_checks` | 1/1 | 2/4 (50%) |
| `external_id` | 1/1 | 1/4 (25%) |
| `first_name` | 1/1 | 1/4 (25%) |
| `last_name` | 1/1 | 1/4 (25%) |
| `legal_accepted_at` | 1/1 | 1/4 (25%) |
| `request` | 0/1 | 1/4 (25%) |
| `backup_codes` | 1/1 | 0/4 (0%) |
| `banned` | 1/1 | 0/4 (0%) |
| `bypass_client_trust` | 1/1 | 0/4 (0%) |
| `create_organization_enabled` | 1/1 | 0/4 (0%) |
| `create_organizations_limit` | 1/1 | 0/4 (0%) |
| `created_at` | 1/1 | 0/4 (0%) |
| `delete_self_enabled` | 1/1 | 0/4 (0%) |
| `email_address_identification_status` | 1/1 | 0/4 (0%) |
| `locale` | 1/1 | 0/4 (0%) |
| `locked` | 1/1 | 0/4 (0%) |
| `password_digest` | 1/1 | 0/4 (0%) |
| `password_hasher` | 1/1 | 0/4 (0%) |
| `phone_number` | 1/1 | 0/4 (0%) |
| `phone_number_identification_status` | 1/1 | 0/4 (0%) |
| `private_metadata` | 1/1 | 0/4 (0%) |
| `public_metadata` | 1/1 | 0/4 (0%) |
| `skip_legal_checks` | 1/1 | 0/4 (0%) |
| `skip_password_requirement` | 1/1 | 0/4 (0%) |
| `skip_user_requirement` | 1/1 | 0/4 (0%) |
| `totp_secret` | 1/1 | 0/4 (0%) |
| `unsafe_metadata` | 1/1 | 0/4 (0%) |
| `username` | 1/1 | 0/4 (0%) |
| `web3_wallet` | 1/1 | 0/4 (0%) |

> Read this table rather than only the flags above. The tool knows what the documentation shows, not which options are important — an omitted security option and an omitted debug flag look identical to it.

## Used, but no example shows it

| symbol | repositories | calls |
|---|---:|---:|
| `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | 30 | 38 |
| `clerk_backend_api.AuthenticateRequestOptions` | 20 | 22 |
| `clerk_backend_api.Clerk.users.get_async` | 14 | 15 |
| `clerk_backend_api.Clerk.users.delete_async` | 7 | 7 |
| `clerk_backend_api.security.types.RequestState` | 6 | 12 |
| `clerk_backend_api.authenticate_request` | 5 | 5 |
| `clerk_backend_api.security.AuthenticateRequestOptions` | 4 | 5 |
| `clerk_backend_api.Clerk.sessions.verify_session` | 3 | 3 |

## Documented, never used

215 documented symbols appear in no repository in this corpus. Read this as a candidate list, not a conclusion: a generated SDK documents its entire surface, and a small corpus will not exercise all of it.

| symbol | doc mentions |
|---|---:|
| `clerk_backend_api.Clerk.miscellaneous.get_public_interstitial` | 7 |
| `clerk_backend_api.Clerk.users.set_profile_image` | 3 |
| `clerk_backend_api.Clerk.email_addresses.get_async` | 2 |
| `clerk_backend_api.httpclient.AsyncHttpClient.send` | 2 |
| `clerk_backend_api.httpclient.AsyncHttpClient.build_request` | 2 |
| `clerk_backend_api.CustomClient` | 2 |
| `clerk_backend_api.CreateActorTokenRequestBody` | 1 |
| `clerk_backend_api.CreateActorTokenActor` | 1 |
| `clerk_backend_api.Clerk.actor_tokens.revoke` | 1 |
| `clerk_backend_api.Clerk.admin_portal_link_tokens.create_admin_portal_link_token` | 1 |
| `clerk_backend_api.Clerk.admin_portal_link_tokens.revoke_admin_portal_link_token` | 1 |
| `clerk_backend_api.Clerk.agent_tasks.create` | 1 |
| `clerk_backend_api.Clerk.agent_tasks.revoke` | 1 |
| `clerk_backend_api.Clerk.allowlist_identifiers.list` | 1 |
| `clerk_backend_api.Clerk.allowlist_identifiers.create` | 1 |
| `clerk_backend_api.Clerk.allowlist_identifiers.delete` | 1 |
| `clerk_backend_api.Clerk.api_keys.create_api_key` | 1 |
| `clerk_backend_api.Clerk.api_keys.get_api_keys` | 1 |
| `clerk_backend_api.Clerk.api_keys.get_api_key` | 1 |
| `clerk_backend_api.Clerk.api_keys.update_api_key` | 1 |

## Source evidence

Links use the analysed snapshot and source-file line, not the blame introduction commit.

| source | symbol | call site |
|---|---|---|
| wild | `clerk_backend_api.Clerk.organizations.create` | [Abraham599/plivo:39](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L39) |
| wild | `clerk_backend_api.Clerk.organizations.delete_organization` | [Abraham599/plivo:55](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L55) |
| wild | `clerk_backend_api.Clerk.organization_memberships.create` | [Abraham599/plivo:87](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L87) |
| wild | `clerk_backend_api.Clerk.users.get_organization_memberships` | [Abraham599/plivo:111](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L111) |
| wild | `clerk_backend_api.Clerk.organizations.get` | [Abraham599/plivo:171](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L171) |
| wild | `clerk_backend_api.Clerk.organizations.update` | [Abraham599/plivo:203](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L203) |
| wild | `clerk_backend_api.Clerk.organizations.delete` | [Abraham599/plivo:222](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L222) |
| wild | `clerk_backend_api.Clerk.users.get_organization_memberships` | [Abraham599/plivo:247](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L247) |
| wild | `clerk_backend_api.Clerk.organization_memberships.update` | [Abraham599/plivo:254](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L254) |
| wild | `clerk_backend_api.Clerk.users.get_organization_memberships` | [Abraham599/plivo:274](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L274) |
| wild | `clerk_backend_api.Clerk.organization_memberships.delete` | [Abraham599/plivo:281](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/clerk_service.py#L281) |
| wild | `clerk_backend_api.Clerk` | [Abraham599/plivo:87](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L87) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [Abraham599/plivo:127](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L127) |
| wild | `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | [Abraham599/plivo:129](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L129) |
| wild | `clerk_backend_api.Clerk.users.get` | [Abraham599/plivo:151](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L151) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [Abraham599/plivo:174](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L174) |
| wild | `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | [Abraham599/plivo:176](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L176) |
| wild | `clerk_backend_api.Clerk.users.get` | [Abraham599/plivo:196](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L196) |
| wild | `clerk_backend_api.Clerk.users.get_user_list` | [Abraham599/plivo:498](https://github.com/Abraham599/plivo/blob/c8b88d7278f69dd68e5c9fb31ee373c9f53756e1/backend/main.py#L498) |
| wild | `clerk_backend_api.Clerk` | [Aditya-Sakpal/FinQ_Backend:14](https://github.com/Aditya-Sakpal/FinQ_Backend/blob/6ad1c8089df8c6f01813011c18f8d2abcdb3883b/app/middleware/clerk_middleware.py#L14) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [Aditya-Sakpal/FinQ_Backend:26](https://github.com/Aditya-Sakpal/FinQ_Backend/blob/6ad1c8089df8c6f01813011c18f8d2abcdb3883b/app/middleware/clerk_middleware.py#L26) |
| wild | `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | [Aditya-Sakpal/FinQ_Backend:28](https://github.com/Aditya-Sakpal/FinQ_Backend/blob/6ad1c8089df8c6f01813011c18f8d2abcdb3883b/app/middleware/clerk_middleware.py#L28) |
| wild | `clerk_backend_api.Clerk` | [AltaOfficial/Practium:28](https://github.com/AltaOfficial/Practium/blob/2eeb76c0f3a6d7128181a3898047d96c28aea18f/backend/app.py#L28) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [AltaOfficial/Practium:35](https://github.com/AltaOfficial/Practium/blob/2eeb76c0f3a6d7128181a3898047d96c28aea18f/backend/app.py#L35) |
| wild | `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | [AltaOfficial/Practium:35](https://github.com/AltaOfficial/Practium/blob/2eeb76c0f3a6d7128181a3898047d96c28aea18f/backend/app.py#L35) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [AltaOfficial/Practium:41](https://github.com/AltaOfficial/Practium/blob/2eeb76c0f3a6d7128181a3898047d96c28aea18f/backend/app.py#L41) |
| wild | `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | [AltaOfficial/Practium:41](https://github.com/AltaOfficial/Practium/blob/2eeb76c0f3a6d7128181a3898047d96c28aea18f/backend/app.py#L41) |
| wild | `clerk_backend_api.Clerk` | [Altech001/LucosmsOffical:23](https://github.com/Altech001/LucosmsOffical/blob/53c437b9f7710e37bbf35678001eacca65183363/routes/auth.py#L23) |
| wild | `clerk_backend_api.Clerk.sessions.get_session` | [Altech001/LucosmsOffical:49](https://github.com/Altech001/LucosmsOffical/blob/53c437b9f7710e37bbf35678001eacca65183363/routes/auth.py#L49) |
| wild | `clerk_backend_api.Clerk.sessions.get` | [Altech001/LucosmsOffical:67](https://github.com/Altech001/LucosmsOffical/blob/53c437b9f7710e37bbf35678001eacca65183363/routes/auth.py#L67) |
| wild | `clerk_backend_api.Clerk.users.get` | [Altech001/LucosmsOffical:73](https://github.com/Altech001/LucosmsOffical/blob/53c437b9f7710e37bbf35678001eacca65183363/routes/auth.py#L73) |
| wild | `clerk_backend_api.Clerk.users.get` | [Altech001/LucosmsOffical:114](https://github.com/Altech001/LucosmsOffical/blob/53c437b9f7710e37bbf35678001eacca65183363/routes/auth.py#L114) |
| wild | `clerk_backend_api.Clerk` | [Anas-github-acc/spreadhub-v2:13](https://github.com/Anas-github-acc/spreadhub-v2/blob/087f4b6067b7b2e0a689cfa75f2df0f9599ef434/backend/app/auth/clerkClient.py#L13) |
| wild | `clerk_backend_api.Clerk` | [AristaLabs/smeme:193](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/account_delete.py#L193) |
| wild | `clerk_backend_api.Clerk.users.delete_async` | [AristaLabs/smeme:195](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/account_delete.py#L195) |
| wild | `clerk_backend_api.Clerk` | [AristaLabs/smeme:210](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/clerk_auth.py#L210) |
| wild | `clerk_backend_api.Clerk.users.get_async` | [AristaLabs/smeme:212](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/clerk_auth.py#L212) |
| wild | `clerk_backend_api.security.AuthenticateRequestOptions` | [AristaLabs/smeme:393](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/clerk_auth.py#L393) |
| wild | `clerk_backend_api.security.authenticate_request_async` | [AristaLabs/smeme:397](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/clerk_auth.py#L397) |
| wild | `clerk_backend_api.security.AuthenticateRequestOptions` | [AristaLabs/smeme:414](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/clerk_auth.py#L414) |
| wild | `clerk_backend_api.security.authenticate_request_async` | [AristaLabs/smeme:418](https://github.com/AristaLabs/smeme/blob/92a2c9365c221a1edb7645f4d2d91eea9a4b68c1/smeme/auth/clerk_auth.py#L418) |
| wild | `clerk_backend_api.Clerk` | [BSd3v/dash-auth-plus:230](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L230) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [BSd3v/dash-auth-plus:499](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L499) |
| wild | `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | [BSd3v/dash-auth-plus:501](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L501) |
| wild | `clerk_backend_api.Clerk.sessions.revoke` | [BSd3v/dash-auth-plus:507](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L507) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [BSd3v/dash-auth-plus:655](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L655) |
| wild | `clerk_backend_api.jwks_helpers.AuthenticateRequestOptions` | [BSd3v/dash-auth-plus:657](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L657) |
| wild | `clerk_backend_api.Clerk.sessions.get` | [BSd3v/dash-auth-plus:664](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L664) |
| wild | `clerk_backend_api.Clerk.users.get` | [BSd3v/dash-auth-plus:665](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L665) |
| wild | `clerk_backend_api.Clerk.authenticate_request` | [BSd3v/dash-auth-plus:693](https://github.com/BSd3v/dash-auth-plus/blob/1c5cc0e388148eba8e7f7575deed3ffaf3277c7e/dash_auth_plus/clerk_auth.py#L693) |

At most 50 call sites are shown; the SQLite database contains the complete corpus.

## What this cannot tell you

- **12 call sites could not be resolved** and are excluded from every number above. A receiver that cannot be traced back to the library is never credited to it.
- **The yardstick is the library's own examples.** If they are thin, or a pattern in them is missed, the undocumented list gets longer and this is indistinguishable from the library genuinely lacking documentation.
- **Severity is not measured.** An argument passed by half of callers may be a security control or a formatting preference; nothing here can tell.
- **Agent authorship is a lower bound.** It counts explicit commit markers only, and most agent-written code carries none. The other side is reported as unmarked, never as human.
- Notebooks are not parsed in this version.

### Problems during the run

| stage | kind | count |
|---|---|---:|
| canon | unparseable_snippet | 44 |
| fetch | clone_failed | 1 |
| fetch | scan_failed | 1 |
| find | source_failed | 1 |
