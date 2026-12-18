"""Add user_integrations table for encrypted third-party OAuth tokens.

Revision ID: 005
Revises: 004
Create Date: 2026-12-18
"""

from alembic import op
import sqlalchemy as sa


revision = "005"
down_revision = "004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "user_integrations" not in existing_tables:
        op.create_table(
            "user_integrations",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.UUID(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("provider", sa.String(40), nullable=False),
            sa.Column("account_email", sa.String(255), nullable=True),
            sa.Column("access_token_encrypted", sa.Text(), nullable=True),
            sa.Column("refresh_token_encrypted", sa.Text(), nullable=True),
            sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("scopes", sa.JSON(), nullable=False, server_default=sa.text("'[]'::json")),
            sa.Column("extra_data", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("user_id", "provider", name="uq_user_integrations_user_provider"),
        )
        op.create_index("ix_user_integrations_user_id", "user_integrations", ["user_id"])
        op.create_index("ix_user_integrations_provider", "user_integrations", ["provider"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "user_integrations" in existing_tables:
        op.drop_table("user_integrations")
