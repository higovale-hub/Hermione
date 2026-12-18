"""Routines CRUD API endpoints."""

import re
import uuid
from datetime import datetime, timezone
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.models.database import get_db
from app.models.routine import Routine
from app.models.user import User

router = APIRouter()

_TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_VALID_OPERATORS = {">", "<", "==", "!=", ">=", "<="}


class DeviceConditionSchema(BaseModel):
    device_id: str = Field(..., min_length=1, max_length=100)
    property: str = Field(..., min_length=1, max_length=64)
    operator: str
    value: Any

    @model_validator(mode="after")
    def validate_operator(self):
        if self.operator not in _VALID_OPERATORS:
            raise ValueError(f"Operator must be one of {sorted(_VALID_OPERATORS)}")
        return self


class RoutineTriggerSchema(BaseModel):
    type: Literal["time", "condition"]
    time: str | None = None
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] | None = None
    condition: DeviceConditionSchema | None = None

    @model_validator(mode="after")
    def validate_trigger(self):
        if self.type == "time":
            if not self.time or not _TIME_RE.match(self.time):
                raise ValueError("Time trigger requires 'time' in HH:MM format (00:00-23:59)")
        elif self.type == "condition":
            if self.condition is None:
                raise ValueError("Condition trigger requires a 'condition' object")
        return self


class RoutineActionSchema(BaseModel):
    type: Literal["iot", "agent_prompt", "morning_briefing"] | None = None
    device_id: str | None = Field(default=None, min_length=1, max_length=100)
    action: str | None = Field(default=None, min_length=1, max_length=50)
    params: dict[str, Any] | None = None
    prompt: str | None = Field(default=None, min_length=2, max_length=2000)
    city: str | None = Field(default=None, min_length=2, max_length=80)

    @model_validator(mode="after")
    def validate_action_shape(self):
        if self.type == "agent_prompt":
            if not self.prompt:
                raise ValueError("Action type 'agent_prompt' requires a 'prompt'")
        elif self.type == "morning_briefing":
            return self
        else:
            if not self.device_id or not self.action:
                raise ValueError("IoT action requires 'device_id' and 'action'")
        return self


class MorningBriefingConfigRequest(BaseModel):
    time: str = Field(default="07:30", description="Horário HH:MM")
    city: str = Field(default="São Paulo", min_length=2, max_length=80)
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(default_factory=list)
    is_active: bool = True

    @model_validator(mode="after")
    def validate_time(self):
        if not _TIME_RE.match(self.time):
            raise ValueError("Field 'time' must be in HH:MM format (00:00-23:59)")
        return self


class MorningBriefingRunRequest(BaseModel):
    city: str = Field(default="São Paulo", min_length=2, max_length=80)
    deliver: bool = False


class RoutineCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    trigger: RoutineTriggerSchema
    actions: list[RoutineActionSchema] = Field(..., min_length=1, max_length=20)
    is_active: bool = True


class RoutineUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=64)
    trigger: RoutineTriggerSchema | None = None
    actions: list[RoutineActionSchema] | None = Field(default=None, min_length=1, max_length=20)
    is_active: bool | None = None


class RoutineResponse(BaseModel):
    id: str
    name: str
    trigger: dict[str, Any]
    actions: list[dict[str, Any]]
    is_active: bool
    created_at: datetime
    updated_at: datetime


def _serialize_routine(routine: Routine) -> RoutineResponse:
    return RoutineResponse(
        id=str(routine.id),
        name=routine.name,
        trigger=routine.trigger,
        actions=routine.actions,
        is_active=routine.is_active,
        created_at=routine.created_at or datetime.now(timezone.utc),
        updated_at=routine.updated_at or datetime.now(timezone.utc),
    )


