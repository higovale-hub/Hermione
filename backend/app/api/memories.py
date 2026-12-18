"""Personal Long-Term Memories REST API (/api/v1/memories)."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.memory_service import compute_embedding, search_user_memories
from app.models.database import get_db
from app.models.memory import UserMemory
from app.models.user import User

router = APIRouter()

MemoryCategory = Literal["preference", "routine", "person", "project", "goal", "health", "fact"]


class MemoryCreateRequest(BaseModel):
    content: str = Field(..., min_length=3, max_length=1000)
    category: MemoryCategory = "fact"
    importance: int = Field(default=3, ge=1, le=5)


class MemoryUpdateRequest(BaseModel):
    content: str | None = Field(default=None, min_length=3, max_length=1000)
    category: MemoryCategory | None = None
    importance: int | None = Field(default=None, ge=1, le=5)


class MemoryResponse(BaseModel):
    id: str
    category: str
    content: str
    importance: int
    source: str
    created_at: datetime
    updated_at: datetime


def _serialize(mem: UserMemory) -> MemoryResponse:
    now = datetime.now(timezone.utc)
    return MemoryResponse(
        id=str(mem.id),
        category=mem.category,
        content=mem.content,
        importance=mem.importance,
        source=mem.source,
        created_at=mem.created_at or now,
        updated_at=mem.updated_at or now,
    )


@router.get("", response_model=list[MemoryResponse])
@router.get("/", response_model=list[MemoryResponse], include_in_schema=False)
async def list_memories(
    category: MemoryCategory | None = Query(default=None),
    q: str | None = Query(default=None, min_length=1, max_length=200),
    limit: int = Query(default=100, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lista ou busca semanticamente as memórias pessoais salvas do usuário."""
    if q and q.strip():
        matches = await search_user_memories(
            current_user.id,
            query=q.strip(),
            category=category,
            limit=limit,
        )
        now = datetime.now(timezone.utc)
        return [
            MemoryResponse(
                id=m["id"],
                category=m["category"],
                content=m["content"],
                importance=m["importance"],
                source=m["source"],
                created_at=datetime.fromisoformat(m["created_at"]) if m.get("created_at") else now,
                updated_at=datetime.fromisoformat(m["updated_at"]) if m.get("updated_at") else now,
            )
            for m in matches
        ]

    stmt = select(UserMemory).where(UserMemory.user_id == current_user.id)
    if category:
        stmt = stmt.where(UserMemory.category == category)
    stmt = stmt.order_by(desc(UserMemory.importance), desc(UserMemory.updated_at)).limit(limit)

    rows = list((await db.execute(stmt)).scalars().all())
    return [_serialize(m) for m in rows]


@router.post("", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED)
@router.post("/", response_model=MemoryResponse, status_code=status.HTTP_201_CREATED, include_in_schema=False)
async def create_memory(
    payload: MemoryCreateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Adiciona manualmente uma memória pessoal de longo prazo."""
    cleaned = payload.content.strip()
    embedding = await compute_embedding(cleaned)
    mem = UserMemory(
        user_id=current_user.id,
        category=payload.category,
        content=cleaned,
        importance=payload.importance,
        source="manual",
        embedding=embedding,
    )
    db.add(mem)
    await db.commit()
    await db.refresh(mem)
    return _serialize(mem)


@router.patch("/{memory_id}", response_model=MemoryResponse)
async def update_memory(
    memory_id: uuid.UUID,
    payload: MemoryUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Edita o conteúdo, categoria ou importância de uma memória salva."""
    mem = (
        await db.execute(
            select(UserMemory).where(
                UserMemory.id == memory_id,
                UserMemory.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")

    if payload.content is not None:
        cleaned = payload.content.strip()
        mem.content = cleaned
        mem.embedding = await compute_embedding(cleaned)
    if payload.category is not None:
        mem.category = payload.category
    if payload.importance is not None:
        mem.importance = payload.importance

    await db.commit()
    await db.refresh(mem)
    return _serialize(mem)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_memory(
    memory_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Apaga permanentemente uma memória salva."""
    mem = (
        await db.execute(
            select(UserMemory).where(
                UserMemory.id == memory_id,
                UserMemory.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")

    await db.delete(mem)
    await db.commit()
