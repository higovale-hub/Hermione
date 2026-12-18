"""Add user_memories table and enable pgvector extension when available.

Revision ID: 006
Revises: 005
Create Date: 2026-12-18
"""

from alembic import op
import sqlalchemy as sa


revision = "006"
down_revision = "005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    # Attempt to enable pgvector extension safely inside a savepoint so standard
    # PostgreSQL containers without pgvector installed do not fail the migration.
    if bind.dialect.name == "postgresql":
        try:
            with bind.begin_nested():
                bind.execute(sa.text("CREATE EXTENSION IF NOT EXISTS vector"))
        except Exception:
            pass

    if "user_memories" not in existing_tables:
        op.create_table(
            "user_memories",
            sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
            sa.Column(
                "user_id",
                sa.UUID(),
                sa.ForeignKey("users.id", ondelete="CASCADE"),
                nullable=False,
            ),
            sa.Column("category", sa.String(40), nullable=False, server_default="fact"),
            sa.Column("content", sa.Text(), nullable=False),
            sa.Column("importance", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("source", sa.String(30), nullable=False, server_default="chat"),
            sa.Column("embedding", sa.JSON(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_user_memories_user_id", "user_memories", ["user_id"])
        op.create_index("ix_user_memories_category", "user_memories", ["category"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if "user_memories" in existing_tables:
        op.drop_table("user_memories")