@router.get("/", response_model=list[RoutineResponse])
async def list_routines(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """List all automation routines belonging to the authenticated user."""
    result = await db.execute(
        select(Routine)
        .where(Routine.user_id == current_user.id)
        .order_by(Routine.created_at.desc())
    )
    routines = result.scalars().all()
    return [_serialize_routine(r) for r in routines]


@router.post("/", response_model=RoutineResponse, status_code=status.HTTP_201_CREATED)
async def create_routine(
    request: RoutineCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Create a new automation routine (IoT, agent_prompt, or morning_briefing)."""
    routine = Routine(
        user_id=current_user.id,
        name=request.name.strip(),
        trigger=request.trigger.model_dump(exclude_none=True),
        actions=[a.model_dump(exclude_none=True) for a in request.actions],
        is_active=request.is_active,
    )
    db.add(routine)
    await db.flush()
    await db.refresh(routine)
    return _serialize_routine(routine)


@router.post("/morning-briefing", response_model=RoutineResponse)
async def upsert_morning_briefing_routine(
    request: MorningBriefingConfigRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Configure or update the user's daily Morning Briefing proactive routine."""
    trigger: dict[str, Any] = {"type": "time", "time": request.time}
    if request.days:
        trigger["days"] = list(request.days)
    actions = [{"type": "morning_briefing", "city": request.city.strip()}]

    result = await db.execute(
        select(Routine).where(
            Routine.user_id == current_user.id,
            Routine.name == "Briefing Matinal",
        )
    )
    existing = result.scalar_one_or_none()
    if existing is not None:
        existing.trigger = trigger
        existing.actions = actions
        existing.is_active = request.is_active
        routine = existing
    else:
        routine = Routine(
            user_id=current_user.id,
            name="Briefing Matinal",
            trigger=trigger,
            actions=actions,
            is_active=request.is_active,
        )
        db.add(routine)

    await db.flush()
    await db.refresh(routine)
    return _serialize_routine(routine)


@router.post("/morning-briefing/run-now")
async def run_morning_briefing_now(
    request: MorningBriefingRunRequest | None = None,
    current_user: User = Depends(get_current_user),
):
    """Generate (and optionally deliver via Push/Telegram) the Morning Briefing immediately."""
    from app.core.proactive import generate_morning_briefing

    req = request or MorningBriefingRunRequest()
    return await generate_morning_briefing(
        current_user.id,
        city=req.city,
        deliver=req.deliver,
    )


@router.put("/{routine_id}", response_model=RoutineResponse)
async def update_routine(
    routine_id: uuid.UUID,
    request: RoutineUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update an existing routine belonging to the authenticated user."""
    result = await db.execute(
        select(Routine).where(
            Routine.id == routine_id,
            Routine.user_id == current_user.id,
        )
    )
    routine = result.scalar_one_or_none()
    if routine is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Routine not found",
        )

    if request.name is not None:
        routine.name = request.name.strip()
    if request.trigger is not None:
        routine.trigger = request.trigger.model_dump(exclude_none=True)
    if request.actions is not None:
        routine.actions = [a.model_dump(exclude_none=True) for a in request.actions]
    if request.is_active is not None:
        routine.is_active = request.is_active
    routine.updated_at = datetime.now(timezone.utc)

    await db.flush()
    await db.refresh(routine)
    return _serialize_routine(routine)


@router.patch("/{routine_id}/toggle", response_model=RoutineResponse)
async def toggle_routine(
    routine_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Toggle the active state of a routine."""
    result = await db.execute(
        select(Routine).where(
            Routine.id == routine_id,
            Routine.user_id == current_user.id,
        )
    )
    routine = result.scalar_one_or_none()
    if routine is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Routine not found",
        )

    routine.is_active = not routine.is_active
    routine.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await db.refresh(routine)
    return _serialize_routine(routine)


@router.delete("/{routine_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_routine(
    routine_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a routine belonging to the authenticated user."""
    result = await db.execute(
        select(Routine).where(
            Routine.id == routine_id,
            Routine.user_id == current_user.id,
        )
    )
    routine = result.scalar_one_or_none()
    if routine is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Routine not found",
        )

    await db.delete(routine)
    await db.flush()
