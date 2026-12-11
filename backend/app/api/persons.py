"""Person management API endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.schemas.person import (
    CreatePersonRequest,
    FactResponse,
    PersonDetailResponse,
    PersonResponse,
    UpdatePersonRequest,
)
from app.core.auth import get_current_user
from app.models.database import get_db
from app.models.learned_fact import LearnedFact
from app.models.person import Person
from app.models.user import User

router = APIRouter()


@router.get("/", response_model=list[PersonResponse])
async def list_persons(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all persons for the authenticated user."""
    result = await db.execute(
        select(Person).where(Person.user_id == current_user.id)
    )
    persons = result.scalars().all()
    return persons


@router.post("/", response_model=PersonResponse, status_code=status.HTTP_201_CREATED)
async def create_person(
    request: CreatePersonRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new person for the authenticated user."""
    # Check name uniqueness within the same user
    existing = await db.execute(
        select(Person).where(
            Person.user_id == current_user.id,
            Person.name == request.name,
        )
    )
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A person with this name already exists",
        )

    person = Person(
        user_id=current_user.id,
        name=request.name,
        nicknames=request.nicknames,
        personality_config=request.personality_config.model_dump(),
        preferences=request.preferences,
    )
    db.add(person)
    await db.flush()
    await db.refresh(person)
    return person


@router.get("/{person_id}", response_model=PersonDetailResponse)
async def get_person(
    person_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get a person with their learned facts."""
    result = await db.execute(
        select(Person)
        .where(Person.id == person_id, Person.user_id == current_user.id)
        .options(selectinload(Person.learned_facts))
    )
    person = result.scalar_one_or_none()

    if person is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Person not found",
        )

    return person


@router.put("/{person_id}", response_model=PersonResponse)
async def update_person(
    person_id: uuid.UUID,
    request: UpdatePersonRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update a person's fields (partial update)."""
    result = await db.execute(
        select(Person).where(Person.id == person_id, Person.user_id == current_user.id)
    )
    person = result.scalar_one_or_none()

    if person is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Person not found",
        )

    # Only update fields that were provided
    update_data = request.model_dump(exclude_unset=True)
    if "personality_config" in update_data and update_data["personality_config"] is not None:
        update_data["personality_config"] = request.personality_config.model_dump()

    for field, value in update_data.items():
        if value is not None:
            setattr(person, field, value)

    await db.flush()
    await db.refresh(person)
    return person


@router.delete("/{person_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_person(
    person_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a person and all associated facts (cascade)."""
    result = await db.execute(
        select(Person).where(Person.id == person_id, Person.user_id == current_user.id)
    )
    person = result.scalar_one_or_none()

    if person is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Person not found",
        )

    await db.delete(person)
    await db.flush()


@router.get("/{person_id}/facts", response_model=list[FactResponse])
async def list_facts(
    person_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List learned facts for a person, ordered by confidence descending."""
    # Verify person belongs to user
    person_result = await db.execute(
        select(Person).where(Person.id == person_id, Person.user_id == current_user.id)
    )
    if person_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Person not found",
        )

    result = await db.execute(
        select(LearnedFact)
        .where(LearnedFact.person_id == person_id)
        .order_by(LearnedFact.confidence.desc())
    )
    facts = result.scalars().all()
    return facts


@router.delete("/{person_id}/facts/{fact_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_fact(
    person_id: uuid.UUID,
    fact_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a specific learned fact."""
    # Verify person belongs to user
    person_result = await db.execute(
        select(Person).where(Person.id == person_id, Person.user_id == current_user.id)
    )
    if person_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Person not found",
        )

    # Find the fact and verify it belongs to the specified person
    fact_result = await db.execute(
        select(LearnedFact).where(
            LearnedFact.id == fact_id,
            LearnedFact.person_id == person_id,
        )
    )
    fact = fact_result.scalar_one_or_none()

    if fact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fact not found",
        )

    await db.delete(fact)
    await db.flush()
