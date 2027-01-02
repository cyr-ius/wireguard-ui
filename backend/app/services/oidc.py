"""OIDC business logic: discovery, token exchange, user provisioning."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import logging
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode

import jwt
from anyio import to_thread
from pydantic import SecretStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..auth import SECRET_KEY
from ..config import app_settings
from ..exceptions import BadRequestError, ForbiddenError, UnauthorizedError, UpstreamError
from ..models import OidcSettings, Role, User
from ..schemas import OidcSettingsResponse, OidcSettingsUpdate
from . import http
from .passwords import hash_password

logger = logging.getLogger(__name__)

AUTH_SOURCE_LOCAL = "local"
AUTH_SOURCE_OIDC = "oidc"

OIDC_DEFAULT: dict[str, Any] = {
    "enabled": False,
    "oidc_only": False,
    "issuer": "",
    "client_id": "",
    "client_secret": "",
    "redirect_uri": "",
    "post_logout_redirect_uri": "",
    "response_type": "code",
    "scope": "openid profile email",
}

# Model field → environment variable that, when set, wins over the saved value.
OIDC_ENV_VARIABLES: dict[str, str] = {
    "enabled": "OIDC_ENABLED",
    "oidc_only": "OIDC_ONLY",
    "issuer": "OIDC_ISSUER",
    "client_id": "OIDC_CLIENT_ID",
    "client_secret": "OIDC_CLIENT_SECRET",
    "redirect_uri": "OIDC_REDIRECT_URI",
    "post_logout_redirect_uri": "OIDC_POST_LOGOUT_REDIRECT_URI",
    "scope": "OIDC_SCOPE",
}

# Short-lived, signed, HttpOnly cookie carrying the state, nonce and PKCE
# code_verifier between /authorize and /callback (never exposed to scripts).
OIDC_FLOW_COOKIE = "oidc_flow"
OIDC_FLOW_TTL = timedelta(minutes=10)
_OIDC_FLOW_PURPOSE = "oidc_flow"

# id_tokens are verified against the provider's public JWKS keys, so only
# asymmetric algorithms are acceptable: HMAC (HS*) or "none" would let a token
# signed with the public key itself pass (algorithm confusion).
ASYMMETRIC_ID_TOKEN_ALGORITHMS: tuple[str, ...] = (
    "RS256",
    "RS384",
    "RS512",
    "PS256",
    "PS384",
    "PS512",
    "ES256",
    "ES384",
    "ES512",
)


def _normalize_issuer(issuer: str) -> str:
    """Strip trailing slash from issuer URL."""
    return issuer.rstrip("/")


def discovery_url(issuer: str) -> str:
    """Return the OIDC discovery document URL for the given issuer."""
    return f"{_normalize_issuer(issuer)}/.well-known/openid-configuration"


def build_token_request(
    discovery: dict[str, Any], settings: OidcSettings, code: str, code_verifier: str
) -> tuple[dict[str, str], dict[str, str]]:
    """Build token endpoint form data and headers for authorization code exchange."""
    client_id = settings.client_id.strip()
    client_secret = settings.client_secret
    redirect_uri = settings.redirect_uri

    if not client_id:
        raise BadRequestError("OIDC client ID is not configured.")

    token_data: dict[str, str] = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }
    headers: dict[str, str] = {}

    supported_methods_raw = discovery.get("token_endpoint_auth_methods_supported")
    supported_methods = (
        [str(m) for m in supported_methods_raw if isinstance(m, str)]
        if isinstance(supported_methods_raw, list)
        else []
    )
    if not supported_methods:
        supported_methods = ["client_secret_basic"]

    if client_secret and "client_secret_basic" in supported_methods:
        credentials = f"{client_id}:{client_secret}".encode()
        headers["Authorization"] = f"Basic {base64.b64encode(credentials).decode('ascii')}"
        token_data["client_id"] = client_id
    elif client_secret and "client_secret_post" in supported_methods:
        token_data["client_id"] = client_id
        token_data["client_secret"] = client_secret
    elif "none" in supported_methods:
        token_data["client_id"] = client_id
    else:
        allowed = ", ".join(supported_methods) or "none"
        raise BadRequestError(
            "OIDC provider and configured client credentials are incompatible. "
            f"Supported token endpoint auth methods: {allowed}."
        )

    return token_data, headers


def safe_username(claims: dict[str, Any]) -> str:
    """Extract a usable username from OIDC claims, raise 400 if none found."""
    for value in [
        claims.get("preferred_username"),
        claims.get("username"),
        claims.get("email"),
        claims.get("sub"),
    ]:
        if not isinstance(value, str):
            continue
        username = value.strip()
        if not username:
            continue
        if "@" in username:
            username = username.split("@", 1)[0]
        username = username[:255]
        if username:
            return username

    raise BadRequestError("OIDC provider did not return a usable username.")


def safe_email(claims: dict[str, Any], username: str) -> str:
    """Return email from claims or a generated fallback local address."""
    email = claims.get("email")
    if isinstance(email, str) and email.strip():
        return email.strip()[:255]
    return f"{username}@oidc.local"


def get_name_claim(claims: dict[str, Any], name: str) -> str | None:
    """Return a truncated string claim value, or None if absent or empty."""
    value = claims.get(name)
    if isinstance(value, str):
        value = value.strip()
        return value[:255] if value else None
    return None


def oidc_env_overrides() -> dict[str, Any]:
    """Return the OIDC settings set by environment variables, keyed by model field."""
    values: dict[str, Any] = {}
    for field, variable in OIDC_ENV_VARIABLES.items():
        value = getattr(app_settings, variable.lower())
        if value is not None:
            values[field] = value.get_secret_value() if isinstance(value, SecretStr) else value
    return values


def to_oidc_response(settings: OidcSettings) -> OidcSettingsResponse:
    """Map the settings in force to the API response, without the client secret."""
    return OidcSettingsResponse(
        enabled=settings.enabled,
        oidc_only=settings.oidc_only,
        issuer=settings.issuer,
        client_id=settings.client_id,
        client_secret_set=bool(settings.client_secret),
        redirect_uri=settings.redirect_uri,
        post_logout_redirect_uri=settings.post_logout_redirect_uri,
        response_type=settings.response_type,
        scope=settings.scope,
        locked={field: OIDC_ENV_VARIABLES[field] for field in oidc_env_overrides()},
    )


async def fetch_json(
    url: str,
    method: str = "GET",
    data: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Send a request to the OIDC provider and return the JSON object it answers.

    The cause of a failure (status, provider error, network error) is logged; the
    client only gets a neutral UpstreamError.
    """
    try:
        return await http.fetch_json(url, method=method, data=data, headers=headers)
    except http.FetchError as exc:
        logger.warning("OIDC provider request %s %s failed: %s", method, url, exc)
        raise UpstreamError("OIDC provider request failed. Check the server logs.") from exc


