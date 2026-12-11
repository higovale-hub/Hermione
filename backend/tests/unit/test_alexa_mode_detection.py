"""Unit tests for _detect_mode_by_keywords in the Alexa module.

Tests the keyword-based personality mode detection (Layer 1) which provides
instant mode classification without LLM calls.

Validates: Requirements 2.3
"""

import asyncio
from unittest.mock import patch, AsyncMock

import pytest

from app.api.alexa import _detect_mode_by_keywords, _detect_mode_with_fallback


class TestDetectModeByKeywords:
    """Test Layer 1: keyword heuristic detection."""

    # --- Scientist mode detection ---

    def test_scientist_mode_explica(self):
        mode, confidence = _detect_mode_by_keywords("me explica como funciona a inflação")
        assert mode == "scientist"
        assert confidence >= 0.7

    def test_scientist_mode_como_funciona(self):
        mode, confidence = _detect_mode_by_keywords("como funciona o motor de um carro?")
        assert mode == "scientist"
        assert confidence >= 0.7

    def test_scientist_mode_por_que(self):
        mode, confidence = _detect_mode_by_keywords("por que o céu é azul?")
        assert mode == "scientist"
        assert confidence >= 0.7

    def test_scientist_mode_ciencia(self):
        mode, confidence = _detect_mode_by_keywords("quero saber mais sobre ciência espacial")
        assert mode == "scientist"
        assert confidence >= 0.7

    def test_scientist_mode_pesquisa(self):
        mode, confidence = _detect_mode_by_keywords("pesquisa sobre mudanças climáticas")
        assert mode == "scientist"
        assert confidence >= 0.7

    def test_scientist_mode_dados(self):
        mode, confidence = _detect_mode_by_keywords("quais são os dados sobre vacinação?")
        assert mode == "scientist"
        assert confidence >= 0.7

    def test_scientist_mode_estudo(self):
        mode, confidence = _detect_mode_by_keywords("vi um estudo interessante sobre sono")
        assert mode == "scientist"
        assert confidence >= 0.7

    def test_scientist_multiple_keywords_higher_confidence(self):
        mode, confidence = _detect_mode_by_keywords(
            "me explica como funciona a pesquisa sobre dados de saúde"
        )
        assert mode == "scientist"
        assert confidence >= 0.8

    # --- Nerd mode detection ---

    def test_nerd_mode_filme(self):
        mode, confidence = _detect_mode_by_keywords("me indica um filme bom")
        assert mode == "nerd"
        assert confidence >= 0.7

    def test_nerd_mode_flamengo(self):
        mode, confidence = _detect_mode_by_keywords("e o flamengo ontem?")
        assert mode == "nerd"
        assert confidence >= 0.7

    def test_nerd_mode_game(self):
        mode, confidence = _detect_mode_by_keywords("qual o melhor game de 2024?")
        assert mode == "nerd"
        assert confidence >= 0.7

    def test_nerd_mode_serie(self):
        mode, confidence = _detect_mode_by_keywords("que série você recomenda?")
        assert mode == "nerd"
        assert confidence >= 0.7

    def test_nerd_mode_opiniao(self):
        mode, confidence = _detect_mode_by_keywords("o que acha de inteligência artificial?")
        assert mode == "nerd"
        assert confidence >= 0.7

    # --- Mixed mode detection ---

    def test_mixed_mode_technical_plus_casual(self):
        mode, confidence = _detect_mode_by_keywords(
            "me explica de forma divertida como funciona um buraco negro"
        )
        assert mode == "mixed"
        assert confidence >= 0.7

    def test_mixed_mode_traduz_pra_leigo(self):
        mode, confidence = _detect_mode_by_keywords(
            "traduz isso pra leigo: como funciona a inflação"
        )
        assert mode == "mixed"
        assert confidence >= 0.7

    def test_mixed_mode_equal_scores(self):
        # One nerd keyword + one scientist keyword, no casual markers
        mode, confidence = _detect_mode_by_keywords(
            "filme sobre ciência"
        )
        assert mode == "mixed"

    # --- Default (no keywords) ---

    def test_default_nerd_no_keywords(self):
        mode, confidence = _detect_mode_by_keywords("oi tudo bem")
        assert mode == "nerd"
        assert confidence < 0.7  # Low confidence triggers fallback

    def test_default_nerd_empty_message(self):
        mode, confidence = _detect_mode_by_keywords("")
        assert mode == "nerd"
        assert confidence < 0.7

    def test_default_nerd_random_text(self):
        mode, confidence = _detect_mode_by_keywords("bom dia minha querida")
        assert mode == "nerd"
        assert confidence < 0.7

    # --- Return value format ---

    def test_returns_tuple(self):
        result = _detect_mode_by_keywords("qualquer coisa")
        assert isinstance(result, tuple)
        assert len(result) == 2

    def test_mode_is_valid_string(self):
        mode, _ = _detect_mode_by_keywords("me explica algo")
        assert mode in ("nerd", "scientist", "mixed")

    def test_confidence_is_float(self):
        _, confidence = _detect_mode_by_keywords("me explica algo")
        assert isinstance(confidence, float)
        assert 0.0 <= confidence <= 1.0


class TestDetectModeWithFallback:
    """Test the full detection with LLM fallback (Layer 1 + Layer 2)."""

    @pytest.mark.asyncio
    async def test_high_confidence_no_fallback(self):
        """When confidence >= 0.7, LLM fallback should NOT be called."""
        with patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock) as mock_llm:
            mode = await _detect_mode_with_fallback("me explica como funciona a inflação")
            assert mode == "scientist"
            mock_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_low_confidence_triggers_fallback(self):
        """When confidence < 0.7, LLM fallback should be called."""
        with patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock) as mock_llm:
            mock_llm.return_value = "scientist"
            mode = await _detect_mode_with_fallback("oi tudo bem")
            assert mode == "scientist"
            mock_llm.assert_called_once_with("oi tudo bem")

    @pytest.mark.asyncio
    async def test_fallback_timeout_uses_keyword_result(self):
        """When LLM fallback times out, use keyword result."""
        async def slow_detect(msg):
            await asyncio.sleep(5)
            return "scientist"

        with patch("app.core.agent._detect_personality_mode", side_effect=slow_detect):
            mode = await _detect_mode_with_fallback("oi tudo bem")
            # Should use keyword default (nerd) since fallback timed out
            assert mode == "nerd"

    @pytest.mark.asyncio
    async def test_fallback_exception_uses_keyword_result(self):
        """When LLM fallback raises exception, use keyword result."""
        with patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock) as mock_llm:
            mock_llm.side_effect = RuntimeError("API error")
            mode = await _detect_mode_with_fallback("oi tudo bem")
            assert mode == "nerd"
