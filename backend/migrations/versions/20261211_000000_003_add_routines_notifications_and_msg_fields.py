"""Add routines, push_tokens, notification_preferences, and message metadata columns.

Revision ID: 003
Revises: 002
Create Date: 2026-12-11
"""

from alembic import op
import sqlalchemy as sa


# revision identifiers
revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Add metadata columns to conversations and messages (idempotent)
    conv_cols = {c["name"] for c in inspector.get_columns("conversations")}
    if "last_personality_mode" not in conv_cols:
        op.add_column(
            "conversations",
            sa.Column("last_personality_mode", sa.String(20), nullable=True),
        )

    msg_cols = {c["name"] for c in inspector.get_columns("messages")}
    if "intent" not in msg_cols:
        op.add_column(
            "messages",
            sa.Column("intent", sa.String(50), nullable=True),
        )
    if "personality_mode" not in msg_cols:
        op.add_column(
            "messages",
            sa.Column("personality_mode", sa.String(20), nullable=True),
        )

    # Create routines table if not already created by create_all
    if "routines" not in existing_tables:
        op.create_table(
            "routines",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.UUID(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("name", sa.String(64), nullable=False),
            sa.Column("trigger", sa.JSON(), nullable=False),
            sa.Column("actions", sa.JSON(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_routines_user_id", "routines", ["user_id"])

    # Create push_tokens table if not already created by create_all
    if "push_tokens" not in existing_tables:
        op.create_table(
            "push_tokens",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.UUID(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("token", sa.String(512), nullable=False),
            sa.Column("platform", sa.String(20), nullable=False, server_default="unknown"),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("user_id", "token", name="uq_push_tokens_user_token"),
        )
        op.create_index("ix_push_tokens_user_id", "push_tokens", ["user_id"])

    # Create notification_preferences table if not already created by create_all
    if "notification_preferences" not in existing_tables:
        op.create_table(
            "notification_preferences",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.UUID(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
                unique=True,
            ),
            sa.Column("enabled", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_notification_preferences_user_id", "notification_preferences", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_notification_preferences_user_id", table_name="notification_preferences")
    op.drop_table("notification_preferences")

    op.drop_index("ix_push_tokens_user_id", table_name="push_tokens")
    op.drop_table("push_tokens")

    op.drop_index("ix_routines_user_id", table_name="routines")
    op.drop_table("routines")

    op.drop_column("messages", "personality_mode")
    op.drop_column("messages", "intent")
    op.drop_column("conversations", "last_personality_mode")