async def fetch_discovery_document(issuer: str) -> dict[str, Any]:
    """Fetch and return the OIDC provider OpenID configuration document."""
    issuer = issuer.strip()
    if not issuer:
        raise BadRequestError("OIDC issuer is not configured.")
    return await _fetch_metadata(discovery_url(issuer))


# Public documents of the provider (discovery, JWKS), by URL: (expiry, document),
# None for a failure. The public routes read them for anonymous visitors, who must
# not make this server call the provider, or wait for it, at each request.
METADATA_TTL_SECONDS = 300
METADATA_FAILURE_TTL_SECONDS = 10
_metadata: dict[str, tuple[float, dict[str, Any] | None]] = {}
_metadata_lock = asyncio.Lock()


def clear_metadata() -> None:
    """Forget the cached documents of the provider."""
    _metadata.clear()


async def _fetch_metadata(url: str) -> dict[str, Any]:
    """Return the document at ``url``, from the cache while it is fresh.

    One request at a time goes out; the others wait for it and share its result.
    """
    async with _metadata_lock:
        expiry, document = _metadata.get(url, (0.0, None))
        if expiry <= time.monotonic():
            try:
                document = await fetch_json(url)
            except UpstreamError:
                _metadata[url] = (time.monotonic() + METADATA_FAILURE_TTL_SECONDS, None)
                raise
            _metadata[url] = (time.monotonic() + METADATA_TTL_SECONDS, document)
    if document is None:
        raise UpstreamError("OIDC provider request failed. Check the server logs.")
    return document


