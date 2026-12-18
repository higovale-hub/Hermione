"""Self-Training Knowledge Base REST API (/api/v1/knowledge/*)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.core.auth import get_current_user
from app.core.knowledge_service import (
    delete_knowledge_source,
    ingest_knowledge_text,
    ingest_knowledge_url,
    list_knowledge_sources,
    search_knowledge_base,
)
from app.models.user import User

router = APIRouter()


class LearnUrlRequest(BaseModel):
    url: str = Field(..., min_length=4, max_length=1000)
    topic: str | None = Field(default=None, max_length=120)
    max_pages: int = Field(default=3, ge=1, le=5)


class LearnTextRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    topic: str = Field(default="geral", min_length=2, max_length=120)
    content: str = Field(..., min_length=20, max_length=50000)


@router.get("")
async def get_knowledge_sources(current_user: User = Depends(get_current_user)):
    """Lista todas as fontes (URLs, wikis, documentos e textos) ensinadas à Hermione."""
    sources = await list_knowledge_sources(current_user.id)
    return {"sources": sources, "total": len(sources)}


@router.post("/learn-url")
async def learn_from_url(
    payload: LearnUrlRequest,
    current_user: User = Depends(get_current_user),
):
    """Consome uma URL/wiki pública e indexa na Base de Conhecimento da Hermione."""
    try:
        return await ingest_knowledge_url(
            user_id=current_user.id,
            url=payload.url,
            topic=payload.topic,
            max_pages=payload.max_pages,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Não foi possível ler a URL: {exc}",
        ) from exc


@router.post("/learn-text")
async def learn_from_text(
    payload: LearnTextRequest,
    current_user: User = Depends(get_current_user),
):
    """Ensina diretamente um texto, guia ou anotação para a Base de Conhecimento."""
    try:
        return await ingest_knowledge_text(
            user_id=current_user.id,
            title=payload.title,
            topic=payload.topic,
            content=payload.content,
            source_type="text",
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/search")
async def search_knowledge(
    q: str = Query(..., min_length=2, max_length=300),
    topic: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=5, ge=1, le=20),
    current_user: User = Depends(get_current_user),
):
    """Pesquisa semântica/lexical nos conhecimentos aprendidos pela Hermione."""
    matches = await search_knowledge_base(current_user.id, q, topic=topic, limit=limit)
    return {"query": q, "matches": matches, "total": len(matches)}


@router.delete("/{source_id}")
async def forget_knowledge(
    source_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
):
    """Remove uma fonte da Base de Conhecimento."""
    removed = await delete_knowledge_source(current_user.id, source_id)
    if not removed:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Fonte não encontrada.")
    return {"id": str(source_id), "deleted": True}
