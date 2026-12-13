"""Unit tests covering P2 improvements:
- Multi-IA routing (Ollama, Anthropic Claude, Google Gemini, OpenAI) & automatic failover
- Active `search` and `automation` LangGraph nodes
- WebSocket token streaming (`start`, `chunk`, `done`)
- MQTT over TLS (port 8883)
"""

import ssl
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.conversation import router as conversation_router
from app.core.auth import TokenPayload
from app.core.automation import _parse_automation_regex, handle_automation_node
from app.core.llm_provider import (
    LLMProvider,
    LLMRole,
    get_provider_chain_for_role,
    invoke_with_fallback,
    llm_metrics,
    stream_with_fallback,
)
from app.core.mqtt_client import MQTTManager
from app.core.search import SearchResult, handle_search_node


class TestMultiIALlmProvider:
    """Tests for Multi-IA task routing and automatic failover."""

    def test_auto_mode_routes_dev_task_to_anthropic_and_search_to_gemini(self):
        """In auto mode with all providers configured, each role follows task preference."""
        fake_settings = SimpleNamespace(
            llm_provider="auto",
            llm_routing_enabled=True,
            llm_fallback_order="ollama,anthropic,gemini,openai",
            ollama_base_url="http://ollama:11434",
            anthropic_api_key="sk-ant-api03-valid-key-1234567890",
            gemini_api_key="AIzaSyValidGeminiKey1234567890",
            openai_api_key="sk-proj-valid-openai-key-12345678901234567890",
            llm_provider_dev_task="",
            llm_provider_search="",
            llm_provider_conversation="",
        )
        with patch("app.core.llm_provider.settings", fake_settings):
            dev_chain = get_provider_chain_for_role(LLMRole.DEV_TASK)
            search_chain = get_provider_chain_for_role(LLMRole.SEARCH)
            conv_chain = get_provider_chain_for_role(LLMRole.CONVERSATION)

        assert dev_chain[0] == LLMProvider.ANTHROPIC
        assert search_chain[0] == LLMProvider.GEMINI
        assert conv_chain[0] == LLMProvider.OLLAMA
        assert set(dev_chain) == {
            LLMProvider.ANTHROPIC,
            LLMProvider.OPENAI,
            LLMProvider.GEMINI,
            LLMProvider.OLLAMA,
        }

    def test_per_role_override_takes_precedence(self):
        """An explicit per-role override places that provider first in the chain."""
        fake_settings = SimpleNamespace(
            llm_provider="ollama",
            llm_routing_enabled=True,
            llm_fallback_order="ollama,anthropic,gemini,openai",
            ollama_base_url="http://ollama:11434",
            anthropic_api_key="sk-ant-api03-valid-key-1234567890",
            gemini_api_key="AIzaSyValidGeminiKey1234567890",
            openai_api_key="",
            llm_provider_search="gemini",
        )
        with patch("app.core.llm_provider.settings", fake_settings):
            chain = get_provider_chain_for_role(LLMRole.SEARCH)

        assert chain[0] == LLMProvider.GEMINI
        assert LLMProvider.OLLAMA in chain

    @pytest.mark.asyncio
    async def test_invoke_with_fallback_recovers_on_primary_failure(self):
        """If primary provider raises, invoke_with_fallback automatically fails over."""
        failing_llm = AsyncMock()
        failing_llm.ainvoke = AsyncMock(side_effect=RuntimeError("Ollama timeout"))

        backup_response = MagicMock(content="Resposta via Claude!")
        backup_llm = AsyncMock()
        backup_llm.ainvoke = AsyncMock(return_value=backup_response)

        before_fallbacks = llm_metrics["fallbacks"]["conversation->anthropic"]

        with patch(
            "app.core.llm_provider.get_fallback_llms",
            return_value=[
                (LLMProvider.OLLAMA, failing_llm),
                (LLMProvider.ANTHROPIC, backup_llm),
            ],
        ):
            response, used_provider = await invoke_with_fallback(LLMRole.CONVERSATION, [])

        assert response.content == "Resposta via Claude!"
        assert used_provider == LLMProvider.ANTHROPIC
        assert llm_metrics["fallbacks"]["conversation->anthropic"] == before_fallbacks + 1

    @pytest.mark.asyncio
    async def test_stream_with_fallback_recovers_before_first_chunk(self):
        """If primary streaming provider fails before yielding, fallback streams chunks."""

        class FailingStreamLLM:
            async def astream(self, messages):
                raise RuntimeError("Primary stream down")
                yield  # pragma: no cover

        class WorkingStreamLLM:
            async def astream(self, messages):
                yield MagicMock(content="Olá ")
                yield MagicMock(content="mundo!")

        with patch(
            "app.core.llm_provider.get_fallback_llms",
            return_value=[
                (LLMProvider.OLLAMA, FailingStreamLLM()),
                (LLMProvider.GEMINI, WorkingStreamLLM()),
            ],
        ):
            collected = []
            async for delta, provider in stream_with_fallback(LLMRole.SEARCH, []):
                collected.append((delta, provider))

        assert collected == [
            ("Olá ", LLMProvider.GEMINI),
            ("mundo!", LLMProvider.GEMINI),
        ]


