"""delete the personal access tokens left behind by deleted users

Revision ID: 0009
Revises: 0008
Create Date: 2027-01-02
"""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Deleting a user used to keep their tokens. Either the owner no longer exists,
    # or SQLite gave its id to a newer account: the token is then older than its user.
    op.execute("""
        DELETE FROM personal_access_tokens
        WHERE NOT EXISTS (
            SELECT 1 FROM users
            WHERE users.id = personal_access_tokens.user_id
              AND users.created_at <= personal_access_tokens.created_at
        )
    """)


def downgrade() -> None:
    # The deleted tokens cannot be restored, and must not be.
    pass
