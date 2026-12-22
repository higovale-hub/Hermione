"""Unit tests for AI selection, parallelization, embedding reuse, and Gemini SEARCH timeout."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.agent import _detect_personality_mode, classify_intent_node
from app.core.llm_provider import LLMRole, _create_gemini_llm
from app.core.memory_service import _embedding_cache, compute_embedding


class TestHeuristicFastPaths:
    @pytest.mark.asyncio
    async def test_greeting_skips_intent_llm(self):
        state = {"messages": [{"role": "user", "content": "Bom dia!"}], "intent": None, "context": {}}
        with patch("app.core.agent._get_llm") as mock_llm:
            out = await classify_intent_node(state)
        assert out["intent"] == "conversation"
        mock_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_mode_detection_fast_paths_nutrition_and_flamengo(self):
        with patch("app.core.agent.get_mode_detection_llm") as mock_llm:
            assert await _detect_personality_mode("Qual a TMB de um paciente pela TACO?") == "scientist"
            assert await _detect_personality_mode("Flamengo joga hoje?") == "nerd"
            assert await _detect_personality_mode("Bom dia!") == "nerd"
        mock_llm.assert_not_called()


class TestEmbeddingCacheAndGeminiTimeout:
    @pytest.mark.asyncio
    async def test_compute_embedding_reuses_60s_lru_cache(self):
        _embedding_cache.clear()
        fake_settings = SimpleNamespace(openai_api_key="sk-proj-valid-openai-key-12345678901234567890")
        fake_resp = MagicMock(status_code=200)
        fake_resp.json.return_value = {"data": [{"embedding": [0.1, 0.2, 0.3]}]}

        mock_client = AsyncMock()
        mock_client.__aenter__ = AsyncMock(return_value=mock_client)
        mock_client.__aexit__ = AsyncMock(return_value=False)
        mock_client.post = AsyncMock(return_value=fake_resp)

        with (
            patch("app.core.memory_service.settings", fake_settings),
            patch("app.core.memory_service.httpx.AsyncClient", return_value=mock_client),
        ):
            v1 = await compute_embedding("telenutrição CFN")
            v2 = await compute_embedding("telenutrição CFN")

        assert v1 == [0.1, 0.2, 0.3]
        assert v2 == [0.1, 0.2, 0.3]
        assert mock_client.post.await_count == 1

    def test_gemini_search_uses_fast_9s_timeout(self):
        import sys
        from types import ModuleType

        captured: dict = {}

        def fake_gemini(**kwargs):
            captured.clear()
            captured.update(kwargs)
            return MagicMock(**kwargs)

        fake_mod = ModuleType("langchain_google_genai")
        fake_mod.ChatGoogleGenerativeAI = fake_gemini

        with patch.dict(sys.modules, {"langchain_google_genai": fake_mod}):
            _create_gemini_llm(LLMRole.SEARCH)
            assert captured["timeout"] == 9
            assert captured["transport"] == "rest"

            _create_gemini_llm(LLMRole.DEEP_ANALYSIS)
            assert captured["timeout"] == 35
