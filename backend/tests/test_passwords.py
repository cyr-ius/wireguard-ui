"""Password policy: 12 characters, lowercase, uppercase, digit and symbol."""

from __future__ import annotations

import pytest

from backend.app.services.passwords import (
    check_password_policy,
    generate_password,
    password_policy_errors,
)


@pytest.mark.parametrize(
    ("password", "missing"),
    [
        ("Short-pw1", "at least 12 characters"),
        ("ALL-UPPER-CASE-1", "a lowercase letter"),
        ("all-lower-case-1", "an uppercase letter"),
        ("No-Digits-At-All", "a digit"),
        ("NoSymbolAtAll123", "a non-alphanumeric character"),
    ],
)
def test_each_rule_is_enforced(password: str, missing: str) -> None:
    assert password_policy_errors(password) == [missing]
    with pytest.raises(ValueError, match=missing):
        check_password_policy(password)


def test_generated_passwords_follow_the_policy() -> None:
    passwords = {generate_password() for _ in range(50)}

    assert len(passwords) == 50
    assert all(password_policy_errors(p) == [] for p in passwords)
