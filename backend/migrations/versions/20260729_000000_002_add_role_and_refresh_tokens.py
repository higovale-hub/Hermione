"""Add role column to users and create refresh_tokens table.

Revision ID: 002
Revises: 001
Create Date: 2026-07-29

This migration:
1. Adds 'role' column to users with server_default 'user' (non-locking on PostgreSQL)
2. Promotes the first user (by created_at) to 'owner'
3. Creates refresh_tokens table for token rotation
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers
revision = "002"
down_revision = "001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Step 1: Add role column with server_default (non-locking ADD COLUMN on PostgreSQL)
    op.add_column(
        "users",
        sa.Column("role", sa.String(20), nullable=False, server_default="user"),
    )

    # Step 2: Promote first user to owner
    op.execute(
        """
        UPDATE users SET role = 'owner'
        WHERE id = (SELECT id FROM users ORDER BY created_at ASC LIMIT 1)
        """
    )

    # Step 3: Create refresh_tokens table
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "is_revoked", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )

    # Create indexes
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_index("ix_refresh_tokens_token_hash", "refresh_tokens", ["token_hash"])


def downgrade() -> None:
    op.drop_index("ix_refresh_tokens_token_hash", table_name="refresh_tokens")
    op.drop_index("ix_refresh_tokens_user_id", table_name="refresh_tokens")
    op.drop_table("refresh_tokens")
    op.drop_column("users", "role")
