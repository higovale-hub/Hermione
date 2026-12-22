"""Tests for Hermione Self-Training Knowledge Base (URL/Wiki ingestion, SSRF guard,
5 Knowledge Agent Tools, Automatic RAG injection, and /api/v1/knowledge REST API)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.knowledge import router as knowledge_router
from app.core.agent import classify_intent_node
from app.core.auth import get_current_user
from app.core.knowledge_service import (
    retrieve_knowledge_context_for_prompt,
    split_into_chunks,
    validate_public_url,
)
from app.core.tool_registry import ToolContext, default_tool_registry
from app.models.base import Base
from app.models.knowledge import KnowledgeChunk, KnowledgeSource
from app.models.user import User


@pytest_asyncio.fixture
async def kb_db():
    """Isolated in-memory SQLite async DB with users, knowledge_sources, and knowledge_chunks."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                User.__table__,
                KnowledgeSource.__table__,
                KnowledgeChunk.__table__,
            ],
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    user = User(
        id=uuid.uuid4(),
        email="trainer@hermione.test",
        hashed_password="hashed",
        name="Higo",
        role="owner",
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()

    yield session_factory, user
    await engine.dispose()


class TestSSRFAndRouting:
    """Verify URL security and intent routing for self-training prompts."""

    @pytest.mark.parametrize(
        "bad_url",
        [
            "http://localhost:8000/admin",
            "http://127.0.0.1/secret",
            "http://169.254.169.254/latest/meta-data/",
            "http://192.168.1.10/router",
            "http://10.0.0.1/internal",
        ],
    )
    def test_ssrf_guard_blocks_private_and_metadata_urls(self, bad_url: str):
        with pytest.raises(ValueError):
            validate_public_url(bad_url)

    def test_all_5_knowledge_tools_registered(self):
        names = {t.name for t in default_tool_registry.list_tools(categories=["knowledge"])}
        assert names == {
            "aprender_url",
            "aprender_conteudo",
            "consultar_conhecimento",
            "listar_conhecimentos",
            "esquecer_conhecimento",
        }

    @pytest.mark.asyncio
    async def test_bambulab_url_prompt_routes_to_conversation_react_loop(self):
        state = {
            "messages": [
                {
                    "role": "user",
                    "content": "https://wiki.bambulab.com/pt-br/home consuma essa página da bambu lab, aprenda sobre impressão 3D",
                }
            ],
            "intent": None,
        }
        out = await classify_intent_node(state)
        assert out["intent"] == "conversation"


class TestKnowledgeToolsAndRAG:
    """Verify URL ingestion, chunking, deduplication, semantic/lexical RAG, and REST CRUD."""

    def test_heading_aware_chunking_preserves_sections(self):
        md = (
            "# Impressoras Bambu Lab\n"
            "A linha X1 Carbon usa CoreXY com nivelamento automático LiDAR e AMS multi-cor.\n\n"
            "## Filamentos Recomendados\n"
            "PLA Basic imprime entre 190°C e 220°C com mesa a 55°C. PETG usa 240°C a 260°C.\n"
        )
        chunks = split_into_chunks(md, default_heading="Bambu Lab Wiki")
        assert len(chunks) >= 2
        assert chunks[0]["heading"] == "Impressoras Bambu Lab"
        assert "CoreXY" in chunks[0]["content"]
        assert chunks[1]["heading"] == "Filamentos Recomendados"
        assert "PETG" in chunks[1]["content"]

    @pytest.mark.asyncio
    async def test_aprender_url_consultar_listar_esquecer_and_auto_rag(self, kb_db):
        session_factory, user = kb_db
        ctx = ToolContext(user_id=str(user.id), conversation_id="conv-kb-1")

        fake_home = {
            "url": "https://wiki.bambulab.com/pt-br/home",
            "title": "Bambu Lab Wiki (PT-BR)",
            "text": (
                "# Bem-vindo à Bambu Lab Wiki\n"
                "Guia oficial das impressoras 3D Bambu Lab X1C, P1S, A1 e A1 mini, sistema AMS e Bambu Studio.\n"
                "## Calibração e Manutenção\n"
                "Limpe a placa PEI texturizada com água morna e detergente neutro para garantir aderência do PLA."
            ),
            "links": ["https://wiki.bambulab.com/pt-br/filament/pla-guide"],
        }
        fake_sub = {
            "url": "https://wiki.bambulab.com/pt-br/filament/pla-guide",
            "title": "Guia de Filamento PLA - Bambu Lab",
            "text": (
                "# Guia PLA Bambu Lab\n"
                "Temperatura recomendada do bico para PLA Basic: 220°C. Mesa aquecida PEI: 55°C a 65°C. "
                "Para evitar entupimento (heat creep), mantenha a porta aberta na X1C ao imprimir PLA."
            ),
            "links": [],
        }

        async def _mock_fetch(url: str, *, client=None):
            if "pla-guide" in url:
                return fake_sub
            return fake_home

        with (
            patch("app.core.knowledge_service._get_session_factory", return_value=session_factory),
            patch("app.core.knowledge_service.fetch_webpage_content", side_effect=_mock_fetch),
            patch("app.core.knowledge_service.compute_embedding", new_callable=AsyncMock, return_value=None),
        ):
            # 1. Learn URL with subpage crawl
            res = await default_tool_registry.execute(
                "aprender_url",
                {
                    "url": "https://wiki.bambulab.com/pt-br/home",
                    "topic": "Impressão 3D / Bambu Lab",
                    "max_pages": 2,
                },
                ctx,
            )
            assert res.status == "success"
            data = json.loads(res.result)
            assert data["action"] == "created"
            assert data["chunks_indexed"] >= 2
            assert len(data["pages_consumed"]) == 2
            source_id = data["source"]["id"]

            # 2. Search learned knowledge
            search_res = await default_tool_registry.execute(
                "consultar_conhecimento",
                {"query": "qual temperatura do bico para PLA Basic na Bambu Lab?"},
                ctx,
            )
            assert search_res.status == "success"
            search_data = json.loads(search_res.result)
            assert search_data["count"] >= 1
            assert "220°C" in search_data["matches"][0]["content"]

            # 3. Automatic RAG prompt injection
            rag_block = await retrieve_knowledge_context_for_prompt(
                str(user.id),
                "como evitar entupimento com PLA na X1C?",
            )
            assert "CONHECIMENTO TREINADO NA NUVEM" in rag_block
            assert "heat creep" in rag_block

            # 4. List & Forget
            list_res = await default_tool_registry.execute("listar_conhecimentos", {}, ctx)
            assert json.loads(list_res.result)["count"] == 1

            del_res = await default_tool_registry.execute(
                "esquecer_conhecimento",
                {"source_id": source_id},
                ctx,
            )
            assert json.loads(del_res.result)["deleted"] is True

    def test_knowledge_rest_api_crud(self, kb_db):
        session_factory, user = kb_db
        app = FastAPI()
        app.include_router(knowledge_router, prefix="/api/v1/knowledge")
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        with (
            patch("app.core.knowledge_service._get_session_factory", return_value=session_factory),
            patch("app.core.knowledge_service.compute_embedding", new_callable=AsyncMock, return_value=None),
        ):
            r_create = client.post(
                "/api/v1/knowledge/learn-text",
                json={
                    "title": "Perfil PETG Bambu A1",
                    "topic": "Impressão 3D",
                    "content": "Para PETG na Bambu Lab A1 use bico a 255°C, mesa 70°C e velocidade máxima de 150 mm/s.",
                },
            )
            assert r_create.status_code == 200
            src_id = r_create.json()["source"]["id"]

            r_list = client.get("/api/v1/knowledge")
            assert r_list.status_code == 200
            assert r_list.json()["total"] == 1

            r_search = client.get("/api/v1/knowledge/search", params={"q": "temperatura PETG A1"})
            assert r_search.status_code == 200
            assert r_search.json()["total"] >= 1
            assert "255°C" in r_search.json()["matches"][0]["content"]

            r_del = client.delete(f"/api/v1/knowledge/{src_id}")
            assert r_del.status_code == 200
            assert r_del.json()["deleted"] is True
