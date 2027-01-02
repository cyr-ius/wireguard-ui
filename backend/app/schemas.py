"""
Pydantic v2 schemas for all request bodies and response models.
"""

from __future__ import annotations

import base64
import binascii
import ipaddress
import re
from datetime import datetime
from typing import Literal

from fastapi_mail import NameEmail
from pydantic import EmailStr, field_validator
from sqlmodel import Field, SQLModel

from .services.passwords import PASSWORD_MAX_LENGTH, check_password_policy

Lang = Literal["en", "fr", "es"]
Theme = Literal["auto", "light", "dark"]


def _validate_ip_or_cidr(value: str, label: str) -> str:
    """Validate a single IP address or CIDR network, returning it trimmed.

    Rejects anything that is not a well-formed address so that these values can
    never carry newlines or shell/config metacharacters into the WireGuard
    configuration file or command line.
    """
    token = value.strip()
    if not token:
        raise ValueError(f"{label} must not be empty")
    try:
        if "/" in token:
            ipaddress.ip_network(token, strict=False)
        else:
            ipaddress.ip_address(token)
    except ValueError as exc:
        raise ValueError(f"Invalid {label}: {token!r}") from exc
    return token


def _validate_ip_or_cidr_list(value: str, label: str) -> str:
    """Validate a comma-separated list of IP addresses / CIDR networks."""
    tokens = [t.strip() for t in value.split(",")]
    if not tokens or any(not t for t in tokens):
        raise ValueError(f"{label} must be a comma-separated list of IP/CIDR values")
    return ",".join(_validate_ip_or_cidr(t, label) for t in tokens)


_HOSTNAME = re.compile(
    r"^(?=.{1,253}$)[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*\.?$"
)
WIREGUARD_KEY_BYTES = 32


def _validate_single_line(value: str, label: str) -> str:
    """Refuse control characters (CR, LF, tab...): the value is written in wg0.conf.

    A line break would start a new directive, such as a PostUp run as root.
    """
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f"{label} must be a single line without control characters")
    return value


def _validate_wireguard_key(value: str, label: str) -> str:
    """Validate a WireGuard key: the base64 encoding of exactly 32 bytes."""
    token = value.strip()
    try:
        raw = base64.b64decode(token, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(f"Invalid {label}: not base64") from exc
    if len(raw) != WIREGUARD_KEY_BYTES:
        raise ValueError(f"Invalid {label}: a WireGuard key is 32 bytes")
    return token


def _validate_host(value: str, label: str) -> str:
    """Validate an IP address or a host name, returning it trimmed."""
    token = value.strip()
    try:
        ipaddress.ip_address(token.strip("[]"))
        return token
    except ValueError:
        pass
    if not _HOSTNAME.match(token):
        raise ValueError(f"Invalid {label}: {token!r}")
    return token


# ── Auth ──────────────────────────────────────────────────────────────────────


class LoginRequest(SQLModel):
    """Credentials of a local login."""

    username: str = Field(..., min_length=1, max_length=255)
    password: str = Field(..., min_length=1, max_length=PASSWORD_MAX_LENGTH)


class PasswordChangeRequest(SQLModel):
    """Current and new password of the authenticated user."""

    current_password: str = Field(..., min_length=1, max_length=PASSWORD_MAX_LENGTH)
    new_password: str = Field(..., max_length=PASSWORD_MAX_LENGTH)

    @field_validator("new_password")
    @classmethod
    def _check_new_password(cls, value: str) -> str:
        return check_password_policy(value)


class RoleResponse(SQLModel):
    """A role and its permissions."""

    id: int
    name: str
    description: str | None = None
    permissions: str | None = None
    model_config = {"from_attributes": True}


class UserResponse(SQLModel):
    """Public profile of a user (never the password hash)."""

    id: int
    username: str
    email: str
    first_name: str | None = None
    last_name: str | None = None
    active: bool
    auth_source: str = "local"
    must_change_password: bool = False
    theme: Theme = "auto"
    roles: list[RoleResponse] = Field(default_factory=list)
    model_config = {"from_attributes": True}


class ThemeUpdate(SQLModel):
    """Color theme chosen by the current user."""

    theme: Theme


class TokenResponse(SQLModel):
    """Session token returned at login, with the user profile."""

    access_token: str
    token_type: str = "bearer"
    user: UserResponse


# ── Users ─────────────────────────────────────────────────────────────────────


class UserCreate(SQLModel):
    """Account created by an administrator."""

    username: str = Field(..., min_length=3, max_length=255)
    email: EmailStr
    first_name: str | None = None
    last_name: str | None = None
    password: str = Field(..., max_length=PASSWORD_MAX_LENGTH)
    role_ids: list[int] = Field(default_factory=list)
    active: bool = True

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str) -> str:
        return check_password_policy(value)


