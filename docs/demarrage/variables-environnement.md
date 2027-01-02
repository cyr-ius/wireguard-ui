# Environment variables

All variables are read by `AppSettings` (`backend/app/config.py`, `pydantic-settings`), either from the environment or from a `.env` file at the repository root. Names are case-insensitive.

## Security / authentication

| Variable                       | Default                     | Description                                                                                                                                                                                                                                                       |
| ------------------------------ | --------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `ADMIN_USERNAME`               | `admin`                     | Username of the administrator account created on first startup.                                                                                                                                                                                                   |
| `ADMIN_EMAIL`                  | `admin@wg.ui`               | Email associated with this account.                                                                                                                                                                                                                               |
| `SECRET_KEY`                   | _(generated automatically)_ | JWT signing key. **Required in production**; if absent, a random key is generated once and persisted in `SECRET_KEY_FILE`. The application refuses to start if this file can be neither read nor created. The sample values of earlier documentation are ignored. |
| `SECRET_KEY_FILE`              | `DATA_DIR/secret_key`       | File holding the generated key (mode `0600`, created atomically so that every worker uses the same key).                                                                                                                                                          |
| `TOKEN_EXPIRE_MINUTES`         | `60`                        | Lifetime of JWT tokens (minutes). Earlier name `ACCESS_TOKEN_EXPIRE_MINUTES` is still read.                                                                                                                                                                       |
| `BCRYPT_ROUNDS`                | `12`                        | bcrypt hashing cost for passwords.                                                                                                                                                                                                                                |
| `JWT_ALGORITHM`                | `HS256`                     | Signing algorithm of session JWTs: `HS256`, `HS384` or `HS512` (any other value is refused at startup).                                                                                                                                                           |
| `RATE_LIMIT_ENABLED`           | `true`                      | Enables per-IP rate limiting on the API.                                                                                                                                                                                                                          |
| `RATE_LIMIT_MAX_REQUESTS`      | `100`                       | Max number of requests per IP on `/api/*` within a fixed window, counted in the database (shared by every worker).                                                                                                                                                |
| `RATE_LIMIT_WINDOW_SECONDS`    | `60`                        | Duration of the window (seconds).                                                                                                                                                                                                                                 |
| `RATE_LIMIT_AUTH_MAX_REQUESTS` | `5`                         | Stricter limit on `/api/auth/login` and `/api/auth/token`, to slow down brute-force attempts.                                                                                                                                                                     |
| `TRUSTED_PROXIES`              | _(empty)_                   | IP/CIDR of trusted reverse proxies, comma-separated (e.g. `172.16.0.0/12`). Required for the `X-Forwarded-For`/`X-Forwarded-Proto` headers to be taken into account — see the box below.                                                                          |

!!! danger "TRUSTED_PROXIES behind a reverse proxy"
Without this variable set, two side effects appear behind a TLS reverse proxy:

    - the session cookie is not marked `Secure` (the TLS proxy is not detected);
    - rate limiting groups **all** clients under the proxy's IP, which can block everyone after a few requests.

## API / Application

| Variable                | Default       | Description                                                                                                                                                                                                                                                                                           |
| ----------------------- | ------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `LOG_LEVEL`             | `INFO`        | Log level (`DEBUG`, `INFO`, `WARNING`…).                                                                                                                                                                                                                                                              |
| `APP_VERSION`           | `Development` | Version displayed by the application.                                                                                                                                                                                                                                                                 |
| `SWAGGER_ENABLED`       | `false`       | Exposes `/api/docs` (self-hosted Swagger UI) and `/api/openapi.json`.                                                                                                                                                                                                                                 |
| `API_KEYS_ENABLED`      | `true`        | Enables Personal Access Tokens (PAT). With `false`, their creation is hidden and every token is refused, already issued ones included.                                                                                                                                                                |
| `UPDATE_CHECK_ENABLED`  | `true`        | Looks for a newer release on GitHub from the About page (outbound call).                                                                                                                                                                                                                              |
| `AUDIT_MAX_EVENTS`      | `10000`       | Max number of events kept in the audit log (oldest ones purged beyond this).                                                                                                                                                                                                                          |
| `AUDIT_RETENTION_DAYS`  | `90`          | Audit log retention duration, in days.                                                                                                                                                                                                                                                                |
| `AUDIT_SYSLOG_HOST`     | —             | Also sends every audit event to this syslog server (facility `auth`, one JSON line per event: time, action, actor, target, details, IP, success). Empty: not sent.                                                                                                                                    |
| `AUDIT_SYSLOG_PORT`     | —             | Port of the syslog server. Empty: `6514` with `tls`, `514` with `udp` and `tcp`.                                                                                                                                                                                                                      |
| `AUDIT_SYSLOG_PROTOCOL` | `udp`         | `udp` or `tcp` (clear text; messages framed by a line feed with `tcp`), or `tls` (RFC 5425: encrypted, the certificate and host name of the server are always checked, TLS 1.2 minimum). An unreachable or untrusted server never delays a request; the audit log in the database is kept either way. |
| `AUDIT_SYSLOG_CA_FILE`  | —             | With `tls`: CA (PEM) that signs the certificate of the syslog server. Empty: the CAs of the system.                                                                                                                                                                                                   |