def id_token_algorithms(discovery: dict[str, Any]) -> list[str]:
    """Return the id_token signing algorithms to accept, asymmetric ones only.

    The provider's advertised list is intersected with an allow-list, never
    trusted as-is; RS256 (mandatory in OIDC) is the fallback when the provider
    advertises nothing usable.
    """
    raw_algs = discovery.get("id_token_signing_alg_values_supported")
    advertised = raw_algs if isinstance(raw_algs, list) else []
    allowed = [alg for alg in ASYMMETRIC_ID_TOKEN_ALGORITHMS if alg in advertised]
    return allowed or ["RS256"]


async def verify_id_token(
    discovery: dict[str, Any], settings: OidcSettings, id_token: str, nonce: str
) -> dict[str, Any]:
    """Verify an OIDC id_token's signature and standard claims, returning them.

    Fetches the provider JWKS from the discovery document and validates the
    token signature, audience (client_id), issuer and expiry. Raises 401/502 on
    any failure so an unverified token can never be trusted as an identity.
    """
    jwks_uri = str(discovery.get("jwks_uri", "")).strip()
    if not jwks_uri:
        raise UpstreamError("OIDC discovery document does not include a JWKS URI.")
    jwks = await _fetch_metadata(jwks_uri)

    try:
        try:
            signing_key = select_signing_key(jwt.PyJWKSet.from_dict(jwks), id_token)
        except KeyError:
            # Unknown kid: the provider may have rotated its keys since they were cached.
            _metadata.pop(jwks_uri, None)
            jwks = await _fetch_metadata(jwks_uri)
            signing_key = select_signing_key(jwt.PyJWKSet.from_dict(jwks), id_token)
        claims: dict[str, Any] = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=id_token_algorithms(discovery),
            audience=settings.client_id.strip(),
            issuer=expected_issuer(discovery, settings),
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
        token_nonce = claims.get("nonce")
        if not isinstance(token_nonce, str) or not secrets.compare_digest(token_nonce, nonce):
            raise jwt.InvalidTokenError("nonce mismatch")
        return claims
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        # The reason stays in the server logs: the client gets a neutral message.
        logger.warning("OIDC id_token verification failed: %r", exc)
        raise UnauthorizedError("OIDC id_token verification failed.") from exc


def expected_issuer(discovery: dict[str, Any], settings: OidcSettings) -> str:
    """Return the issuer the provider's tokens must carry (discovery first)."""
    return str(discovery.get("issuer", "")).strip() or _normalize_issuer(settings.issuer)


def select_signing_key(jwk_set: jwt.PyJWKSet, id_token: str) -> jwt.PyJWK:
    """Return the JWKS key matching the token's ``kid`` header.

    A token without ``kid`` is only accepted when the set holds a single key,
    so the verification key is never chosen by trial among several.
    """
    kid = jwt.get_unverified_header(id_token).get("kid")
    if kid is not None:
        return jwk_set[kid]  # KeyError when unknown, turned into a 401 by the caller
    if len(jwk_set.keys) == 1:
        return jwk_set.keys[0]
    raise jwt.InvalidTokenError("id_token has no kid and the JWKS holds several keys")


async def get_or_create_oidc_settings(db: AsyncSession) -> OidcSettings:
    """Return existing OidcSettings row, creating a default one if absent."""
    settings = (await db.exec(select(OidcSettings))).one_or_none()
    if settings is None:
        settings = OidcSettings.model_validate(OIDC_DEFAULT)
        db.add(settings)
        await db.commit()
        await db.refresh(settings)
    return settings


async def get_effective_oidc_settings(db: AsyncSession) -> OidcSettings:
    """Return the OIDC settings in force: the saved row, overridden by the environment.

    The result is a detached copy, never saved: the environment values stay out
    of the database.
    """
    saved = await get_or_create_oidc_settings(db)
    return OidcSettings.model_validate({**saved.model_dump(), **oidc_env_overrides()})