class UserUpdate(SQLModel):
    """Partial update of an account by an administrator."""

    email: EmailStr | None = None
    first_name: str | None = None
    last_name: str | None = None
    active: bool | None = None
    role_ids: list[int] | None = None
    # Empty or absent → the password is kept.
    password: str | None = Field(default=None, max_length=PASSWORD_MAX_LENGTH)

    @field_validator("password")
    @classmethod
    def _check_password(cls, value: str | None) -> str | None:
        return check_password_policy(value) if value else value


# ── WireGuard Server ──────────────────────────────────────────────────────────


SERVER_HOOK_MAX_LENGTH = 2048


class ServerCreate(SQLModel):
    """WireGuard server interface to create or replace."""

    address: str = Field(..., description="CIDR notation, e.g. 10.0.0.1/24")
    listen_port: int = Field(default=51820, ge=1, le=65535)
    private_key: str | None = Field(
        default=None, max_length=64, description="Blank: keep the saved key"
    )
    public_key: str = Field(..., max_length=64)
    postup: str | None = Field(default=None, max_length=SERVER_HOOK_MAX_LENGTH)
    postdown: str | None = Field(default=None, max_length=SERVER_HOOK_MAX_LENGTH)

    @field_validator("address")
    @classmethod
    def _check_address(cls, value: str) -> str:
        return _validate_ip_or_cidr(value, "server address")

    @field_validator("public_key")
    @classmethod
    def _check_public_key(cls, value: str) -> str:
        return _validate_wireguard_key(value, "server key")

    @field_validator("private_key")
    @classmethod
    def _check_private_key(cls, value: str | None) -> str | None:
        return _validate_wireguard_key(value, "server key") if value else None

    @field_validator("postup", "postdown")
    @classmethod
    def _check_hooks(cls, value: str | None) -> str | None:
        return None if value is None else _validate_single_line(value, "PostUp / PostDown")


class ServerResponse(SQLModel):
    """WireGuard server interface, as configured, without its private key."""

    id: int
    address: str
    listen_port: int
    private_key_set: bool
    public_key: str
    postup: str | None = None
    postdown: str | None = None
    updated_at: datetime | None = None
    model_config = {"from_attributes": True}


class KeyPairResponse(SQLModel):
    """A freshly generated WireGuard key pair."""

    private_key: str
    public_key: str


# ── WireGuard Clients ─────────────────────────────────────────────────────────

# Same bound as the text columns of WireGuardClient.
CLIENT_FIELD_MAX_LENGTH = 255
CLIENT_ALLOWED_IPS_MAX = 64


