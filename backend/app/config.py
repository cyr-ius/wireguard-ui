"""Application settings loaded from environment using pydantic-settings."""

import logging
import os
import secrets
import time
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

DEFAULT_DATA_DIR = Path("/var/lib/wireguard-ui")
CONFIG_FILE = "/etc/wireguard/wg0.conf"
GITHUB_REPOSITORY = "cyr-ius/wireguard-ui"

SECRET_KEY_FILE_NAME = "secret_key"
# Sample values of SECRET_KEY shipped or documented by earlier releases: treated as
# "no key set", so a deployment that copied one never signs with a public value.
PLACEHOLDER_SECRET_KEYS = frozenset(
    {
        "CHANGE_ME_use_a_long_random_secret_in_production",
        "your-secret-key",
        "replace-with-a-long-random-secret",
    }
)
# How long a worker waits for another worker to finish writing the key file.
_KEY_FILE_WAIT_SECONDS = 2.0


class AppSettings(BaseSettings):
    """Application settings, read from the environment and the .env file."""

    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", case_sensitive=False, extra="ignore"
    )

    access_token_expire_minutes: int = Field(
        default=60,
        validation_alias=AliasChoices("TOKEN_EXPIRE_MINUTES", "ACCESS_TOKEN_EXPIRE_MINUTES"),
    )
    admin_email: str = "admin@wg.ui"
    admin_username: str = "admin"
    app_version: str = "Development"
    bcrypt_rounds: int = Field(default=12, ge=4, validation_alias="BCRYPT_ROUNDS")
    data_dir: Path = DEFAULT_DATA_DIR
    db_echo: bool = Field(default=False, validation_alias=AliasChoices("DATABASE_ECHO", "DB_ECHO"))
    # Empty → SQLite database in DATA_DIR (filled in by _default_db_path).
    db_path: str = Field(default="", validation_alias=AliasChoices("DATABASE_URL", "DB_PATH"))
    # Symmetric algorithms only: the key is SECRET_KEY ("none" is never accepted).
    jwt_algorithm: Literal["HS256", "HS384", "HS512"] = "HS256"
    log_level: str = "INFO"
    # Absent → generated once into SECRET_KEY_FILE (see _resolve_secret_key).
    secret_key: SecretStr | None = None
    # Empty → DATA_DIR/secret_key.
    secret_key_file: Path | None = None
    swagger_enabled: bool = False
    # Outbound call to the GitHub API, through HTTP(S)_PROXY when set.
    update_check_enabled: bool = True
    wg_autostart: bool = True

    # Comma-separated IPs/CIDRs of reverse proxies whose X-Forwarded-* headers
    # are trusted. Empty (default) → forwarded headers are ignored, only the
    # socket peer / real scheme are used.
    trusted_proxies: str = ""
    rate_limit_enabled: bool = True
    rate_limit_window: int = Field(default=60, validation_alias="RATE_LIMIT_WINDOW_SECONDS")
    rate_limit_max: int = Field(default=100, validation_alias="RATE_LIMIT_MAX_REQUESTS")
    # RATE_LIMIT_AUTH_MAX is the name read by earlier releases.
    rate_limit_auth_max: int = Field(
        default=5,
        validation_alias=AliasChoices("RATE_LIMIT_AUTH_MAX_REQUESTS", "RATE_LIMIT_AUTH_MAX"),
    )

    # Audit log retention: events beyond either bound are pruned after each write.
    audit_max_events: int = 10000
    audit_retention_days: int = 90
    # Copy of every audit event sent to a syslog server; empty host = not sent.
    audit_syslog_host: str | None = Field(default=None, max_length=255)
    # Empty: 6514 with tls (RFC 5425), 514 with udp and tcp.
    audit_syslog_port: int | None = Field(default=None, ge=1, le=65535)
    audit_syslog_protocol: Literal["udp", "tcp", "tls"] = "udp"
    # CA (PEM) that signs the certificate of the syslog server with tls; empty:
    # the CAs of the system. The certificate and its host name are always checked.
    audit_syslog_ca_file: Path | None = None

    # Personal Access Tokens: false refuses every token, already issued ones included.
    api_keys_enabled: bool = True

    # OIDC and SMTP: a variable that is set wins over the value saved in the UI,
    # whose field is then shown locked. None means "not set": the UI value is used.
    oidc_enabled: bool | None = None
    oidc_only: bool | None = None
    oidc_issuer: str | None = Field(default=None, max_length=512)
    oidc_client_id: str | None = Field(default=None, max_length=255)
    oidc_client_secret: SecretStr | None = Field(default=None, max_length=512)
    oidc_redirect_uri: str | None = Field(default=None, max_length=512)
    oidc_post_logout_redirect_uri: str | None = Field(default=None, max_length=512)
    oidc_scope: str | None = Field(default=None, max_length=255)
    smtp_host: str | None = Field(default=None, max_length=255)
    smtp_port: int | None = Field(default=None, ge=1, le=65535)
    smtp_username: str | None = Field(default=None, max_length=255)
    smtp_password: SecretStr | None = Field(default=None, max_length=255)
    smtp_security: Literal["none", "starttls", "tls"] | None = None
    # MAIL_FROM is the name documented by earlier releases (which never applied it).
    smtp_from: str | None = Field(
        default=None, max_length=255, validation_alias=AliasChoices("SMTP_FROM", "MAIL_FROM")
    )

    @field_validator(
        "oidc_enabled",
        "oidc_only",
        "oidc_issuer",
        "oidc_client_id",
        "oidc_client_secret",
        "oidc_redirect_uri",
        "oidc_post_logout_redirect_uri",
        "oidc_scope",
        "smtp_host",
        "smtp_port",
        "smtp_username",
        "smtp_password",
        "smtp_security",
        "smtp_from",
        "audit_syslog_host",
        "audit_syslog_port",
        "audit_syslog_ca_file",
        mode="before",
    )
    @classmethod
    def empty_is_unset(cls, value: object) -> object:
        """Treat an empty variable (``OIDC_ISSUER=`` in a compose file) as not set."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("db_path", mode="before")
    @classmethod
    def normalize_db_path(cls, value: object) -> str:
        """Turn a plain path or a sync URL into an async SQLAlchemy URL ("" = default)."""
        if value is None:
            return ""

        raw = str(value).strip().strip('"').strip("'")
        if not raw or raw.startswith("${"):
            return ""

        if "://" not in raw:
            # Treat plain path values as sqlite db file paths.
            if raw.startswith("/"):
                return f"sqlite+aiosqlite:///{raw}"
            return f"sqlite+aiosqlite:///./{raw}"

        if raw.startswith("sqlite:///"):
            return raw.replace("sqlite:///", "sqlite+aiosqlite:///", 1)

        if raw.startswith("postgres://"):
            return raw.replace("postgres://", "postgresql+asyncpg://", 1)

        if raw.startswith("postgresql://") and not raw.startswith("postgresql+asyncpg://"):
            return raw.replace("postgresql://", "postgresql+asyncpg://", 1)

        return raw

    @model_validator(mode="after")
    def _default_db_path(self) -> AppSettings:
        """Default to a SQLite database stored in DATA_DIR."""
        if not self.db_path:
            self.db_path = f"sqlite+aiosqlite:///{self.data_dir}/wireguard_ui.db"
        return self

    def signing_key(self) -> str:
        """Return the secret key that signs session and OIDC flow tokens."""
        if self.secret_key is None:
            raise RuntimeError("The secret key is resolved by get_settings()")
        return self.secret_key.get_secret_value()


def _read_key_file(key_file: Path) -> str:
    """Return the key stored in ``key_file``, waiting while another worker writes it."""
    deadline = time.monotonic() + _KEY_FILE_WAIT_SECONDS
    while True:
        key = key_file.read_text(encoding="utf-8").strip()
        if key or time.monotonic() >= deadline:
            return key
        time.sleep(0.05)


def _load_or_create_key_file(key_file: Path) -> str:
    """Return the key of ``key_file``, creating it first if it does not exist.

    The file is created with ``O_CREAT | O_EXCL`` and mode ``0600``: when several
    workers start together, exactly one of them writes the key and the others
    read it, so they all sign tokens with the same key.
    """
    key_file.parent.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        key = _read_key_file(key_file)
        if not key:
            raise RuntimeError(
                f"The secret key file {key_file} is empty: delete it to generate a new "
                "key, or set SECRET_KEY"
            ) from None
        return key

    key = secrets.token_urlsafe(64)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(key)
        handle.flush()
        os.fsync(handle.fileno())
    logger.warning("No SECRET_KEY provided; generated a random key in %s", key_file)
    return key


def _resolve_secret_key(settings: AppSettings) -> SecretStr:
    """Return SECRET_KEY, or the key of SECRET_KEY_FILE, generated on first start.

    Never falls back to a built-in or in-memory key: when no key can be read or
    stored, the application refuses to start.
    """
    provided = settings.secret_key.get_secret_value().strip() if settings.secret_key else ""
    if provided in PLACEHOLDER_SECRET_KEYS:
        logger.warning("SECRET_KEY is a published sample value; it is ignored")
        provided = ""
    if provided:
        return SecretStr(provided)

    key_file = settings.secret_key_file or settings.data_dir / SECRET_KEY_FILE_NAME
    try:
        return SecretStr(_load_or_create_key_file(key_file))
    except OSError as exc:
        raise RuntimeError(
            f"Cannot read or create the secret key file {key_file} ({exc.strerror}): "
            "set SECRET_KEY, or make DATA_DIR writable"
        ) from exc


@lru_cache(maxsize=1)
def get_settings() -> AppSettings:
    """Return the cached settings, with the secret key resolved."""
    settings = AppSettings()
    settings.secret_key = _resolve_secret_key(settings)
    return settings


app_settings = get_settings()
