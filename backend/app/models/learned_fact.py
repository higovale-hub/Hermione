"""LearnedFact model."""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class LearnedFact(Base):
    """Learned fact model - represents knowledge extracted from conversations about a Person."""

    __tablename__ = "learned_facts"

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, default=uuid.uuid4
    )
    person_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("persons.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    confidence: Mapped[float] = mapped_column(default=0.5)
    source: Mapped[str] = mapped_column(String(20), default="inferred")
    learned_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False
    )
    last_reinforced: Mapped[datetime | None] = mapped_column(nullable=True)
    reinforcement_count: Mapped[int] = mapped_column(default=1)
    is_sensitive: Mapped[bool] = mapped_column(default=False)

    # Relationships
    person: Mapped["Person"] = relationship("Person", back_populates="learned_facts")

    def __repr__(self) -> str:
        return (
            f"<LearnedFact(id={self.id}, person_id={self.person_id}, "
            f"category={self.category}, confidence={self.confidence})>"
        )