class ClientCreate(SQLModel):
    """WireGuard peer to create."""

    name: str = Field(..., min_length=1, max_length=CLIENT_FIELD_MAX_LENGTH)
    email: EmailStr = Field(..., max_length=CLIENT_FIELD_MAX_LENGTH)
    allocated_ips: str = Field(..., max_length=CLIENT_FIELD_MAX_LENGTH)
    allowed_ips: list[str] = Field(default=["0.0.0.0/0"], max_length=CLIENT_ALLOWED_IPS_MAX)
    use_server_dns: bool = True
    enabled: bool = True
    preshared_key: str | None = Field(default="", max_length=CLIENT_FIELD_MAX_LENGTH)
    # Generate a preshared key when none is given.
    generate_preshared_key: bool = True
    send_email: bool = False
    email_language: str = Field(default="en", max_length=5)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        return _validate_single_line(value, "name")

    @field_validator("preshared_key")
    @classmethod
    def _check_preshared_key(cls, value: str | None) -> str | None:
        return _validate_wireguard_key(value, "preshared key") if value else value

    @field_validator("allocated_ips")
    @classmethod
    def _check_allocated_ips(cls, value: str) -> str:
        return _validate_ip_or_cidr_list(value, "allocated IP")

    @field_validator("allowed_ips")
    @classmethod
    def _check_allowed_ips(cls, value: list[str]) -> list[str]:
        return [_validate_ip_or_cidr(item, "allowed IP") for item in value]