async def update_oidc_settings(db: AsyncSession, payload: OidcSettingsUpdate) -> OidcSettings:
    """Save the OIDC provider settings and return the settings in force.

    Fields set by an environment variable are locked: their submitted value is
    ignored. A blank client secret keeps the saved one. OIDC-only mode needs
    OIDC to be enabled.
    """
    settings = await get_or_create_oidc_settings(db)
    values: dict[str, Any] = {
        "enabled": payload.enabled,
        "oidc_only": payload.oidc_only,
        "issuer": payload.issuer or "",
        "client_id": payload.client_id or "",
        "redirect_uri": payload.redirect_uri or "",
        "post_logout_redirect_uri": payload.post_logout_redirect_uri or "",
        "response_type": payload.response_type,
        "scope": payload.scope,
    }
    if payload.client_secret:
        values["client_secret"] = payload.client_secret
    overrides = oidc_env_overrides()
    values = {field: value for field, value in values.items() if field not in overrides}
    effective = {**settings.model_dump(), **values, **overrides}
    if effective["oidc_only"] and not effective["enabled"]:
        raise BadRequestError("OIDC-only mode requires OIDC authentication to be enabled.")
    settings.sqlmodel_update(values)
    db.add(settings)
    await db.commit()
    clear_metadata()
    return await get_effective_oidc_settings(db)


async def reset_oidc_settings(db: AsyncSession) -> OidcSettings:
    """Put the OIDC settings back to their defaults."""
    settings = await get_or_create_oidc_settings(db)
    settings.sqlmodel_update(OIDC_DEFAULT)
    db.add(settings)
    await db.commit()
    await db.refresh(settings)
    return settings


def safe_subject(claims: dict[str, Any]) -> str:
    """Return the ``sub`` claim, the provider's stable identifier of the user."""
    subject = claims.get("sub")
    if isinstance(subject, str) and subject.strip() and len(subject) <= 255:
        return subject
    raise BadRequestError("OIDC provider did not return a usable subject (sub).")


def email_is_verified(claims: dict[str, Any]) -> bool:
    """Return True only when the provider asserts the email is verified."""
    verified = claims.get("email_verified")
    return verified is True or (isinstance(verified, str) and verified.lower() == "true")


async def get_user_by_oidc_identity(db: AsyncSession, issuer: str, subject: str) -> User | None:
    """Look up the OIDC account bound to (issuer, sub), eager-loading roles."""
    result = await db.exec(
        select(User)
        .where(
            (User.auth_source == AUTH_SOURCE_OIDC)
            & (User.oidc_issuer == issuer)
            & (User.oidc_subject == subject)
        )
        .options(selectinload(User.roles))  # type: ignore[arg-type]
    )
    return result.first()


async def get_unbound_oidc_user_by_email(db: AsyncSession, email: str) -> User | None:
    """Look up a legacy OIDC account (created before sub binding) by email.

    Only accounts not yet bound to an (issuer, sub) are candidates: once bound,
    an account is reachable through its subject alone. The caller must only use
    this with an email the provider asserts as verified.
    """
    result = await db.exec(
        select(User)
        .where(
            (User.auth_source == AUTH_SOURCE_OIDC)
            & (User.oidc_subject == None)  # noqa: E711 (SQL IS NULL)
            & (User.email == email)
        )
        .options(selectinload(User.roles))  # type: ignore[arg-type]
    )
    return result.first()


async def account_conflict(db: AsyncSession, username: str, email: str) -> bool:
    """Return True if another account already owns this email, or a local one this username.

    Anti-usurpation guard: a new OIDC identity never takes over the built-in
    admin or any local account whose username/email the provider returns (e.g. a
    claim an attacker-controlled IdP could set to ``admin``), nor the email of
    another OIDC account (OIDC usernames are made unique instead).
    """
    result = await db.exec(
        select(User).where(
            (User.email == email)
            | ((User.auth_source != AUTH_SOURCE_OIDC) & (User.username == username))
        )
    )
    return result.first() is not None


async def generate_unique_username(db: AsyncSession, base: str) -> str:
    """Return a unique username derived from base, appending a numeric suffix if taken."""
    candidate = base[:255] or "oidc-user"
    suffix = 1
    while True:
        if (await db.exec(select(User).where(User.username == candidate))).one_or_none() is None:
            return candidate
        suffix += 1
        suffix_text = f"-{suffix}"
        candidate = f"{base[: 255 - len(suffix_text)]}{suffix_text}"


