"""Person model."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, JSON, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class Person(Base):
    """Person profile model - represents an individual recognized by Hermione."""

    __tablename__ = "persons"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    nicknames: Mapped[dict] = mapped_column(JSON, default=list)
    personality_config: Mapped[dict] = mapped_column(JSON, default=dict)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False
    )
    last_interaction: Mapped[datetime | None] = mapped_column(nullable=True)
    total_interactions: Mapped[int] = mapped_column(default=0)

    # Relationships
    user: Mapped["User"] = relationship("User", back_populates="persons")
    learned_facts: Mapped[list["LearnedFact"]] = relationship(
        "LearnedFact", back_populates="person", cascade="all, delete-orphan"
    )

    # Unique constraint: name per user
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_persons_user_id_name"),
    )

    def __repr__(self) -> str:
        return f"<Person(id={self.id}, name={self.name}, user_id={self.user_id})>"
