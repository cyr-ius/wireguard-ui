# Authentication & security

WireGuard UI accepts **three** authentication modes simultaneously, resolved in this order by the `get_current_user` dependency (`backend/app/auth.py`):

1. **Session cookie** (`access_token`, JWT, HttpOnly) — used by the Angular frontend (SPA).
2. **`Authorization: Bearer <JWT>` header** — OAuth2 password flow (`/api/auth/token`), mainly for Swagger UI.
3. **`Authorization: Bearer <PAT>` header** (`wgui_pat_...` prefix) — for third-party integrations / scripts.

```mermaid
flowchart TD
    Req["Incoming request"] --> HasCookie{"access_token cookie?"}
    HasCookie -->|yes| JWT1[Decode JWT]
    HasCookie -->|no| HasBearer{"Bearer header?"}
    HasBearer -->|"wgui_pat_..."| PAT["resolve_user_from_pat()"]
    HasBearer -->|JWT| JWT2[Decode JWT]
    HasBearer -->|absent| E401["401 Not authenticated"]
    JWT1 --> User[Resolved user]
    JWT2 --> User
    PAT --> User
    User --> AdminCheck{"Admin route?"}
    AdminCheck -->|yes, without admin role| E403["403 Admin privileges required"]
    AdminCheck -->|ok| Handler["Router handler"]
```

## Local login

`POST /api/auth/login` (or `/token` for the Swagger OAuth2 flow):

1. `local_login_allowed(db)` checks that **OIDC-only** mode is not active — otherwise `403`.
2. `authenticate_user(db, username, password)`: rejects `auth_source == "oidc"` accounts (no local password) and verifies the password via `verify_password`.
3. `create_access_token(user)` signs a JWT (`HS256`, `SECRET_KEY`, `TOKEN_EXPIRE_MINUTES` expiration). Its `sid` claim carries the user's session secret (`users.fs_uniquifier`), checked again on every request: logout, a password change or a password reset renews it, which revokes at once every JWT issued before (the session changing its password gets a new cookie).
4. `set_auth_cookies()` sets two cookies:
   - `access_token` — **HttpOnly**, `SameSite=Lax`, `Secure` if the request is HTTPS (detected via `TRUSTED_PROXIES`/`X-Forwarded-Proto`).
   - `csrf_token` — JS-readable, random value independent of the JWT.
5. Every attempt (successful or not) is logged (`auth.login` / `auth.login_failed`).

### Password hashing

- `bcrypt`, with a configurable cost (`BCRYPT_ROUNDS`, default 12).
- SHA-256 + base64 pre-hash of the password before `bcrypt` (`_bcrypt_input`), to work around bcrypt's 72-byte limit without silently truncating long passwords.
- `verify_password()` remains compatible with older "raw" bcrypt hashes (without the SHA-256 pre-hash), so as not to invalidate existing passwords after a hashing scheme migration.

## CSRF protection

Double-submit cookie: for any unsafe method (`POST`/`PUT`/`PATCH`/`DELETE`) on a `/api/*` route authenticated **by cookie**, `CsrfMiddleware` requires the `X-CSRF-Token` header to exactly match (`secrets.compare_digest`) the `csrf_token` cookie. Requests authenticated only by a `Bearer` header (no session cookie) are not affected — they are not vulnerable to CSRF.

## Rate limiting

`RateLimitMiddleware` applies a per-IP fixed window (`services/rate_limit.py`) on every `/api/*` route (except `/api/health`):

- Global threshold: `RATE_LIMIT_MAX_REQUESTS` requests / `RATE_LIMIT_WINDOW_SECONDS`.
- Stricter threshold on `/api/auth/login` and `/api/auth/token`: `RATE_LIMIT_AUTH_MAX_REQUESTS` (lower, to slow down brute-force attempts).
- The IP used is the one resolved by `client_ip(request)` (`proxy.py`), which only trusts `X-Forwarded-For` if the caller is listed in `TRUSTED_PROXIES`.

!!! note "Shared counters"
The counters are stored in the `rate_limit_counters` table and updated by one atomic upsert (`INSERT … ON CONFLICT DO UPDATE … RETURNING`) per request: every Uvicorn worker, and every replica sharing a PostgreSQL database, counts the same requests. Counters of finished windows are deleted as new windows start.

## Account lockout

On top of the per-IP limit, `authenticate_user()` (`services/auth.py`) counts the failed logins of each username twice, in the same `rate_limit_counters` table:

- **per (username, client IP) pair** (key `lockout-ip:<username hash>:<ip>`): after **5 failures in a 15-minute window**, the username is locked for that IP only. An attacker can no longer keep the account owner from logging in from another address;
- **per username, all IPs together** (key `lockout:<username>`): after **50 failures in the window**, the username is locked for everyone, against a brute force spread over many addresses.

Once locked, every login is refused with `429 Too Many Requests` and a `Retry-After` header until the window ends, even with the right password. A successful login resets the counter of its (username, IP) pair, not the username one.

- Unknown usernames are counted and locked the same way: the answer never tells whether an account exists.
- An IPv6 client is counted by its `/64` network, here and in the per-IP limit: it can change address at will inside it.
- A wrong current password on `/change-password` is counted the same way.
- The lock applies even when `RATE_LIMIT_ENABLED=false`.
- `wireguard-ui-cli reset-password <user>` lifts the lock of the account it resets.

## Security headers

