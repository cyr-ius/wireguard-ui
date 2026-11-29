"""Password policy and generation of compliant random passwords."""

from __future__ import annotations

import secrets
import string

PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 256

# Symbols of generated passwords: no quote, backslash or space, so a password
# printed by the CLI can be pasted as-is in a shell or a login form.
_GENERATED_SYMBOLS = "-_.!@#%+=:,"
_GENERATED_ALPHABET = (
    string.ascii_lowercase + string.ascii_uppercase + string.digits + _GENERATED_SYMBOLS
)
_GENERATED_LENGTH = 20


def password_policy_errors(password: str) -> list[str]:
    """Return the rules of the password policy that ``password`` breaks (empty if none)."""
    errors: list[str] = []
    if len(password) < PASSWORD_MIN_LENGTH:
        errors.append(f"at least {PASSWORD_MIN_LENGTH} characters")
    if not any(c.islower() for c in password):
        errors.append("a lowercase letter")
    if not any(c.isupper() for c in password):
        errors.append("an uppercase letter")
    if not any(c.isdigit() for c in password):
        errors.append("a digit")
    if all(c.isalnum() for c in password):
        errors.append("a non-alphanumeric character")
    return errors


def check_password_policy(password: str) -> str:
    """Return ``password`` unchanged, or raise ``ValueError`` naming the missing rules."""
    errors = password_policy_errors(password)
    if errors:
        raise ValueError("Password must contain " + ", ".join(errors))
    return password


def generate_password() -> str:
    """Return a random password that satisfies the password policy."""
    while True:
        password = "".join(
            secrets.choice(_GENERATED_ALPHABET) for _ in range(_GENERATED_LENGTH)
        )
        if not password_policy_errors(password):
            return password
