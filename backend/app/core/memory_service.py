"""Long-Term Personal Memory & Hybrid Semantic RAG Service for Hermione.

Combines:
- OpenAI embeddings (`text-embedding-3-small`) + cosine similarity when configured
- Accent-insensitive lexical token overlap + importance weighting (works offline & in tests)
- Smart deduplication on save
- Automatic prompt context injection (`retrieve_memory_context_for_prompt`)
"""

from __future__ import annotations

from collections import OrderedDict
import logging
import math
import re
import time
from typing import Any
import unicodedata
import uuid

import httpx
from sqlalchemy import desc, select

from app.config import settings
from app.models.database import async_session
from app.models.memory import UserMemory

logger = logging.getLogger(__name__)

VALID_MEMORY_CATEGORIES = {
    "preference",
    "routine",
    "person",
    "project",
    "goal",
    "health",
    "fact",
}

_STOPWORDS = {
    "a", "as", "o", "os", "um", "uma", "de", "da", "do", "das", "dos", "em", "no", "na",
    "nos", "nas", "para", "pra", "por", "com", "sem", "e", "ou", "que", "qual", "eu", "meu",
    "minha", "meus", "minhas", "voce", "sobre", "toda", "todo", "todos", "todas", "tem", "tenho",
}


def _get_session_factory():
    """Indirection helper so tests can inject an in-memory SQLite session factory."""
    return async_session