async def sync_oidc_user(
    db: AsyncSession,
    user: User,
    claims: dict[str, Any],
    email: str,
    binding: dict[str, str] | None = None,
) -> User:
    """Refresh an OIDC user's identity fields from the provider claims.

    Email, first and last name are owned by the identity provider, so they are
    re-synchronised on every login. The email is only updated when it is free,
    to avoid violating the unique constraint against another account.
    ``binding`` (oidc_issuer, oidc_subject) binds a legacy account on first use.
    """
    updates: dict[str, Any] = {
        "first_name": get_name_claim(claims, "given_name"),
        "last_name": get_name_claim(claims, "family_name"),
        **(binding or {}),
    }

    if email != user.email:
        conflict = (
            await db.exec(select(User).where((User.email == email) & (User.id != user.id)))
        ).first()
        if conflict is None:
            updates["email"] = email

    changed = {k: v for k, v in updates.items() if getattr(user, k) != v}
    if not changed:
        return user

    user.sqlmodel_update(changed)
    db.add(user)
    await db.commit()
    await db.refresh(user)

    result = await db.exec(
        select(User).where(User.id == user.id).options(selectinload(User.roles))  # type: ignore[arg-type]
    )
    return result.one()


async def find_or_create_user(db: AsyncSession, claims: dict[str, Any], issuer: str) -> User:
    """Return the User bound to the claims' (issuer, sub), linking or creating it.

    An OIDC account is identified by (issuer, sub) only: username and email are
    mutable at many providers and are never used to pick an existing account,
    except once to bind a legacy account (created before sub binding) whose
    email the provider asserts as verified.
    """
    subject = safe_subject(claims)
    username = safe_username(claims)
    email = safe_email(claims, username)

    binding: dict[str, str] | None = None
    user = await get_user_by_oidc_identity(db, issuer, subject)
    if user is None and email_is_verified(claims):
        user = await get_unbound_oidc_user_by_email(db, email)
        if user is not None:
            binding = {"oidc_issuer": issuer, "oidc_subject": subject}
            logger.info("Binding legacy OIDC account %s to its subject", user.id)

    if user is not None:
        if user.active is False:
            raise ForbiddenError("Account is disabled.")
        return await sync_oidc_user(db, user, claims, email, binding)

    # Keep OIDC identities strictly separate from existing accounts: refuse to
    # provision (and thus never authenticate as) an identity that collides.
    if await account_conflict(db, username, email):
        raise ForbiddenError("This identity conflicts with an existing account.")

    user_role = (await db.exec(select(Role).where(Role.name == "user"))).one_or_none()

    created = User.model_validate(
        {
            "username": await generate_unique_username(db, username),
            "email": email,
            "first_name": get_name_claim(claims, "given_name"),
            "last_name": get_name_claim(claims, "family_name"),
            "hashed_password": await to_thread.run_sync(hash_password, uuid.uuid4().hex),
            "auth_source": AUTH_SOURCE_OIDC,
            "oidc_issuer": issuer,
            "oidc_subject": subject,
            "active": True,
        }
    )
    created.roles = [user_role] if user_role else []
    db.add(created)
    try:
        await db.commit()
    except IntegrityError:
        # A concurrent first login of the same identity created the account
        # between the lookup and this commit: use it. Any other unique clash is
        # an existing account with this username or email, refused as above.
        await db.rollback()
        user = await get_user_by_oidc_identity(db, issuer, subject)
        if user is None:
            raise ForbiddenError("This identity conflicts with an existing account.") from None
        if user.active is False:
            raise ForbiddenError("Account is disabled.") from None
        return user
    await db.refresh(created)

    result = await db.exec(
        select(User).where(User.id == created.id).options(selectinload(User.roles))  # type: ignore[arg-type]
    )
    return result.one()


def pkce_challenge(code_verifier: str) -> str:
    """Return the S256 PKCE code_challenge of a code_verifier (RFC 7636)."""
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


