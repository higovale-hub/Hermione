"""Pydantic schemas for Person and LearnedFact API."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class PersonalityConfig(BaseModel):
    formality: float = Field(0.5, ge=0.0, le=1.0)
    humor: float = Field(0.5, ge=0.0, le=1.0)
    detail_level: Literal["concise", "normal", "detailed"] = "normal"
    language_style: Literal["informal", "neutral", "formal"] = "neutral"


class CreatePersonRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    nicknames: list[str] = []
    personality_config: PersonalityConfig = PersonalityConfig()
    preferences: dict = {}


class UpdatePersonRequest(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=100)
    nicknames: list[str] | None = None
    personality_config: PersonalityConfig | None = None
    preferences: dict | None = None


class PersonResponse(BaseModel):
    id: uuid.UUID
    name: str
    nicknames: list[str]
    personality_config: dict
    preferences: dict
    created_at: datetime
    last_interaction: datetime | None
    total_interactions: int
    model_config = {"from_attributes": True}


class FactResponse(BaseModel):
    id: uuid.UUID
    category: str
    content: str
    confidence: float
    source: str
    learned_at: datetime
    last_reinforced: datetime | None
    reinforcement_count: int
    is_sensitive: bool
    model_config = {"from_attributes": True}


class PersonDetailResponse(PersonResponse):
    learned_facts: list[FactResponse] = []
