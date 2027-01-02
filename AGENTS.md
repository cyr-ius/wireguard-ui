# AGENTS.md

Instructions for AI agents operating in this repository.

## Project

- Project name for the `security-review` MCP server: `wireguard-ui`.
- Always use this name in `save_security_report`.

## Session start

At the start of every session, before answering the first message
(even a question), call `get_development_standards` with the technology
`agents` on the `security-review` MCP server and apply it.

## Purpose

This document defines the rules and workflow that AI agents must follow when analyzing, modifying, testing, or deploying this repository.

The objective is to:

- quickly understand the project structure;
- prepare a consistent local development environment;
- apply the required development standards;
- run the appropriate validation checks;
- avoid common dependency and implementation mistakes.

## Agent behavior

Before making any change, AI agents **must**:

1. Read and understand the relevant source files.
2. Identify existing architectural patterns and conventions.
3. Get the development standards of the technologies you touch from the `security-review`
   MCP server (see [Before writing code](#before-writing-code)) and apply them.
4. Make the smallest possible change required.
5. Run the appropriate verification commands.
6. Clearly report performed changes and validation results.

AI agents **must not**:

- introduce new dependencies without justification;
- replace existing technologies or patterns without approval;
- manually modify generated files;
- ignore existing conventions;
- bypass failing validation checks;
- create duplicated implementations when an existing component can be extended.

## Before writing code

- Call `get_development_standards` with the files you are going to change
  (or the technologies of the change).
- Apply these standards. Report any deviation with its reason.
- Do not copy the standards here: the server provides them up to date.
- In case of conflict with the standards of the server, this file wins.

## Security invariants

Never weaken these rules; a change that touches them must keep them true.

- An OIDC account is identified by the (issuer, `sub`) pair only
  (`users.oidc_issuer`, `users.oidc_subject`), never by username or email. A legacy
  account is bound to its `sub` once, and only with `email_verified=true`.
- An OIDC identity never takes over an existing account: an email already in use, or
  the username of a local account, is refused with `403`.
- OIDC `id_token`s are verified with asymmetric algorithms only (RS*, PS*, ES*), never
  the list advertised by the provider as-is; HS* and `none` are refused.
- The OIDC flow is authorization code with PKCE (S256): `state`, `nonce` and
  `code_verifier` are generated and checked server-side (signed `HttpOnly`
  `oidc_flow` cookie), never trusted from the browser. The `id_token` is required and
  verified at every login; userinfo is only used when its `sub` is the same.
- Saved secrets (OIDC client secret, SMTP password) are never returned by the API: it
  only tells whether one is set. A blank value on update keeps the saved secret. An
  `OIDC_*` / `SMTP_*` variable wins over the UI, its field is locked, and its value is
  never written to the database.
- The private key of the server and the keys of the clients are never returned by their
  routes, which only tell whether one is set. Only the configuration of a client (export
  or email, both audited) contains its keys.
- Failed logins are counted per (username, client IP) and per username: after 5
  failures in 15 minutes from one IP, or 50 from all IPs together, the username
  answers `429`, the same way whether the account exists or not.
- Personal access tokens are deleted with their user, in the same transaction, and when
  the password of the user is reset; all of them are refused while
  `API_KEYS_ENABLED=false`. A token cannot create another one.
- An IPv6 client is counted by its /64 network in every rate limit and lockout. A wrong
  current password on a password change counts as a failed login.
- `wg0.conf` is always written with mode `0600`.
- Exporting or emailing a client configuration leaves an audit event.
- A request body is limited to 1 MiB, and every audit field is cut to its column size.
- Every management route (clients, server, users, settings, SMTP, OIDC, audit)
  requires the `admin` role; the last active administrator cannot be deleted,
  deactivated or demoted.
