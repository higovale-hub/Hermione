"""Add agent_action_approvals (Human-in-the-Loop) and agent_action_logs (audit) tables.

Revision ID: 007
Revises: 006
Create Date: 2026-12-18
"""

from alembic import op
import sqlalchemy as sa


revision = "007"
down_revision = "006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "agent_action_approvals" not in existing_tables:
        op.create_table(
            "agent_action_approvals",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.UUID(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("conversation_id", sa.String(120), nullable=False),
            sa.Column("tool_name", sa.String(100), nullable=False),
            sa.Column("display_name", sa.String(150), nullable=False),
            sa.Column("risk_level", sa.String(30), nullable=False, server_default="external_action"),
            sa.Column("arguments", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
            sa.Column("summary", sa.Text(), nullable=False),
            sa.Column("status", sa.String(20), nullable=False, server_default="pending"),
            sa.Column("result", sa.Text(), nullable=True),
            sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_agent_action_approvals_user_id", "agent_action_approvals", ["user_id"])
        op.create_index("ix_agent_action_approvals_conversation_id", "agent_action_approvals", ["conversation_id"])
        op.create_index("ix_agent_action_approvals_status", "agent_action_approvals", ["status"])

    if "agent_action_logs" not in existing_tables:
        op.create_table(
            "agent_action_logs",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.UUID(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("conversation_id", sa.String(120), nullable=False, server_default=""),
            sa.Column("tool_name", sa.String(100), nullable=False),
            sa.Column("display_name", sa.String(150), nullable=False),
            sa.Column("risk_level", sa.String(30), nullable=False, server_default="read"),
            sa.Column("arguments", sa.JSON(), nullable=False, server_default=sa.text("'{}'::json")),
            sa.Column("status", sa.String(24), nullable=False, server_default="success"),
            sa.Column("result_preview", sa.Text(), nullable=False, server_default=""),
            sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("approval_id", sa.UUID(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_agent_action_logs_user_id", "agent_action_logs", ["user_id"])
        op.create_index("ix_agent_action_logs_tool_name", "agent_action_logs", ["tool_name"])
        op.create_index("ix_agent_action_logs_created_at", "agent_action_logs", ["created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "agent_action_logs" in existing_tables:
        op.drop_table("agent_action_logs")
    if "agent_action_approvals" in existing_tables:
        op.drop_table("agent_action_approvals")
