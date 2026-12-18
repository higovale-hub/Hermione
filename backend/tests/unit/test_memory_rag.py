"""Tests for Phase 4 (Card #8): Long-Term Personal Memory, Hybrid Semantic RAG,
3 Agent Tools (`salvar_memoria`, `buscar_memoria`, `esquecer_memoria`), and /memories CRUD API."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.memories import router as memories_router
from app.core.agent import handle_conversation_node
from app.core.auth import get_current_user
from app.core.memory_service import (
    cosine_similarity,
    retrieve_memory_context_for_prompt,
    save_user_memory,
    search_user_memories,
)
from app.core.tool_registry import ToolContext, default_tool_registry
from app.models.base import Base
from app.models.database import get_db
from app.models.memory import UserMemory
from app.models.user import User


@pytest_asyncio.fixture
async def memory_db():
    """Isolated in-memory SQLite async DB with users and user_memories tables."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[User.__table__, UserMemory.__table__],
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    user = User(
        id=uuid.uuid4(),
        email="mem@hermione.test",
        hashed_password="hashed",
        name="Higo",
        role="owner",
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()

    yield session_factory, user
    await engine.dispose()


class TestMemoryServiceAndTools:
    """Tests for hybrid semantic/lexical memory search, deduplication, and 3 agent tools."""

    def test_all_3_memory_tools_registered_in_default_registry(self):
        names = {t.name for t in default_tool_registry.list_tools(categories=["memory"])}
        assert names == {"salvar_memoria", "buscar_memoria", "esquecer_memoria"}

    def test_cosine_similarity_ranking(self):
        assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
        assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    @pytest.mark.asyncio
    async def test_memory_tools_save_deduplicate_search_and_forget(self, memory_db):
        session_factory, user = memory_db
        ctx = ToolContext(user_id=str(user.id), conversation_id="conv-mem-1")

        with (
            patch("app.core.memory_service._get_session_factory", return_value=session_factory),
            patch("app.core.memory_service.compute_embedding", new_callable=AsyncMock, return_value=None),
        ):
            # 1. Save memories
            s1 = await default_tool_registry.execute(
                "salvar_memoria",
                {
                    "content": "Toda terça e quinta faço academia às 19h",
                    "category": "routine",
                    "importance": 4,
                },
                ctx,
            )
            assert s1.status == "success"
            assert json.loads(s1.result)["action"] == "created"

            # Duplicate content updates instead of duplicating
            s1_dup = await default_tool_registry.execute(
                "salvar_memoria",
                {
                    "content": "Toda terça e quinta faço academia às 19h",
                    "category": "routine",
                    "importance": 5,
                },
                ctx,
            )
            assert json.loads(s1_dup.result)["action"] == "updated"
            assert json.loads(s1_dup.result)["importance"] == 5

            await default_tool_registry.execute(
                "salvar_memoria",
                {
                    "content": "Prefere café sem açúcar pela manhã",
                    "category": "preference",
                    "importance": 3,
                },
                ctx,
            )

            # 2. Search relevant memory
            found = await default_tool_registry.execute(
                "buscar_memoria",
                {"query": "qual meu horario de academia?"},
                ctx,
            )
            found_data = json.loads(found.result)
            assert found_data["count"] >= 1
            assert "academia" in found_data["memories"][0]["content"].lower()

            # 3. Forget by query
            forgot = await default_tool_registry.execute(
                "esquecer_memoria",
                {"query": "café sem açúcar"},
                ctx,
            )
            forgot_data = json.loads(forgot.result)
            assert forgot_data["deleted"] is True
            assert "café" in forgot_data["content"].lower()

    @pytest.mark.asyncio
    async def test_semantic_embedding_search_and_automatic_prompt_rag_injection(self, memory_db):
        session_factory, user = memory_db

        async def _fake_embed(text: str):
            low = text.lower()
            if "treino" in low or "academia" in low or "exerc" in low:
                return [0.95, 0.05, 0.0]
            return [0.05, 0.95, 0.0]

        with (
            patch("app.core.memory_service._get_session_factory", return_value=session_factory),
            patch("app.core.memory_service.compute_embedding", side_effect=_fake_embed),
        ):
            await save_user_memory(
                user.id,
                content="Faz musculação na academia toda terça às 19h",
                category="routine",
                importance=4,
            )
            await save_user_memory(
                user.id,
                content="Torce para o Flamengo desde criança",
                category="preference",
                importance=3,
            )

            # Query with synonym ("exercícios físicos") — matched semantically via cosine similarity!
            results = await search_user_memories(user.id, query="que dia faço exercícios físicos?")
            assert len(results) >= 1
            assert "academia" in results[0]["content"].lower()

            # Automatic RAG block formatting
            rag_block = await retrieve_memory_context_for_prompt(user.id, "posso marcar reunião terça 19h?")
            assert "MEMÓRIA PESSOAL DE LONGO PRAZO" in rag_block
            assert "academia" in rag_block.lower()

            # Verify handle_conversation_node injects memory_ctx into SystemMessage
            captured_msgs = []

            class _CaptureLLM:
                async def ainvoke(self, msgs):
                    captured_msgs.extend(msgs)
                    return type("Resp", (), {"content": "Terça às 19h você tem academia!"})()

            state = {
                "messages": [{"role": "user", "content": "Posso marcar algo terça às 19h?"}],
                "intent": "conversation",
                "context": {},
                "user_id": str(user.id),
                "conversation_id": "conv-rag-1",
                "response": None,
                "person_id": None,
                "person_name": None,
                "personality_mode": None,
            }
            with (
                patch("app.core.agent.is_mock_mode", return_value=False),
                patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock, return_value="nerd"),
                patch("app.core.agent._get_conversation_llm", return_value=_CaptureLLM()),
            ):
                out = await handle_conversation_node(state)

            assert "academia" in out["response"].lower()
            assert "MEMÓRIA PESSOAL DE LONGO PRAZO" in captured_msgs[0].content


class TestMemoriesRestAPI:
    """Tests for /api/v1/memories CRUD endpoints."""

    def test_memories_rest_crud(self, memory_db):
        session_factory, user = memory_db
        app = FastAPI()
        app.include_router(memories_router, prefix="/memories")

        async def _override_db():
            async with session_factory() as session:
                yield session

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        with patch("app.api.memories.compute_embedding", new_callable=AsyncMock, return_value=None):
            c_res = client.post(
                "/memories",
                json={"content": "Alergia a amendoim", "category": "health", "importance": 5},
            )
            assert c_res.status_code == 201
            mem_id = c_res.json()["id"]

            list_res = client.get("/memories")
            assert len(list_res.json()) == 1

            u_res = client.patch(
                f"/memories/{mem_id}",
                json={"content": "Alergia severa a amendoim e nozes", "importance": 5},
            )
            assert u_res.status_code == 200
            assert "nozes" in u_res.json()["content"]

            d_res = client.delete(f"/memories/{mem_id}")
            assert d_res.status_code == 204
            assert len(client.get("/memories").json()) == 0