class TestSearchNode:
    """Tests for the LangGraph web search node."""

    @pytest.mark.asyncio
    async def test_handle_search_node_synthesizes_in_scientist_mode(self):
        """Search node runs web_search, forces scientist mode, and synthesizes with LLM."""
        fake_results = [
            SearchResult(
                title="Python 3.13",
                snippet="Python 3.13 traz melhorias de desempenho e JIT experimental.",
                url="https://docs.python.org/3.13/",
                source="duckduckgo",
            )
        ]
        state = {
            "messages": [{"role": "user", "content": "Pesquise novidades do Python 3.13"}],
            "intent": "search",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
            "personality_mode": None,
        }

        with (
            patch("app.core.search.web_search", new_callable=AsyncMock, return_value=fake_results),
            patch("app.core.search.is_mock_mode", return_value=False),
            patch(
                "app.core.search.invoke_with_fallback",
                new_callable=AsyncMock,
                return_value=(MagicMock(content="O Python 3.13 trouxe JIT experimental."), LLMProvider.GEMINI),
            ),
        ):
            result = await handle_search_node(state)

        assert result["personality_mode"] == "scientist"
        assert "Python 3.13" in result["response"]
        assert len(result["context"]["last_search_results"]) == 1
        assert result["context"]["llm_provider"] == "gemini"


class TestAutomationNode:
    """Tests for the LangGraph automation (routine creation) node."""

    def test_regex_parser_extracts_time_routine(self):
        spec = _parse_automation_regex("Crie uma rotina para ligar a luz da sala todo dia às 18:30")
        assert spec is not None
        assert spec["trigger_type"] == "time"
        assert spec["trigger_config"]["time"] == "18:30"
        assert spec["actions"][0]["action"] == "turn_on"
        assert "luz" in spec["actions"][0]["device_id"]

    def test_regex_parser_extracts_temperature_condition_routine(self):
        spec = _parse_automation_regex("Quando a temperatura passar de 30 graus, desligue o abajur")
        assert spec is not None
        assert spec["trigger_type"] == "device_state"
        assert spec["trigger_config"]["field"] == "temperature"
        assert spec["trigger_config"]["operator"] == ">"
        assert spec["trigger_config"]["value"] == 30.0
        assert spec["actions"][0]["action"] == "turn_off"

    @pytest.mark.asyncio
    async def test_handle_automation_node_persists_and_confirms(self):
        state = {
            "messages": [{"role": "user", "content": "Crie uma rotina para ligar a luz da sala às 18h"}],
            "intent": "automation",
            "context": {},
            "user_id": "11111111-1111-1111-1111-111111111111",
            "conversation_id": "c1",
            "response": None,
            "personality_mode": None,
        }

        with (
            patch("app.core.automation.is_mock_mode", return_value=True),
            patch(
                "app.core.automation._persist_routine",
                new_callable=AsyncMock,
                return_value="routine-uuid-123",
            ) as mock_persist,
        ):
            result = await handle_automation_node(state)

        mock_persist.assert_awaited_once()
        assert result["context"]["last_created_routine"]["id"] == "routine-uuid-123"
        assert result["context"]["last_created_routine"]["persisted"] is True
        assert "18:00" in result["response"]


class TestWebSocketStreaming:
    """Tests for opt-in WebSocket token streaming."""

    def test_websocket_stream_query_param_emits_start_chunk_done(self):
        test_app = FastAPI()
        test_app.include_router(conversation_router, prefix="/conversation")

        fake_payload = TokenPayload(
            user_id="user-stream",
            email="stream@test.com",
            exp="2099-01-01T00:00:00+00:00",
        )

        async def fake_stream(message, user_id, conversation_id):
            yield {
                "type": "start",
                "conversation_id": "conv-stream-1",
                "intent": "conversation",
                "personality_mode": "nerd",
            }
            yield {
                "type": "chunk",
                "delta": "Fala ",
                "conversation_id": "conv-stream-1",
                "intent": "conversation",
                "personality_mode": "nerd",
            }
            yield {
                "type": "chunk",
                "delta": "campeão!",
                "conversation_id": "conv-stream-1",
                "intent": "conversation",
                "personality_mode": "nerd",
            }
            yield {
                "type": "done",
                "content": "Fala campeão!",
                "conversation_id": "conv-stream-1",
                "intent": "conversation",
                "personality_mode": "nerd",
            }

        with (
            patch("app.api.conversation.verify_token", return_value=fake_payload),
            patch("app.api.conversation.process_message_stream", side_effect=fake_stream),
        ):
            client = TestClient(test_app)
            with client.websocket_connect("/conversation/ws?token=valid&stream=true") as ws:
                ws.send_text("E aí Hermione")
                ev1 = ws.receive_json()
                ev2 = ws.receive_json()
                ev3 = ws.receive_json()
                ev4 = ws.receive_json()

        assert ev1["type"] == "start"
        assert ev2["type"] == "chunk" and ev2["delta"] == "Fala "
        assert ev3["type"] == "chunk" and ev3["delta"] == "campeão!"
        assert ev4["type"] == "done" and ev4["content"] == "Fala campeão!"
        assert ev4["personality_mode"] == "nerd"


class TestMqttTlsSupport:
    """Tests for MQTT over TLS (port 8883)."""

    def test_port_8883_automatically_enables_tls_context(self):
        mgr = MQTTManager(host="broker.local", port=8883)
        assert mgr.use_tls is True
        ctx = mgr._build_tls_context()
        assert isinstance(ctx, ssl.SSLContext)
        assert ctx.minimum_version == ssl.TLSVersion.TLSv1_2

    def test_port_1883_without_tls_returns_none_context(self):
        mgr = MQTTManager(host="broker.local", port=1883, use_tls=False)
        assert mgr.use_tls is False
        assert mgr._build_tls_context() is None
