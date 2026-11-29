"""add oidc_issuer and oidc_subject to users (OIDC identity = issuer + sub)

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29
"""

import sqlalchemy as sa

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Nullable: local accounts have none, and existing OIDC accounts are bound
    # to their (issuer, sub) at their next login with a verified email.
    op.add_column(
        "users", sa.Column("oidc_issuer", sa.String(length=512), nullable=True)
    )
    op.add_column(
        "users", sa.Column("oidc_subject", sa.String(length=255), nullable=True)
    )
    op.create_index(
        "ix_users_oidc_identity",
        "users",
        ["oidc_issuer", "oidc_subject"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_users_oidc_identity", table_name="users")
    op.drop_column("users", "oidc_subject")
    op.drop_column("users", "oidc_issuer")
