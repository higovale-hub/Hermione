"""Unit tests for OpenAI GPT-6 family task-based model routing (Astra, Sol, Terra, Luna)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage

from app.core.llm_provider import (
    LLMRole,
    _create_openai_llm,
    extract_llm_text,
    get_openai_model_routing_table,
    is_gpt6_or_reasoning_model,
    resolve_openai_model,
    select_conversation_role,
)


class TestGPT6TaskRouting:
    def test_default_task_to_model_mapping(self):
        table = get_openai_model_routing_table()

        # Flagship deep reasoning & coding → GPT-6.3 Astra
        assert table["dev_task"] == "gpt-6.3-astra"
        assert table["deep_analysis"] == "gpt-6.3-astra"

        # Primary daily chat, ReAct agent & web synthesis → GPT-6.2 Sol
        assert table["conversation"] == "gpt-6.2-sol"
        assert table["agent"] == "gpt-6.2-sol"
        assert table["search"] == "gpt-6.2-sol"

        # Multimodal vision, attachments & fact learning → GPT-6.1 Terra
        assert table["vision"] == "gpt-6.1-terra"
        assert table["learning"] == "gpt-6.1-terra"

        # Ultra-fast classification, mode detection, IoT automation & Alexa → GPT-6 Luna
        assert table["intent"] == "gpt-6-luna"
        assert table["mode"] == "gpt-6-luna"
        assert table["automation"] == "gpt-6-luna"
        assert table["alexa"] == "gpt-6-luna"

    def test_per_role_override_takes_precedence(self):
        fake_settings = SimpleNamespace(
            openai_model="gpt-6.2-sol",
            openai_model_astra="gpt-6.3-astra",
            openai_model_sol="gpt-6.2-sol",
            openai_model_terra="gpt-6.1-terra",
            openai_model_luna="gpt-6-luna",
            openai_model_search="gpt-6.3-astra",
        )
        with patch("app.core.llm_provider.settings", fake_settings):
            assert resolve_openai_model(LLMRole.SEARCH) == "gpt-6.3-astra"
            assert resolve_openai_model(LLMRole.INTENT) == "gpt-6-luna"

    def test_is_gpt6_or_reasoning_model_detection(self):
        assert is_gpt6_or_reasoning_model("gpt-6.3-astra") is True
        assert is_gpt6_or_reasoning_model("gpt-6.2-sol") is True
        assert is_gpt6_or_reasoning_model("gpt-6.1-terra") is True
        assert is_gpt6_or_reasoning_model("gpt-6-luna") is True
        assert is_gpt6_or_reasoning_model("gpt-4o-mini") is False

    def test_create_openai_llm_uses_responses_api_and_omits_temperature_for_gpt6(self):
        captured: dict = {}

        def fake_chat_openai(**kwargs):
            captured.clear()
            captured.update(kwargs)
            return MagicMock(**kwargs)

        with patch("app.core.llm_provider.ChatOpenAI", side_effect=fake_chat_openai):
            _create_openai_llm(LLMRole.INTENT)
            assert captured["model"] == "gpt-6-luna"
            assert captured["use_responses_api"] is True
            assert captured["reasoning"] == {"effort": "low"}
            assert captured["max_tokens"] >= 320
            assert "temperature" not in captured

            _create_openai_llm(LLMRole.DEV_TASK)
            assert captured["model"] == "gpt-6.3-astra"
            assert captured["use_responses_api"] is True
            assert captured["reasoning"] == {"effort": "medium"}
            assert "temperature" not in captured

            _create_openai_llm(LLMRole.VISION)
            assert captured["model"] == "gpt-6.1-terra"
            assert captured["use_responses_api"] is True
            assert captured["reasoning"] == {"effort": "low"}

    def test_create_openai_llm_keeps_temperature_for_legacy_gpt4o(self):
        captured: dict = {}
        fake_settings = SimpleNamespace(
            openai_api_key="sk-test-key",
            openai_model="gpt-4o-mini",
            openai_model_astra="",
            openai_model_sol="",
            openai_model_terra="",
            openai_model_luna="",
            openai_model_conversation="gpt-4o-mini",
        )

        def fake_chat_openai(**kwargs):
            captured.clear()
            captured.update(kwargs)
            return MagicMock(**kwargs)

        with (
            patch("app.core.llm_provider.settings", fake_settings),
            patch("app.core.llm_provider.ChatOpenAI", side_effect=fake_chat_openai),
        ):
            _create_openai_llm(LLMRole.CONVERSATION)
            assert captured["model"] == "gpt-4o-mini"
            assert captured["temperature"] == 0.7
            assert "use_responses_api" not in captured


class TestDynamicConversationEscalationAndTextExtraction:
    def test_select_conversation_role_routes_complex_prompts_to_astra(self):
        assert select_conversation_role("Bom dia! Como está o Flamengo?", "nerd") == LLMRole.CONVERSATION
        assert (
            select_conversation_role("Monte um plano alimentar completo de 2200 kcal para atleta", "scientist")
            == LLMRole.DEEP_ANALYSIS
        )
        assert (
            select_conversation_role("Refatore a arquitetura do serviço de filas em Python", "scientist")
            == LLMRole.DEEP_ANALYSIS
        )
        assert (
            select_conversation_role("Analise esse código:\n```python\ndef x(): pass\n```", "nerd")
            == LLMRole.DEEP_ANALYSIS
        )

    def test_extract_llm_text_handles_responses_api_blocks_and_strings(self):
        resp_api_msg = AIMessage(
            content=[{"type": "text", "text": "Olá ", "annotations": []}, {"type": "text", "text": "mundo!"}]
        )
        assert extract_llm_text(resp_api_msg) == "Olá mundo!"
        assert extract_llm_text(AIMessage(content="Texto simples")) == "Texto simples"
        assert extract_llm_text([{"type": "output_text", "text": "Bloco"}]) == "Bloco"
        assert extract_llm_text(None) == ""
