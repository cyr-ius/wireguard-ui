"""SMTP settings CRUD helpers."""

from __future__ import annotations

from typing import cast

from fastapi_mail import ConnectionConfig, FastMail, MessageSchema, MessageType, NameEmail
from pydantic import SecretStr
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from ..exceptions import BadRequestError
from ..models import SmtpSettings
from ..schemas import SmtpSettingsResponse, SmtpSettingsUpdate
from .email import _resolve_mail_from

SMTP_DEFAULTS: dict = {
    "server": None,
    "port": 587,
    "username": None,
    "password": None,
    "from_address": "no-reply@wg.ui",
    "from_name": "WireGuard UI",
    "tls": True,
    "ssl": False,
    "verify": True,
    "default_language": "en",
}

# Schema field name → model field name
_PAYLOAD_TO_MODEL: dict[str, str] = {
    "smtp_server": "server",
    "smtp_port": "port",
    "smtp_username": "username",
    "smtp_from": "from_address",
    "smtp_from_name": "from_name",
    "smtp_tls": "tls",
    "smtp_ssl": "ssl",
    "smtp_verify": "verify",
    "default_email_language": "default_language",
}


async def get_or_create_smtp_settings(db: AsyncSession) -> SmtpSettings:
    """Return the single SmtpSettings row, creating it with defaults if absent."""
    smtp = (await db.exec(select(SmtpSettings))).one_or_none()
    if smtp is None:
        smtp = SmtpSettings()
        db.add(smtp)
        await db.commit()
        await db.refresh(smtp)
    return smtp


def build_smtp_response(smtp: SmtpSettings) -> SmtpSettingsResponse:
    """Map SmtpSettings to SmtpSettingsResponse (password excluded)."""
    return SmtpSettingsResponse(
        smtp_server=smtp.server,
        smtp_port=smtp.port,
        smtp_username=smtp.username,
        smtp_from=smtp.from_address,
        smtp_from_name=smtp.from_name,
        smtp_tls=smtp.tls,
        smtp_ssl=smtp.ssl,
        smtp_verify=smtp.verify,
        default_email_language=smtp.default_language or "en",
        smtp_configured=bool(smtp.server and smtp.port),
    )


def build_smtp_update_dict(payload: SmtpSettingsUpdate) -> dict:
    """Return model-field dict for only the fields explicitly set in the payload.

    Password is included only when non-blank and explicitly provided.
    """
    update: dict = {
        model_key: getattr(payload, schema_key)
        for schema_key, model_key in _PAYLOAD_TO_MODEL.items()
        if schema_key in payload.model_fields_set
    }
    if (
        "smtp_password" in payload.model_fields_set
        and payload.smtp_password
        and isinstance(payload.smtp_password, str)
        and payload.smtp_password.strip()
    ):
        update["password"] = payload.smtp_password
    return update


async def update_smtp_settings(db: AsyncSession, payload: SmtpSettingsUpdate) -> SmtpSettings:
    """Apply the fields set in ``payload``; a blank password keeps the saved one."""
    smtp = await get_or_create_smtp_settings(db)
    smtp.sqlmodel_update(build_smtp_update_dict(payload))
    db.add(smtp)
    await db.commit()
    await db.refresh(smtp)
    return smtp


async def reset_smtp_settings(db: AsyncSession) -> SmtpSettings:
    """Put every mail setting back to its default."""
    smtp = await get_or_create_smtp_settings(db)
    smtp.sqlmodel_update(SMTP_DEFAULTS)
    db.add(smtp)
    await db.commit()
    await db.refresh(smtp)
    return smtp


async def build_test_email(db: AsyncSession, recipient: str) -> tuple[FastMail, MessageSchema]:
    """Return a mailer and a test message for the saved SMTP settings.

    Raises BadRequestError when SMTP is not configured or has no valid sender.
    """
    smtp = (await db.exec(select(SmtpSettings))).one_or_none()
    if not smtp or not smtp.server or not smtp.port:
        raise BadRequestError("SMTP is not configured. Please save SMTP settings first.")
    try:
        mail_from = _resolve_mail_from(smtp)
    except ValueError as exc:
        raise BadRequestError(str(exc)) from exc

    mailer = FastMail(
        ConnectionConfig(
            MAIL_USERNAME=smtp.username or "",
            MAIL_PASSWORD=SecretStr(smtp.password or ""),
            MAIL_PORT=smtp.port,
            MAIL_SERVER=smtp.server,
            MAIL_STARTTLS=smtp.tls,
            MAIL_SSL_TLS=smtp.ssl,
            USE_CREDENTIALS=bool(smtp.username),
            VALIDATE_CERTS=smtp.verify,
            MAIL_FROM=mail_from,
            MAIL_FROM_NAME=smtp.from_name or "WireGuard UI",
        )
    )
    message = MessageSchema(
        subject="WireGuard UI — SMTP Test Email",
        recipients=cast(list[NameEmail], [recipient]),
        body=(
            "<h2>SMTP Configuration Test</h2>"
            "<p>Your SMTP settings are correctly configured.</p>"
            "<p>This test email was sent by <strong>WireGuard UI</strong>.</p>"
        ),
        subtype=MessageType.html,
    )
    return mailer, message