class ClientUpdate(SQLModel):
    """Partial update of a WireGuard peer.

    An omitted preshared key is kept, an empty one is removed.
    """

    name: str | None = Field(default=None, min_length=1, max_length=CLIENT_FIELD_MAX_LENGTH)
    email: EmailStr | None = Field(default=None, max_length=CLIENT_FIELD_MAX_LENGTH)
    allocated_ips: str | None = Field(default=None, max_length=CLIENT_FIELD_MAX_LENGTH)
    allowed_ips: list[str] | None = Field(default=None, max_length=CLIENT_ALLOWED_IPS_MAX)
    use_server_dns: bool | None = None
    enabled: bool | None = None
    preshared_key: str | None = Field(default=None, max_length=CLIENT_FIELD_MAX_LENGTH)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str | None) -> str | None:
        return None if value is None else _validate_single_line(value, "name")

    @field_validator("preshared_key")
    @classmethod
    def _check_preshared_key(cls, value: str | None) -> str | None:
        return _validate_wireguard_key(value, "preshared key") if value else value

    @field_validator("allocated_ips")
    @classmethod
    def _check_allocated_ips(cls, value: str | None) -> str | None:
        return None if value is None else _validate_ip_or_cidr_list(value, "allocated IP")

    @field_validator("allowed_ips")
    @classmethod
    def _check_allowed_ips(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [_validate_ip_or_cidr(item, "allowed IP") for item in value]


class ClientResponse(SQLModel):
    """A WireGuard peer, as stored, without its private and preshared keys."""

    id: int
    name: str
    email: str
    public_key: str
    preshared_key_set: bool
    allocated_ips: str
    allowed_ips: list[str]
    use_server_dns: bool
    enabled: bool
    created_at: datetime | None = None
    updated_at: datetime | None = None
    model_config = {"from_attributes": True}


class ClientConfigResponse(SQLModel):
    """Configuration file of a peer, with an optional QR code."""

    client_id: int
    config: str
    qr_code_base64: str | None = None


class SendClientEmailRequest(SQLModel):
    """Request body for sending a client configuration email."""

    language: str = Field(default="en", max_length=5, description="Language code: en, fr, es")


class SuggestIpResponse(SQLModel):
    """Response containing the suggested next available IP address."""

    suggested_ip: str | None = None


# ── Settings ──────────────────────────────────────────────────────────────────


class SettingsUpdate(SQLModel):
    """Partial update of the global settings."""

    endpoint_address: str | None = Field(default=None, max_length=253)
    dns_servers: list[str] | None = Field(default=None, max_length=16)
    mtu: int | None = Field(default=None, ge=576, le=9000)
    persistent_keepalive: int | None = Field(default=None, ge=0, le=65535)
    maintenance_mode: bool | None = None
    default_email_language: Lang | None = None

    @field_validator("endpoint_address")
    @classmethod
    def _check_endpoint(cls, value: str | None) -> str | None:
        return _validate_host(value, "endpoint address") if value else value

    @field_validator("dns_servers")
    @classmethod
    def _check_dns(cls, value: list[str] | None) -> list[str] | None:
        if value is None:
            return None
        return [_validate_host(item, "DNS server") for item in value if item.strip()]


class SettingsResponse(SQLModel):
    """Global settings."""

    id: int
    endpoint_address: str | None = None
    dns_servers: list[str] | None = None
    mtu: int | None = None
    persistent_keepalive: int | None = None
    maintenance_mode: bool
    default_email_language: str = "en"
    updated_at: datetime | None = None
    model_config = {"from_attributes": True}


# ── SMTP Settings ─────────────────────────────────────────────────────────────


class SmtpSettingsUpdate(SQLModel):
    """Request body for updating SMTP/email server settings."""

    # Same bounds as the columns of SmtpSettings.
    smtp_server: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_password: str | None = Field(default=None, max_length=255)
    smtp_from: str | None = Field(default=None, max_length=255)
    smtp_from_name: str | None = Field(default=None, max_length=255)
    smtp_tls: bool = False
    smtp_ssl: bool = False
    smtp_verify: bool = False
    default_email_language: Lang = "en"


class SmtpSettingsResponse(SQLModel):
    """Response containing SMTP settings (password is excluded for security)."""

    smtp_server: str | None = None
    smtp_port: int | None = None
    smtp_username: str | None = None
    smtp_from: str | None = None
    smtp_from_name: str | None = None
    smtp_tls: bool = True
    smtp_ssl: bool = False
    smtp_verify: bool = True
    default_email_language: Lang = "en"
    smtp_configured: bool = False
    smtp_password_set: bool = False
    # Field → environment variable that sets it: the UI shows these fields locked.
    locked: dict[str, str] = {}
    model_config = {"from_attributes": True}


class SmtpTestRequest(SQLModel):
    """Request body for sending a test email."""

    recipient: NameEmail


# ── OIDC ─────────────────────────────────────────────────────────────────────


class OidcSettingsUpdate(SQLModel):
    """OIDC provider settings to save."""

    enabled: bool = False
    oidc_only: bool = False
    # Same bounds as the columns of OidcSettings.
    issuer: str | None = Field(default=None, max_length=512)
    client_id: str | None = Field(default=None, max_length=255)
    # Blank keeps the saved secret.
    client_secret: str | None = Field(default=None, max_length=512)
    redirect_uri: str | None = Field(default=None, max_length=512)
    post_logout_redirect_uri: str | None = Field(default=None, max_length=512)
    response_type: str = Field(default="code", max_length=50)
    scope: str = Field(default="openid profile email", max_length=255)


class OidcSettingsResponse(SQLModel):
    """OIDC provider settings in force (the client secret is never returned)."""

    enabled: bool
    oidc_only: bool = False
    issuer: str
    client_id: str
    client_secret_set: bool
    redirect_uri: str
    post_logout_redirect_uri: str
    response_type: str
    scope: str
    # Field → environment variable that sets it: the UI shows these fields locked.
    locked: dict[str, str] = {}


class OidcPublicConfig(SQLModel):
    """OIDC settings the login page needs, without any secret."""

    enabled: bool
    oidc_only: bool = False
    issuer: str
    client_id: str
    redirect_uri: str
    post_logout_redirect_uri: str
    response_type: str
    scope: str
    authorization_endpoint: str = ""
    end_session_endpoint: str = ""


class OidcCallbackRequest(SQLModel):
    """Authorization code and state sent back by the identity provider."""

    code: str = Field(..., min_length=1, max_length=4096)
    state: str = Field(..., min_length=1, max_length=256)


class OidcAuthorizeResponse(SQLModel):
    """URL of the identity provider to redirect the browser to."""

    authorization_url: str


# ── Audit log ─────────────────────────────────────────────────────────────────


class AuditLogResponse(SQLModel):
    """One audit event."""

    id: int
    created_at: datetime
    action: str
    actor_username: str | None = None
    target: str | None = None
    details: str | None = None
    ip_address: str | None = None
    success: bool
    model_config = {"from_attributes": True}


# Bounds of the limit query parameter of the paginated lists.
DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 500


SortOrder = Literal["asc", "desc"]
# Longest text accepted by the search box of a list.
SEARCH_MAX_LENGTH = 100


class PageQuery(SQLModel):
    """Query parameters shared by the paginated lists."""

    limit: int = Field(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE)
    offset: int = Field(default=0, ge=0)
    search: str | None = Field(default=None, max_length=SEARCH_MAX_LENGTH)


class UserListQuery(PageQuery):
    """Sort and filters of the user list; ``search`` looks in names and email."""

    sort: Literal["username", "email", "auth_source", "active"] = "username"
    order: SortOrder = "asc"
    active: bool | None = None
    role: str | None = Field(default=None, max_length=100)


class AuditListQuery(PageQuery):
    """Sort and filters of the audit log; ``search`` looks in action, user, target and IP."""

    sort: Literal["created_at", "action", "actor_username", "target", "ip_address", "success"] = (
        "created_at"
    )
    order: SortOrder = "desc"
    action: str | None = Field(default=None, max_length=100)
    success: bool | None = None


class UserPage(SQLModel):
    """A page of users and the total count."""

    items: list[UserResponse]
    total: int


class ClientPage(SQLModel):
    """A page of clients, the total count and how many clients are enabled."""

    items: list[ClientResponse]
    total: int
    enabled: int


class AuditLogPage(SQLModel):
    """A page of audit events and the total count."""

    items: list[AuditLogResponse]
    total: int


# ── Personal Access Tokens ───────────────────────────────────────────────────

PatDuration = Literal["7d", "30d", "90d", "1y", "unlimited"]


class PatCreate(SQLModel):
    """Personal access token to create."""

    name: str = Field(..., min_length=1, max_length=255)
    duration: PatDuration = "30d"


class PatResponse(SQLModel):
    """A personal access token, without its secret value."""

    id: int
    name: str
    token_prefix: str
    created_at: datetime
    expires_at: datetime | None = None
    last_used_at: datetime | None = None
    revoked: bool
    model_config = {"from_attributes": True}


class PatCreateResponse(SQLModel):
    """A new personal access token, with its secret shown only once."""

    token: str
    pat: PatResponse


# ── App config ────────────────────────────────────────────────────────────────


class AppConfigResponse(SQLModel):
    """Feature flags the web app needs."""

    api_keys_enabled: bool


# ── Status ────────────────────────────────────────────────────────────────────


class PeerStatus(SQLModel):
    """Live status of one WireGuard peer."""

    public_key: str
    name: str | None = None  # client name, for administrators only
    endpoint: str | None = None  # for administrators only
    allowed_ips: str | None = None  # for administrators only
    latest_handshake: int | None = None  # Unix time; None if never
    transfer_rx: int = 0  # bytes received since the interface came up
    transfer_tx: int = 0  # bytes sent since the interface came up


class InterfaceStatus(SQLModel):
    """Live status of one WireGuard interface and its peers."""

    name: str
    managed: bool  # the interface WireGuardUI configures
    running: bool
    public_key: str | None = None
    listen_port: int | None = None
    peers: list[PeerStatus] = Field(default_factory=list)


class WireGuardStatus(SQLModel):
    """Live status of the WireGuard interfaces of the host."""

    state: str  # "running" | "stopped" | "error": state of the managed interface
    timestamp: float  # server Unix time of the reading, to compute rates
    interfaces: list[InterfaceStatus] = Field(default_factory=list)


class IPAddressInfo(SQLModel):
    """An address of the host, with its interface."""

    name: str
    ip_address: str


class AppVersionResponse(SQLModel):
    """Version of the application and its repository."""

    repository: str
    version: str
    update_check_enabled: bool


class GithubReleaseResponse(SQLModel):
    """Latest release published on GitHub."""

    html_url: str
    name: str
    tag_name: str
    published_at: str