def _normalize(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", (text or "").lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _tokenize(text: str) -> set[str]:
    tokens = re.findall(r"[a-z0-9]+", _normalize(text))
    return {t for t in tokens if len(t) >= 2 and t not in _STOPWORDS}


def cosine_similarity(vec_a: list[float] | None, vec_b: list[float] | None) -> float:
    """Compute cosine similarity between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


_EMBEDDING_CACHE_MAX = 64
_EMBEDDING_CACHE_TTL_SEC = 60.0
_embedding_cache: OrderedDict[str, tuple[float, list[float]]] = OrderedDict()


async def compute_embedding(text: str) -> list[float] | None:
    """Compute a dense embedding vector via OpenAI Embeddings API (with 60s in-memory LRU cache)."""
    key = (settings.openai_api_key or "").strip()
    if not key or len(key) < 30 or key.startswith("sk-placeholder"):
        return None
    cleaned = (text or "").strip()
    if not cleaned:
        return None

    cache_key = cleaned[:2000]
    now = time.monotonic()
    cached = _embedding_cache.get(cache_key)
    if cached is not None:
        ts, vec = cached
        if now - ts < _EMBEDDING_CACHE_TTL_SEC:
            _embedding_cache.move_to_end(cache_key)
            return vec
        _embedding_cache.pop(cache_key, None)

    try:
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.post(
                "https://api.openai.com/v1/embeddings",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": "text-embedding-3-small", "input": cache_key},
            )
            if resp.status_code != 200:
                return None
            data = resp.json().get("data") or []
            if data and isinstance(data[0].get("embedding"), list):
                vec = data[0]["embedding"]
                _embedding_cache[cache_key] = (now, vec)
                if len(_embedding_cache) > _EMBEDDING_CACHE_MAX:
                    _embedding_cache.popitem(last=False)
                return vec
    except Exception as exc:
        logger.debug("Embedding computation skipped: %s", exc)
    return None


def _score_memory(
    query: str,
    query_tokens: set[str],
    query_embedding: list[float] | None,
    memory: UserMemory,
) -> float:
    """Compute a hybrid relevance score combining cosine similarity, lexical overlap, and importance."""
    mem_tokens = _tokenize(memory.content)
    norm_q = _normalize(query).strip()
    norm_c = _normalize(memory.content)

    # 1. Lexical overlap (0.0 .. 1.0)
    lexical = 0.0
    if query_tokens and mem_tokens:
        exact = len(query_tokens & mem_tokens)
        prefix = sum(
            1
            for qt in query_tokens
            if qt not in mem_tokens and len(qt) >= 4 and any(mt.startswith(qt[:4]) for mt in mem_tokens)
        )
        lexical = min(1.0, (exact + 0.5 * prefix) / max(1, len(query_tokens)))
    if norm_q and len(norm_q) >= 3 and norm_q in norm_c:
        lexical = max(lexical, 0.85)

    # 2. Vector cosine similarity (0.0 .. 1.0)
    semantic = 0.0
    if query_embedding and isinstance(memory.embedding, list) and memory.embedding:
        semantic = max(0.0, cosine_similarity(query_embedding, memory.embedding))

    # 3. Importance boost (small tie-breaker, 0.02 .. 0.10)
    importance_boost = (max(1, min(5, int(memory.importance or 3))) / 5.0) * 0.10

    if semantic > 0.0:
        return (0.60 * semantic) + (0.35 * lexical) + importance_boost
    return lexical + (importance_boost if lexical > 0 else 0.0)


def _serialize_memory(mem: UserMemory, score: float | None = None) -> dict[str, Any]:
    out = {
        "id": str(mem.id),
        "category": mem.category,
        "content": mem.content,
        "importance": mem.importance,
        "source": mem.source,
        "created_at": mem.created_at.isoformat() if mem.created_at else None,
        "updated_at": mem.updated_at.isoformat() if mem.updated_at else None,
    }
    if score is not None:
        out["relevance"] = round(score, 3)
    return out


async def save_user_memory(
    user_id: str | uuid.UUID,
    *,
    content: str,
    category: str = "fact",
    importance: int = 3,
    source: str = "chat",
) -> dict[str, Any]:
    """Save or update a long-term personal memory with optional semantic embedding."""
    user_uuid = uuid.UUID(str(user_id))
    cleaned = content.strip()
    if not cleaned:
        raise ValueError("Conteúdo da memória não pode ser vazio.")
    cat = category.strip().lower() if category in VALID_MEMORY_CATEGORIES else "fact"
    imp = max(1, min(5, int(importance)))

    embedding = await compute_embedding(cleaned)
    norm_new = _normalize(cleaned)

    session_factory = _get_session_factory()
    async with session_factory() as session:
        existing_rows = list(
            (
                await session.execute(
                    select(UserMemory).where(UserMemory.user_id == user_uuid)
                )
            )
            .scalars()
            .all()
        )

        duplicate: UserMemory | None = None
        for row in existing_rows:
            if _normalize(row.content) == norm_new:
                duplicate = row
                break
            if embedding and row.embedding and cosine_similarity(embedding, row.embedding) >= 0.94:
                duplicate = row
                break

        if duplicate is not None:
            duplicate.content = cleaned
            duplicate.category = cat
            duplicate.importance = max(duplicate.importance, imp)
            if embedding:
                duplicate.embedding = embedding
            await session.commit()
            await session.refresh(duplicate)
            return {"action": "updated", **_serialize_memory(duplicate)}

        mem = UserMemory(
            user_id=user_uuid,
            category=cat,
            content=cleaned,
            importance=imp,
            source=source,
            embedding=embedding,
        )
        session.add(mem)
        await session.commit()
        await session.refresh(mem)
        return {"action": "created", **_serialize_memory(mem)}


async def search_user_memories(
    user_id: str | uuid.UUID,
    *,
    query: str,
    category: str | None = None,
    limit: int = 5,
    min_score: float = 0.15,
    query_embedding: list[float] | None = None,
) -> list[dict[str, Any]]:
    """Retrieve the most relevant personal memories for `query` using hybrid semantic + lexical ranking."""
    try:
        user_uuid = uuid.UUID(str(user_id))
    except (ValueError, TypeError):
        return []

    session_factory = _get_session_factory()
    async with session_factory() as session:
        stmt = select(UserMemory).where(UserMemory.user_id == user_uuid)
        if category and category in VALID_MEMORY_CATEGORIES:
            stmt = stmt.where(UserMemory.category == category)
        rows = list((await session.execute(stmt)).scalars().all())

    if not rows:
        return []

    q_clean = (query or "").strip()
    if not q_clean:
        rows.sort(key=lambda m: (m.importance, m.updated_at or m.created_at), reverse=True)
        return [_serialize_memory(m) for m in rows[:limit]]

    q_tokens = _tokenize(q_clean)
    has_any_embeddings = any(isinstance(r.embedding, list) and r.embedding for r in rows)
    q_embedding = query_embedding if query_embedding is not None else (
        await compute_embedding(q_clean) if has_any_embeddings else None
    )

    scored: list[tuple[float, UserMemory]] = []
    for row in rows:
        score = _score_memory(q_clean, q_tokens, q_embedding, row)
        if score >= min_score:
            scored.append((score, row))

    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [_serialize_memory(m, score=s) for s, m in scored[:limit]]


async def forget_user_memory(
    user_id: str | uuid.UUID,
    *,
    memory_id: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Delete a saved personal memory by UUID or closest semantic/lexical match."""
    user_uuid = uuid.UUID(str(user_id))
    if not memory_id and not query:
        raise ValueError("Informe 'memory_id' ou 'query' para esquecer uma memória.")

    session_factory = _get_session_factory()
    async with session_factory() as session:
        target: UserMemory | None = None
        if memory_id:
            target = (
                await session.execute(
                    select(UserMemory).where(
                        UserMemory.id == uuid.UUID(memory_id),
                        UserMemory.user_id == user_uuid,
                    )
                )
            ).scalar_one_or_none()
        elif query:
            matches = await search_user_memories(user_uuid, query=query, limit=1, min_score=0.2)
            if matches:
                target = (
                    await session.execute(
                        select(UserMemory).where(
                            UserMemory.id == uuid.UUID(matches[0]["id"]),
                            UserMemory.user_id == user_uuid,
                        )
                    )
                ).scalar_one_or_none()

        if target is None:
            return {"deleted": False, "message": "Não encontrei uma memória correspondente."}

        deleted_content = target.content
        deleted_id = str(target.id)
        await session.delete(target)
        await session.commit()

    return {"deleted": True, "id": deleted_id, "content": deleted_content}


async def retrieve_memory_context_for_prompt(
    user_id: str | uuid.UUID | None,
    user_text: str,
    *,
    limit: int = 5,
    query_embedding: list[float] | None = None,
) -> str:
    """Build an automatic Personal RAG block to inject into Hermione's system prompt."""
    if not user_id:
        return ""
    try:
        user_uuid = uuid.UUID(str(user_id))
    except (ValueError, TypeError):
        return ""

    try:
        # 1. Relevant memories for the current message
        relevant = await search_user_memories(
            user_uuid,
            query=user_text,
            limit=limit,
            min_score=0.18,
            query_embedding=query_embedding,
        )

        # 2. Also include top high-importance core memories (importance >= 4) if slots remain
        selected_ids = {m["id"] for m in relevant}
        if len(relevant) < limit:
            session_factory = _get_session_factory()
            async with session_factory() as session:
                high_imp = list(
                    (
                        await session.execute(
                            select(UserMemory)
                            .where(
                                UserMemory.user_id == user_uuid,
                                UserMemory.importance >= 4,
                            )
                            .order_by(desc(UserMemory.importance), desc(UserMemory.updated_at))
                            .limit(limit)
                        )
                    )
                    .scalars()
                    .all()
                )
            for row in high_imp:
                if len(relevant) >= limit:
                    break
                if str(row.id) not in selected_ids:
                    relevant.append(_serialize_memory(row))
                    selected_ids.add(str(row.id))

        if not relevant:
            return ""

        lines = [
            "\n\n[MEMÓRIA PESSOAL DE LONGO PRAZO DO USUÁRIO — use naturalmente para personalizar sua resposta]:"
        ]
        for mem in relevant:
            lines.append(f"- ({mem['category']}) {mem['content']}")
        return "\n".join(lines)
    except Exception as exc:
        logger.debug("Personal memory RAG injection skipped: %s", exc)
        return ""
