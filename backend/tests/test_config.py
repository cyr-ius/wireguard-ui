"""Secret key resolution: no built-in key, one key file shared by every worker."""

from __future__ import annotations

import stat
from pathlib import Path

import pytest
from pydantic import SecretStr

from backend.app.config import (
    LEGACY_PLACEHOLDER_SECRET_KEY,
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
    [("explicit-key", False), (LEGACY_PLACEHOLDER_SECRET_KEY, True), ("", True)],
)
def test_only_a_real_secret_key_skips_the_key_file(
    tmp_path: Path, secret_key: str, uses_file: bool
) -> None:
    key = _resolve_secret_key(_settings(tmp_path, secret_key))

    assert (tmp_path / "secret_key").exists() is uses_file
    assert key.get_secret_value() != LEGACY_PLACEHOLDER_SECRET_KEY


def test_unwritable_key_file_blocks_the_start(tmp_path: Path) -> None:
    # A regular file where the data directory should be: nothing can be created.
    blocker = tmp_path / "not-a-directory"
    blocker.write_text("")

    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        _resolve_secret_key(_settings(blocker))


def test_secret_key_is_masked() -> None:
    settings = _settings(Path("/nonexistent"), "do-not-print-me")

    assert "do-not-print-me" not in repr(settings)