## Database

| Variable        | Default                                                     | Description                                                                                                                                                                                                   |
| --------------- | ----------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `DATABASE_URL`  | `sqlite+aiosqlite:////var/lib/wireguard-ui/wireguard_ui.db` | Async SQLAlchemy connection URL. Also accepts a raw path, a `sqlite:///` URL, or `postgres://`/`postgresql://` (automatically converted to the async `asyncpg` driver). Earlier name `DB_PATH` is still read. |
| `DATA_DIR`      | `/var/lib/wireguard-ui`                                     | Application data directory (default DB, generated secret key).                                                                                                                                                |
| `DATABASE_ECHO` | `false`                                                     | Logs every SQL statement (debugging only: the logs then contain query parameters). Earlier name `DB_ECHO` is still read.                                                                                      |

## WireGuard

| Variable       | Default | Description                                                                                                                                 |
| -------------- | ------- | ------------------------------------------------------------------------------------------------------------------------------------------- |
| `WG_AUTOSTART` | `true`  | Automatically starts the WireGuard service when the application launches (see [lifespan](../architecture/backend.md#4-lifecycle-lifespan)). |

## OIDC

A variable that is set wins over the value saved in the _OIDC_ page, whose field is then shown locked with the name of the variable. An empty variable counts as not set. The client secret is never returned by the API, whether it comes from the environment or the UI.

| Variable                        | Default | Description                                                           |
| ------------------------------- | ------- | --------------------------------------------------------------------- |
| `OIDC_ENABLED`                  | —       | Enables sign-in through the identity provider (`true`/`false`).       |
| `OIDC_ONLY`                     | —       | Refuses local password logins (`true`/`false`); needs OIDC on.        |
| `OIDC_ISSUER`                   | —       | Issuer URL, used for discovery (`/.well-known/openid-configuration`). |
| `OIDC_CLIENT_ID`                | —       | Client ID registered at the provider.                                 |
| `OIDC_CLIENT_SECRET`            | —       | Client secret. Never stored in the database when set here.            |
| `OIDC_REDIRECT_URI`             | —       | Callback URL, e.g. `https://wg.example.com/auth/callback`.            |
| `OIDC_POST_LOGOUT_REDIRECT_URI` | —       | Where the provider sends the user back after logout.                  |
| `OIDC_SCOPE`                    | —       | Requested scopes, e.g. `openid profile email`.                        |

## Email (SMTP)

Same rule as OIDC: a variable that is set wins over the _SMTP_ page, whose field is shown locked.

| Variable        | Default | Description                                                                                |
| --------------- | ------- | ------------------------------------------------------------------------------------------ |
| `SMTP_HOST`     | —       | SMTP server.                                                                               |
| `SMTP_PORT`     | —       | SMTP port (1-65535).                                                                       |
| `SMTP_USERNAME` | —       | Login of the SMTP account.                                                                 |
| `SMTP_PASSWORD` | —       | Password of the SMTP account. Never stored in the database nor returned by the API.        |
| `SMTP_SECURITY` | —       | `none`, `starttls` (STARTTLS, usually port 587) or `tls` (implicit TLS, usually port 465). |
| `SMTP_FROM`     | —       | Sender address of the emails. The earlier name `MAIL_FROM` is still read.                  |

`MAIL_NAME`, documented by earlier releases, was never applied and is ignored: set the sender name in the _SMTP_ page.

## Outbound proxy

Outbound calls (OIDC discovery and tokens, GitHub release check) go through the standard proxy variables, read as they are (no prefix). The SMTP connection does not use them.

| Variable      | Default | Description                                                        |
| ------------- | ------- | ------------------------------------------------------------------ |
| `HTTP_PROXY`  | —       | Proxy of `http://` calls, e.g. `http://proxy.lan:3128`.            |
| `HTTPS_PROXY` | —       | Proxy of `https://` calls.                                         |
| `NO_PROXY`    | —       | Comma-separated hosts or domains reached directly, e.g. `idp.lan`. |

## TLS

Serve HTTPS from the container itself, without a reverse proxy (Docker image only: read by `docker/entrypoint.sh`).

| Variable        | Default | Description                                                                                       |
| --------------- | ------- | ------------------------------------------------------------------------------------------------- |
| `TLS_CERTFILE`  | —       | Certificate (PEM, with its chain). Set together with `TLS_KEYFILE` to serve HTTPS on port 8000.   |
| `TLS_KEYFILE`   | —       | Private key (PEM) of the certificate.                                                             |
| `TLS_CLIENT_CA` | —       | CA (PEM) that must sign the client certificates: every client must then present one (mutual TLS). |

## System settings (Docker host)

These `sysctl` are not application variables but must be enabled on the container for WireGuard to work:

| Sysctl                               | Role                                                              |
| ------------------------------------ | ----------------------------------------------------------------- |
| `net.ipv4.ip_forward=1`              | Required to relay (route) peer traffic to the main interface.     |
| `net.ipv4.conf.all.src_valid_mark=1` | Required for source validation after packet marking by WireGuard. |
