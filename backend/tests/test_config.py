"""Secret key resolution: no built-in key, one key file shared by every worker."""

from __future__ import annotations

import re
import stat
from pathlib import Path

import pytest
from pydantic import SecretStr

from backend.app.config import (
    PLACEHOLDER_SECRET_KEYS,
    AppSettings,
    _resolve_secret_key,
)


def _settings(data_dir: Path, secret_key: str | None = None) -> AppSettings:
    """Return settings that read nothing from the environment or a .env file."""
    return AppSettings(
        _env_file=None,
        data_dir=data_dir,
        secret_key=SecretStr(secret_key) if secret_key is not None else None,
    )


def test_generated_key_is_private_and_reused(tmp_path: Path) -> None:
    first = _resolve_secret_key(_settings(tmp_path))
    key_file = tmp_path / "secret_key"

    assert stat.S_IMODE(key_file.stat().st_mode) == 0o600
    assert len(first.get_secret_value()) >= 64
    # A second worker, or a restart, reads the same key instead of creating one.
    assert _resolve_secret_key(_settings(tmp_path)) == first


@pytest.mark.parametrize(
    ("secret_key", "uses_file"),
    [
        ("explicit-key", False),
        ("", True),
        *((key, True) for key in sorted(PLACEHOLDER_SECRET_KEYS)),
    ],
)
def test_only_a_real_secret_key_skips_the_key_file(
    tmp_path: Path, secret_key: str, uses_file: bool
) -> None:
    key = _resolve_secret_key(_settings(tmp_path, secret_key))

    assert (tmp_path / "secret_key").exists() is uses_file
    assert key.get_secret_value() not in PLACEHOLDER_SECRET_KEYS


def test_unwritable_key_file_blocks_the_start(tmp_path: Path) -> None:
    # A regular file where the data directory should be: nothing can be created.
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("")

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        _resolve_secret_key(_settings(blocker))


def test_secret_key_is_masked() -> None:
    settings = _settings(Path("/nonexistent"), "do-not-print-me")

    assert "do-not-print-me" not in repr(settings)


ENV_EXAMPLE = Path(__file__).resolve().parents[2] / ".env.example"
READ_OUTSIDE_SETTINGS = frozenset(
    {"HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "TLS_CERTFILE", "TLS_KEYFILE", "TLS_CLIENT_CA"}
)


def test_every_documented_variable_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    names = re.findall(r"^# ([A-Z][A-Z0-9_]+)=", ENV_EXAMPLE.read_text(), re.MULTILINE)
    # Read by httpx (proxy) and by docker/entrypoint.sh (TLS), not by the settings.
    names = [name for name in names if name not in READ_OUTSIDE_SETTINGS]
    # Variables whose effect cannot be seen from a sample value.
    sample = {
        "DATA_DIR": "/tmp/x",
        "DATABASE_URL": "/tmp/x.db",
        "SECRET_KEY_FILE": "/tmp/k",
        "OIDC_ENABLED": "true",
        "OIDC_ONLY": "true",
        "SMTP_PORT": "25",
        "SMTP_SECURITY": "tls",
        "AUDIT_SYSLOG_PROTOCOL": "tcp",
        "AUDIT_SYSLOG_PORT": "1514",
    }
    defaults = AppSettings(_env_file=None)

    unread = []
    for name in names:
        field = next(
            (f for f, info in AppSettings.model_fields.items() if _reads(name, f, info)),
            None,
        )
        if field is None:
            unread.append(name)
            continue
        monkeypatch.setenv(name, sample.get(name, _changed(getattr(defaults, field))))
        assert getattr(AppSettings(_env_file=None), field) != getattr(defaults, field), name
        monkeypatch.delenv(name)
    assert names and unread == []


def _reads(name: str, field: str, info: object) -> bool:
    """Return True when the settings field ``field`` is read from the variable ``name``."""
    alias = getattr(info, "validation_alias", None)
    choices = getattr(alias, "choices", None) or ([alias] if alias else [field.upper()])
    return name in [str(c).upper() for c in choices]


def _changed(value: object) -> str:
    """Return the text of a value that differs from ``value``."""
    if isinstance(value, bool):
        return str(not value).lower()
    if isinstance(value, int):
        return str(value + 1)
    if value == "HS256":
        return "HS512"
    return "changed"


@pytest.mark.parametrize(
    ("earlier_name", "field", "value"),
    [
        ("DB_PATH", "db_path", "sqlite+aiosqlite:////tmp/old.db"),
        ("DB_ECHO", "db_echo", True),
        ("ACCESS_TOKEN_EXPIRE_MINUTES", "access_token_expire_minutes", 15),
        ("MAIL_FROM", "smtp_from", "sender@example.test"),
    ],
)
def test_earlier_variable_names_are_still_read(
    monkeypatch: pytest.MonkeyPatch, earlier_name: str, field: str, value: object
) -> None:
    for name in ("DATABASE_URL", "DATABASE_ECHO", "TOKEN_EXPIRE_MINUTES"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(earlier_name, str(value).lower() if isinstance(value, bool) else str(value))

    assert getattr(AppSettings(_env_file=None), field) == value