async def start_authorization(db: AsyncSession) -> tuple[str, str]:
    """Return (authorization_url, flow_token) for a new authorization code flow.

    The state, nonce and PKCE code_verifier are generated here, server-side, and
    kept in the signed flow token that the router stores in an HttpOnly cookie.
    The flow is not configurable: response_type is always ``code``, with S256.
    """
    settings = await get_effective_oidc_settings(db)
    if not settings.enabled:
        raise BadRequestError("OIDC authentication is disabled.")
    discovery = await fetch_discovery_document(settings.issuer)
    endpoint = str(discovery.get("authorization_endpoint", "")).strip()
    if not endpoint:
        raise UpstreamError("OIDC discovery document does not include an authorization endpoint.")

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    code_verifier = secrets.token_urlsafe(64)  # 86 chars, within RFC 7636's 43-128
    params = {
        "response_type": "code",
        "client_id": settings.client_id.strip(),
        "redirect_uri": settings.redirect_uri,
        "scope": settings.scope or "openid profile email",
        "state": state,
        "nonce": nonce,
        "code_challenge": pkce_challenge(code_verifier),
        "code_challenge_method": "S256",
    }
    separator = "&" if "?" in endpoint else "?"
    flow_token = jwt.encode(
        {
            "purpose": _OIDC_FLOW_PURPOSE,
            "state": state,
            "nonce": nonce,
            "code_verifier": code_verifier,
            "exp": datetime.now(UTC) + OIDC_FLOW_TTL,
        },
        SECRET_KEY,
        algorithm="HS256",
    )
    return f"{endpoint}{separator}{urlencode(params)}", flow_token


def read_flow(flow_token: str | None, state: str) -> dict[str, str]:
    """Return the flow (nonce, code_verifier) matching ``state``, or raise 400.

    Rejects a missing, expired, forged or foreign flow cookie and a state that
    differs from the one generated for this browser (login CSRF, code injection).
    """
    invalid = BadRequestError(
        "OIDC login session is missing, expired or invalid. Please sign in again."
    )
    if not flow_token:
        raise invalid
    try:
        flow = jwt.decode(
            flow_token, SECRET_KEY, algorithms=["HS256"], options={"require": ["exp"]}
        )
    except jwt.InvalidTokenError as exc:
        raise invalid from exc
    fields = ("state", "nonce", "code_verifier")
    if flow.get("purpose") != _OIDC_FLOW_PURPOSE or not all(
        isinstance(flow.get(f), str) for f in fields
    ):
        raise invalid
    if not secrets.compare_digest(flow["state"], state):
        raise invalid
    return {"nonce": flow["nonce"], "code_verifier": flow["code_verifier"]}


async def exchange_code(db: AsyncSession, code: str, flow: dict[str, str]) -> User:
    """Full OIDC authorization code flow: return the authenticated User.

    The id_token is always required and verified (signature, issuer, audience,
    nonce). The userinfo endpoint, when there is one, only completes the profile
    of that same subject.
    ``flow`` is the verified output of :func:`read_flow` (nonce, code_verifier).
    """
    settings = await get_effective_oidc_settings(db)
    if not settings.enabled:
        raise BadRequestError("OIDC authentication is disabled.")

    discovery = await fetch_discovery_document(settings.issuer)
    token_endpoint = str(discovery.get("token_endpoint", "")).strip()
    if not token_endpoint:
        raise UpstreamError("OIDC discovery document does not include a token endpoint.")

    token_data, token_headers = build_token_request(
        discovery, settings, code, flow["code_verifier"]
    )
    token_response = await fetch_json(
        token_endpoint, method="POST", data=token_data, headers=token_headers
    )

    id_token = token_response.get("id_token")
    if not isinstance(id_token, str) or not id_token:
        raise UpstreamError("OIDC provider did not return an id_token.")
    claims = await verify_id_token(discovery, settings, id_token, flow["nonce"])

    userinfo_endpoint = str(discovery.get("userinfo_endpoint", "")).strip()
    access_token = str(token_response.get("access_token", "")).strip()
    if userinfo_endpoint and access_token:
        userinfo = await fetch_json(
            userinfo_endpoint, headers={"Authorization": f"Bearer {access_token}"}
        )
        # OpenID Connect Core 5.3.2: userinfo of another subject must not be used.
        if userinfo.get("sub") != claims["sub"]:
            logger.warning("OIDC userinfo subject differs from the id_token subject")
            raise UnauthorizedError("OIDC identity verification failed.")
        claims = userinfo

    return await find_or_create_user(db, claims, expected_issuer(discovery, settings))
