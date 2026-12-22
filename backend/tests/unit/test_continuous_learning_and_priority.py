"""Unit tests for continuous learning from usage and cloud-trained knowledge priority."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from langchain_core.messages import AIMessage
import pytest

from app.core.agent import _build_agent_tools_prompt
from app.core.continuous_learning import (
    _parse_learning_json,
    run_continuous_learning,
    should_skip_continuous_learning,
)
from app.core.knowledge_service import retrieve_knowledge_context_for_prompt
from app.core.llm_provider import LLMProvider
from app.core.search import SearchResult, build_search_messages
from scripts.sync_training_to_cloud import build_training_documents


class TestContinuousLearning:
    def test_skips_trivial_greetings_and_iot(self):
        assert should_skip_continuous_learning("Oi") is True
        assert should_skip_continuous_learning("Bom dia!") is True
        assert should_skip_continuous_learning("Ligue a luz da sala", intent="iot_command") is True
        assert (
            should_skip_continuous_learning("Prefiro que você sempre responda citando a tabela TACO.")
            is False
        )

    def test_parse_learning_json_handles_valid_and_invalid_payloads(self):
        raw = '{"memories": [{"category": "preference", "content": "Usa tabela TACO", "importance": 8}], "knowledge": []}'
        parsed = _parse_learning_json(raw)
        assert len(parsed["memories"]) == 1
        assert parsed["knowledge"] == []
        assert _parse_learning_json("sem json") == {"memories": [], "knowledge": []}

    @pytest.mark.asyncio
    async def test_run_continuous_learning_persists_memories_and_knowledge(self):
        uid = str(uuid.uuid4())
        llm_json = json.dumps(
            {
                "memories": [
                    {
                        "category": "preference",
                        "content": "Prefere cálculos nutricionais usando a tabela TBCA.",
                        "importance": 8,
                    }
                ],
                "knowledge": [
                    {
                        "topic": "protocolo_clinico",
                        "title": "Regra de proteína pós-treino",
                        "content": "Para atletas atendidos no consultório, priorizar 0,3g/kg de proteína por refeição.",
                    }
                ],
            }
        )

        with (
            patch("app.core.continuous_learning.is_mock_mode", return_value=False),
            patch(
                "app.core.continuous_learning.invoke_with_fallback",
                new_callable=AsyncMock,
                return_value=(AIMessage(content=llm_json), LLMProvider.OPENAI),
            ),
            patch("app.core.continuous_learning.save_user_memory", new_callable=AsyncMock) as mock_save_mem,
            patch("app.core.knowledge_service.ingest_knowledge_text", new_callable=AsyncMock) as mock_ingest,
        ):
            summary = await run_continuous_learning(
                user_id=uid,
                user_message="Na minha clínica sempre usamos 0,3g/kg por refeição para atletas e prefiro TBCA.",
                assistant_response="Anotado! Vou priorizar TBCA e esse protocolo nos próximos atendimentos.",
            )

        assert summary == {"memories_saved": 1, "knowledge_saved": 1}
        mock_save_mem.assert_awaited_once()
        mock_ingest.assert_awaited_once()


class TestTrainedKnowledgePriorityAndGeminiFallback:
    @pytest.mark.asyncio
    async def test_retrieve_knowledge_context_marks_trained_knowledge_as_preferential(self):
        fake_matches = [
            {
                "source_id": "s1",
                "title": "[Treinamento Nuvem] Tabela TACO",
                "topic": "nutrição / treinamento",
                "source_url": None,
                "heading": "Arroz cozido",
                "content": "100g de arroz branco cozido possui 128 kcal e 28,1g de carboidrato.",
                "score": 0.82,
            }
        ]
        with patch("app.core.knowledge_service.search_knowledge_base", new_callable=AsyncMock, return_value=fake_matches):
            block = await retrieve_knowledge_context_for_prompt(str(uuid.uuid4()), "calorias do arroz")

        assert "CONHECIMENTO TREINADO NA NUVEM — FONTE PREFERENCIAL" in block
        assert "FONTE PRINCIPAL E PREFERENCIAL" in block
        assert "web_search" in block

    def test_agent_prompt_enforces_trained_knowledge_then_gemini_web_search(self):
        prompt = _build_agent_tools_prompt()
        assert "CONHECIMENTO TREINADO NA NUVEM — FONTE PREFERENCIAL" in prompt
        assert "INSUFICIENTE/INCOMPLETO" in prompt
        assert "web_search" in prompt

    def test_build_search_messages_includes_trained_knowledge_as_priority(self):
        msgs = build_search_messages(
            "O que diz a resolução CFN?",
            [SearchResult(title="CFN", snippet="Dados da web.", url="https://cfn.org.br", source="google_news")],
            trained_knowledge="[CONHECIMENTO TREINADO NA NUVEM — FONTE PREFERENCIAL]\nResolução CFN 600.",
        )
        assert "FONTE PREFERENCIAL" in msgs[0].content
        assert "Resolução CFN 600." in msgs[0].content


class TestCloudTrainingSyncBuilder:
    def test_build_training_documents_reads_local_nutrition_datasets(self):
        root = Path(__file__).resolve().parents[3]
        docs = build_training_documents(
            nutrition_json_path=root / "backend" / "data" / "nutrition_knowledge.json",
            nutrition_jsonl_path=root / "infra" / "ollama" / "nutrition_dataset.jsonl",
        )
        assert len(docs) >= 20
        assert all(d["title"].startswith("[Treinamento Nuvem]") for d in docs)
        assert all(len(d["content"]) > 50 for d in docs)
