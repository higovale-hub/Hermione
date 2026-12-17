"""Personal Assistant REST API endpoints: /tasks, /reminders, and /notes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.models.database import get_db
from app.models.productivity import PersonalNote, PersonalTask, Reminder
from app.models.user import User

tasks_router = APIRouter()
reminders_router = APIRouter()
notes_router = APIRouter()


# ============================================================================
# Schemas — Tasks
# ============================================================================


class TaskCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    priority: Literal["low", "medium", "high"] = "medium"
    due_at: datetime | None = None


class TaskUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=4000)
    status: Literal["pending", "done", "cancelled"] | None = None
    priority: Literal["low", "medium", "high"] | None = None
    due_at: datetime | None = None


class TaskResponse(BaseModel):
    id: str
    title: str
    description: str | None = None
    status: str
    priority: str
    due_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


def _serialize_task(task: PersonalTask) -> TaskResponse:
    now = datetime.now(timezone.utc)
    return TaskResponse(
        id=str(task.id),
        title=task.title,
        description=task.description,
        status=task.status,
        priority=task.priority,
        due_at=task.due_at,
        completed_at=task.completed_at,
        created_at=task.created_at or now,
        updated_at=task.updated_at or now,
    )


# ============================================================================
# Schemas — Reminders
# ============================================================================


class ReminderCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    remind_at: datetime
    recurrence: Literal["none", "daily", "weekly", "monthly"] = "none"


class ReminderUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    notes: str | None = Field(default=None, max_length=2000)
    remind_at: datetime | None = None
    status: Literal["scheduled", "sent", "snoozed", "cancelled"] | None = None
    recurrence: Literal["none", "daily", "weekly", "monthly"] | None = None


class ReminderSnoozeRequest(BaseModel):
    minutes: int = Field(default=15, ge=1, le=10080)


class ReminderResponse(BaseModel):
    id: str
    title: str
    notes: str | None = None
    remind_at: datetime
    status: str
    recurrence: str
    sent_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


def _serialize_reminder(rem: Reminder) -> ReminderResponse:
    now = datetime.now(timezone.utc)
    return ReminderResponse(
        id=str(rem.id),
        title=rem.title,
        notes=rem.notes,
        remind_at=rem.remind_at,
        status=rem.status,
        recurrence=rem.recurrence,
        sent_at=rem.sent_at,
        created_at=rem.created_at or now,
        updated_at=rem.updated_at or now,
    )


# ============================================================================
# Schemas — Notes & Lists
# ============================================================================


class NoteItem(BaseModel):
    text: str = Field(..., min_length=1, max_length=300)
    checked: bool = False


class NoteCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(default="", max_length=16000)
    category: Literal["note", "shopping_list", "idea", "reference"] = "note"
    items: list[NoteItem] = Field(default_factory=list)
    pinned: bool = False


class NoteUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    content: str | None = Field(default=None, max_length=16000)
    category: Literal["note", "shopping_list", "idea", "reference"] | None = None
    items: list[NoteItem] | None = None
    pinned: bool | None = None


class NoteAppendItemsRequest(BaseModel):
    items: list[str] = Field(..., min_length=1, max_length=50)


class NoteResponse(BaseModel):
    id: str
    title: str
    content: str
    category: str
    items: list[NoteItem] = Field(default_factory=list)
    pinned: bool
    created_at: datetime
    updated_at: datetime


def _serialize_note(note: PersonalNote) -> NoteResponse:
    now = datetime.now(timezone.utc)
    parsed_items = [
        NoteItem(**item) if isinstance(item, dict) else NoteItem(text=str(item))
        for item in (note.items or [])
    ]
    return NoteResponse(
        id=str(note.id),
        title=note.title,
        content=note.content or "",
        category=note.category,
        items=parsed_items,
        pinned=bool(note.pinned),
        created_at=note.created_at or now,
        updated_at=note.updated_at or now,
    )


# ============================================================================
# Tasks Endpoints (/api/v1/tasks)
# ============================================================================


@tasks_router.get("", response_model=list[TaskResponse])
@tasks_router.get("/", response_model=list[TaskResponse], include_in_schema=False)
async def list_tasks(
    status_filter: Literal["pending", "done", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    priority: Literal["low", "medium", "high"] | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PersonalTask).where(PersonalTask.user_id == current_user.id)
    if status_filter:
        stmt = stmt.where(PersonalTask.status == status_filter)
    if priority:
        stmt = stmt.where(PersonalTask.priority == priority)
    stmt = stmt.order_by(desc(PersonalTask.created_at)).limit(limit)

    result = await db.execute(stmt)
    return [_serialize_task(t) for t in result.scalars().all()]


@tasks_router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
@tasks_router.post("/", response_model=TaskResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_task(
    payload: TaskCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    task = PersonalTask(
        user_id=current_user.id,
        title=payload.title.strip(),
        description=payload.description.strip() if payload.description else None,
        priority=payload.priority,
        due_at=payload.due_at,
        status="pending",
    )
    db.add(task)
    await db.commit()
    await db.refresh(task)
    return _serialize_task(task)


@tasks_router.patch("/{task_id}", response_model=TaskResponse)
async def update_task(
    task_id: uuid.UUID,
    payload: TaskUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PersonalTask).where(
            PersonalTask.id == task_id,
            PersonalTask.user_id == current_user.id,
        )
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    if payload.title is not None:
        task.title = payload.title.strip()
    if payload.description is not None:
        task.description = payload.description.strip() or None
    if payload.priority is not None:
        task.priority = payload.priority
    if payload.due_at is not None:
        task.due_at = payload.due_at
    if payload.status is not None:
        task.status = payload.status
        task.completed_at = datetime.now(timezone.utc) if payload.status == "done" else None

    await db.commit()
    await db.refresh(task)
    return _serialize_task(task)


@tasks_router.post("/{task_id}/complete", response_model=TaskResponse)
async def complete_task(
    task_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PersonalTask).where(
            PersonalTask.id == task_id,
            PersonalTask.user_id == current_user.id,
        )
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    task.status = "done"
    task.completed_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(task)
    return _serialize_task(task)


@tasks_router.delete("/{task_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_task(
    task_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PersonalTask).where(
            PersonalTask.id == task_id,
            PersonalTask.user_id == current_user.id,
        )
    )
    task = result.scalar_one_or_none()
    if task is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Task not found")

    await db.delete(task)
    await db.commit()


# ============================================================================
# Reminders Endpoints (/api/v1/reminders)
# ============================================================================


@reminders_router.get("", response_model=list[ReminderResponse])
@reminders_router.get("/", response_model=list[ReminderResponse], include_in_schema=False)
async def list_reminders(
    status_filter: Literal["scheduled", "sent", "snoozed", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Reminder).where(Reminder.user_id == current_user.id)
    if status_filter:
        stmt = stmt.where(Reminder.status == status_filter)
    stmt = stmt.order_by(Reminder.remind_at.asc()).limit(limit)

    result = await db.execute(stmt)
    return [_serialize_reminder(r) for r in result.scalars().all()]


@reminders_router.post("", response_model=ReminderResponse, status_code=status.HTTP_201_CREATED)
@reminders_router.post("/", response_model=ReminderResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_reminder(
    payload: ReminderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    rem = Reminder(
        user_id=current_user.id,
        title=payload.title.strip(),
        notes=payload.notes.strip() if payload.notes else None,
        remind_at=payload.remind_at,
        recurrence=payload.recurrence,
        status="scheduled",
    )
    db.add(rem)
    await db.commit()
    await db.refresh(rem)
    return _serialize_reminder(rem)


@reminders_router.patch("/{reminder_id}", response_model=ReminderResponse)
async def update_reminder(
    reminder_id: uuid.UUID,
    payload: ReminderUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Reminder).where(
            Reminder.id == reminder_id,
            Reminder.user_id == current_user.id,
        )
    )
    rem = result.scalar_one_or_none()
    if rem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reminder not found")

    if payload.title is not None:
        rem.title = payload.title.strip()
    if payload.notes is not None:
        rem.notes = payload.notes.strip() or None
    if payload.remind_at is not None:
        rem.remind_at = payload.remind_at
    if payload.status is not None:
        rem.status = payload.status
    if payload.recurrence is not None:
        rem.recurrence = payload.recurrence

    await db.commit()
    await db.refresh(rem)
    return _serialize_reminder(rem)


@reminders_router.post("/{reminder_id}/snooze", response_model=ReminderResponse)
async def snooze_reminder(
    reminder_id: uuid.UUID,
    payload: ReminderSnoozeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Reminder).where(
            Reminder.id == reminder_id,
            Reminder.user_id == current_user.id,
        )
    )
    rem = result.scalar_one_or_none()
    if rem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reminder not found")

    now = datetime.now(timezone.utc)
    if rem.remind_at is not None:
        rem_dt = (
            rem.remind_at.replace(tzinfo=timezone.utc)
            if rem.remind_at.tzinfo is None
            else rem.remind_at
        )
        base_time = max(rem_dt, now)
    else:
        base_time = now
    rem.remind_at = base_time + timedelta(minutes=payload.minutes)
    rem.status = "snoozed"
    await db.commit()
    await db.refresh(rem)
    return _serialize_reminder(rem)


@reminders_router.delete("/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_reminder(
    reminder_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(Reminder).where(
            Reminder.id == reminder_id,
            Reminder.user_id == current_user.id,
        )
    )
    rem = result.scalar_one_or_none()
    if rem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Reminder not found")

    await db.delete(rem)
    await db.commit()


# ============================================================================
# Notes & Lists Endpoints (/api/v1/notes)
# ============================================================================


@notes_router.get("", response_model=list[NoteResponse])
@notes_router.get("/", response_model=list[NoteResponse], include_in_schema=False)
async def list_notes(
    category: Literal["note", "shopping_list", "idea", "reference"] | None = Query(default=None),
    q: str | None = Query(default=None, min_length=1, max_length=200),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(PersonalNote).where(PersonalNote.user_id == current_user.id)
    if category:
        stmt = stmt.where(PersonalNote.category == category)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                PersonalNote.title.ilike(pattern),
                PersonalNote.content.ilike(pattern),
            )
        )
    stmt = stmt.order_by(desc(PersonalNote.pinned), desc(PersonalNote.updated_at)).limit(limit)

    result = await db.execute(stmt)
    return [_serialize_note(n) for n in result.scalars().all()]


@notes_router.post("", response_model=NoteResponse, status_code=status.HTTP_201_CREATED)
@notes_router.post("/", response_model=NoteResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_note(
    payload: NoteCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    note = PersonalNote(
        user_id=current_user.id,
        title=payload.title.strip(),
        content=payload.content.strip(),
        category=payload.category,
        items=[it.model_dump() for it in payload.items],
        pinned=payload.pinned,
    )
    db.add(note)
    await db.commit()
    await db.refresh(note)
    return _serialize_note(note)


@notes_router.patch("/{note_id}", response_model=NoteResponse)
async def update_note(
    note_id: uuid.UUID,
    payload: NoteUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PersonalNote).where(
            PersonalNote.id == note_id,
            PersonalNote.user_id == current_user.id,
        )
    )
    note = result.scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")

    if payload.title is not None:
        note.title = payload.title.strip()
    if payload.content is not None:
        note.content = payload.content.strip()
    if payload.category is not None:
        note.category = payload.category
    if payload.items is not None:
        note.items = [it.model_dump() for it in payload.items]
    if payload.pinned is not None:
        note.pinned = payload.pinned

    await db.commit()
    await db.refresh(note)
    return _serialize_note(note)


@notes_router.post("/{note_id}/items", response_model=NoteResponse)
async def append_note_items(
    note_id: uuid.UUID,
    payload: NoteAppendItemsRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PersonalNote).where(
            PersonalNote.id == note_id,
            PersonalNote.user_id == current_user.id,
        )
    )
    note = result.scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")

    current_items = list(note.items or [])
    existing_lower = {
        str(it.get("text", "")).strip().lower()
        for it in current_items
        if isinstance(it, dict)
    }
    for raw_text in payload.items:
        cleaned = raw_text.strip()
        if cleaned and cleaned.lower() not in existing_lower:
            current_items.append({"text": cleaned, "checked": False})
            existing_lower.add(cleaned.lower())

    note.items = current_items
    await db.commit()
    await db.refresh(note)
    return _serialize_note(note)


@notes_router.delete("/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_note(
    note_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(PersonalNote).where(
            PersonalNote.id == note_id,
            PersonalNote.user_id == current_user.id,
        )
    )
    note = result.scalar_one_or_none()
    if note is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Note not found")

    await db.delete(note)
    await db.commit()