`SecurityHeadersMiddleware` adds to every response: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, a restrictive `Permissions-Policy`, `Strict-Transport-Security`, and a strict **Content-Security-Policy** (`frame-ancestors 'none'`, no external CDN — Swagger UI and the fonts are self-hosted for this reason).

The CSP allows no inline script nor style (`'unsafe-inline'`):

- `script-src 'self'`: the Angular production build does not inline critical CSS (its loader is an inline script) and Swagger UI starts from `static/swagger/swagger-init.js`.
- `style-src 'self' 'nonce-…'`: a random nonce is drawn for every response. The SPA route puts it in place of the `__CSP_NONCE__` marker of `index.html` (the `ngCspNonce` attribute of `<app-root>`, copied by the build onto its inline `<style>`); Angular applies it to the `<style>` elements it adds for component styles. `index.html` is served with `Cache-Control: no-store`.

## OIDC (Single Sign-On)

_Authorization code_ flow, implemented in `services/oidc.py`:

1. The frontend fetches the public config (`GET /api/oidc/config`), which includes the `authorization`/`end_session` endpoints resolved via the **discovery document** (`{issuer}/.well-known/openid-configuration`). This document and the JWKS are cached for 5 minutes (a failure for 10 seconds), so anonymous visitors do not make the server call the provider each time; an unknown `kid` reloads the JWKS.
2. `POST /api/oidc/authorize` (`start_authorization()`) generates the `state`, the `nonce` and the PKCE `code_verifier` **server-side**, stores them in a signed `HttpOnly` cookie (`oidc_flow`, path `/api/oidc`, 10 minutes) and returns the authorization URL (`response_type=code`, `code_challenge` with `S256`). The flow is not configurable.
3. The user is redirected to the IdP, and returns to `/auth/callback?code=...&state=...`.
4. `POST /api/oidc/callback` (`code` + `state`) → `read_flow()` refuses (`400`) a missing, expired or forged flow cookie or a different `state` (login CSRF, code injection), then `exchange_code()`:
   - Exchanges the `code` and the `code_verifier` for a set of tokens at the `token_endpoint` (client authentication method negotiated automatically: `client_secret_basic`, `client_secret_post`, or `none`, based on `token_endpoint_auth_methods_supported`).
   - **Cryptographically verifies** the `id_token`, required at every login, with `verify_id_token()` and PyJWT (JWKS key chosen by `kid`, audience, issuer, expiry, asymmetric algorithms only: RS/PS/ES — HS* and `none` are refused); the `nonce` must match the one of the flow. Without an `id_token` (for example when `openid` is missing from the scope), the login is refused.
   - Then reads the profile from the **userinfo endpoint**, if there is one, and refuses it when its `sub` differs from the one of the `id_token`.
5. `find_or_create_user()` provisions the user:
   - An OIDC account is identified by the **(issuer, `sub`)** pair only (`oidc_issuer`, `oidc_subject` columns), never by username or email, which many IdPs let users change.
   - **Legacy accounts** (created before this binding) are bound to their `sub` once, at their first login, only if the IdP asserts `email_verified=true` and the email matches. Without a verified email, the user gets a new account (with a suffixed username) or a `403` if the email is already taken: an administrator then has to move the roles by hand.
   - **Anti-spoofing**: `account_conflict()` refuses (`403`) to provision an OIDC identity whose email matches any existing account, or whose username matches a **local** account — prevents a compromised or misconfigured IdP from taking over the local admin account.
   - Otherwise, creates a new `auth_source="oidc"` user with the default `user` role, an unusable random local password (hashed `uuid4().hex`), and a unique username (`generate_unique_username`).
   - On every subsequent login, `sync_oidc_user()` resynchronizes `first_name`/`last_name`/`email` from the claims (the email is only updated if it's free, so as not to violate the uniqueness constraint).
6. A standard application JWT is then issued exactly as for a local login.

**OIDC-only mode** (`OidcSettings.oidc_only=True`): completely disables `/api/auth/login` and `/api/auth/token` (`local_login_allowed()` returns `False`). Cannot be enabled without `enabled=True` also being set (checked API-side).

## Personal Access Tokens (PAT)

- Each user manages their own tokens (`/api/pat`, no admin restriction), can be globally disabled via `API_KEYS_ENABLED`. With `false`, every token is refused, already issued ones included. Deleting a user, or resetting their password (administrator or CLI), deletes their tokens.
- A token cannot create another token: this needs a login session.
- Format: `wgui_pat_<32 random bytes, URL-safe base64>`.
- Only the **SHA-256 hash** is stored (`token_hash`) — the raw token is **never** retrievable after creation (`PatCreateResponse`).
- Available durations: `7d`, `30d`, `90d`, `1y`, `unlimited`.
- `resolve_user_from_pat()` checks non-expiration and non-revocation on every request, and updates `last_used_at`.

## Administrator accounts — safeguards

To never end up without an active administrator, several checks apply (`services/users.py`):

- Impossible to delete **your own** account (`users.py`, `delete_user`).
- Impossible to deactivate, delete, or remove the `admin` role from the **last** active administrator (`ensure_not_last_active_admin` / dedicated logic in `update_user`).

## Audit log

Every sensitive action (login, failed login, logout, password change, client/server/settings/user CRUD, export or email of a client configuration, PAT management) is logged via `services/audit.py`, with source IP, actor, target, and success/failure. Configurable retention (`AUDIT_RETENTION_DAYS`, `AUDIT_MAX_EVENTS`) — see [Routers → `audit.py`](routers.md#auditpy-apiaudit-admin-read-only).
