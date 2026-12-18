"""Unit tests for Agent Core - LangGraph graph wiring, routing, and process_message."""

import json
import uuid
from unittest.mock import AsyncMock, patch, MagicMock

import pytest

from app.core.agent import (
    AgentState,
    AgentResponse,
    route_by_intent,
    _load_recent_context,
    process_message,
    _build_graph,
    _get_compiled_graph,
)


class TestRouteByIntent:
    """Tests for the route_by_intent routing function."""

    def test_routes_iot_command_to_iot_command(self):
        """When intent is iot_command, routes to iot_command node."""
        state: AgentState = {
            "messages": [],
            "intent": "iot_command",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
        }
        assert route_by_intent(state) == "iot_command"

    def test_routes_conversation_to_conversation(self):
        """When intent is conversation, routes to conversation node."""
        state: AgentState = {
            "messages": [],
            "intent": "conversation",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
        }
        assert route_by_intent(state) == "conversation"

    def test_routes_search_to_search(self):
        """When intent is search, routes to dedicated search node."""
        state: AgentState = {
            "messages": [],
            "intent": "search",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
        }
        assert route_by_intent(state) == "search"

    def test_routes_automation_to_automation(self):
        """When intent is automation, routes to dedicated automation node."""
        state: AgentState = {
            "messages": [],
            "intent": "automation",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
        }
        assert route_by_intent(state) == "automation"

    def test_routes_none_intent_to_conversation(self):
        """When intent is None, defaults to conversation."""
        state: AgentState = {
            "messages": [],
            "intent": None,
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
        }
        assert route_by_intent(state) == "conversation"

    def test_routes_missing_intent_key_to_conversation(self):
        """When intent key is missing from state, defaults to conversation."""
        state = {
            "messages": [],
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
        }
        assert route_by_intent(state) == "conversation"

    def test_routes_dev_task_to_dev_task(self):
        """When intent is dev_task, routes to dev_task node."""
        state: AgentState = {
            "messages": [],
            "intent": "dev_task",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
        }
        assert route_by_intent(state) == "dev_task"


class TestLoadRecentContext:
    """Tests for _load_recent_context Redis loading."""

    @pytest.mark.asyncio
    async def test_returns_empty_context_when_user_id_empty(self):
        """Returns empty messages list when user_id is empty."""
        result = await _load_recent_context("", "conv-123")
        assert result == {"messages": []}

    @pytest.mark.asyncio
    async def test_returns_empty_context_when_conversation_id_empty(self):
        """Returns empty messages list when conversation_id is empty."""
        result = await _load_recent_context("user-123", "")
        assert result == {"messages": []}

    @pytest.mark.asyncio
    @patch("app.core.agent._get_redis")
    async def test_loads_messages_from_redis(self, mock_get_redis):
        """Loads and parses messages from Redis session hash."""
        stored_messages = [
            {"role": "user", "content": "Olá"},
            {"role": "assistant", "content": "Oi! Como posso ajudar?"},
        ]
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = json.dumps(stored_messages)
        redis_mock.close = AsyncMock()
        mock_get_redis.return_value = redis_mock

        result = await _load_recent_context("user-123", "conv-456")

        assert result == {"messages": stored_messages}
        redis_mock.hget.assert_called_once_with("session:user-123:conv-456", "messages")

    @pytest.mark.asyncio
    @patch("app.core.agent._get_redis")
    async def test_returns_empty_when_no_session_in_redis(self, mock_get_redis):
        """Returns empty messages when Redis has no session data."""
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = None
        redis_mock.close = AsyncMock()
        mock_get_redis.return_value = redis_mock

        result = await _load_recent_context("user-123", "conv-456")

        assert result == {"messages": []}

    @pytest.mark.asyncio
    @patch("app.core.agent._get_redis")
    async def test_returns_empty_on_redis_connection_error(self, mock_get_redis):
        """Returns empty messages on Redis connection error (graceful fallback)."""
        mock_get_redis.side_effect = Exception("Connection refused")

        result = await _load_recent_context("user-123", "conv-456")

        assert result == {"messages": []}


class TestProcessMessage:
    """Tests for the process_message public entry point."""

    @pytest.mark.asyncio
    @patch("app.core.agent._get_compiled_graph")
    @patch("app.core.agent._load_recent_context")
    async def test_generates_new_conversation_id_when_none(self, mock_load_ctx, mock_get_graph):
        """When conversation_id is None, a new UUID is generated."""
        mock_load_ctx.return_value = {"messages": []}
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [{"role": "user", "content": "Olá"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-1",
            "conversation_id": "will-be-overridden",
            "response": "Olá! Sou Hermione.",
        }
        mock_get_graph.return_value = mock_graph

        result = await process_message("Olá", "user-1", conversation_id=None)

        assert isinstance(result, AgentResponse)
        # Verify generated UUID is valid
        parsed_uuid = uuid.UUID(result.conversation_id)
        assert parsed_uuid.version == 4

    @pytest.mark.asyncio
    @patch("app.core.agent._get_compiled_graph")
    @patch("app.core.agent._load_recent_context")
    async def test_uses_provided_conversation_id(self, mock_load_ctx, mock_get_graph):
        """When conversation_id is provided, it is used directly."""
        mock_load_ctx.return_value = {"messages": []}
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [{"role": "user", "content": "Olá"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-1",
            "conversation_id": "existing-conv-id",
            "response": "Olá! Sou Hermione.",
        }
        mock_get_graph.return_value = mock_graph

        result = await process_message("Olá", "user-1", conversation_id="existing-conv-id")

        assert result.conversation_id == "existing-conv-id"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_compiled_graph")
    @patch("app.core.agent._load_recent_context")
    async def test_returns_agent_response_with_content_and_intent(self, mock_load_ctx, mock_get_graph):
        """Returns AgentResponse with content, conversation_id, and intent."""
        mock_load_ctx.return_value = {"messages": []}
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [{"role": "user", "content": "Liga a luz"}],
            "intent": "iot_command",
            "context": {},
            "user_id": "user-1",
            "conversation_id": "conv-123",
            "response": "Pronto! Estou ligando o dispositivo luz_sala.",
        }
        mock_get_graph.return_value = mock_graph

        result = await process_message("Liga a luz", "user-1", conversation_id="conv-123")

        assert result.content == "Pronto! Estou ligando o dispositivo luz_sala."
        assert result.intent == "iot_command"
        assert result.conversation_id == "conv-123"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_compiled_graph")
    @patch("app.core.agent._load_recent_context")
    async def test_loads_context_from_redis(self, mock_load_ctx, mock_get_graph):
        """Redis context is loaded and passed in the initial state."""
        context_from_redis = {
            "messages": [
                {"role": "user", "content": "Mensagem anterior"},
                {"role": "assistant", "content": "Resposta anterior"},
            ]
        }
        mock_load_ctx.return_value = context_from_redis
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [{"role": "user", "content": "Nova msg"}],
            "intent": "conversation",
            "context": context_from_redis,
            "user_id": "user-1",
            "conversation_id": "conv-123",
            "response": "Resposta com contexto",
        }
        mock_get_graph.return_value = mock_graph

        await process_message("Nova msg", "user-1", conversation_id="conv-123")

        # Verify context was loaded
        mock_load_ctx.assert_called_once_with("user-1", "conv-123")
        # Verify context was passed to graph
        call_args = mock_graph.ainvoke.call_args[0][0]
        assert call_args["context"] == context_from_redis

    @pytest.mark.asyncio
    @patch("app.core.agent._get_compiled_graph")
    @patch("app.core.agent._load_recent_context")
    async def test_fallback_response_when_graph_returns_none(self, mock_load_ctx, mock_get_graph):
        """When graph returns None response, a fallback message is used."""
        mock_load_ctx.return_value = {"messages": []}
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [{"role": "user", "content": "Olá"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-1",
            "conversation_id": "conv-1",
            "response": None,
        }
        mock_get_graph.return_value = mock_graph

        result = await process_message("Olá", "user-1", conversation_id="conv-1")

        assert "Desculpe" in result.content

    @pytest.mark.asyncio
    @patch("app.core.agent._get_compiled_graph")
    @patch("app.core.agent._load_recent_context")
    async def test_initial_state_has_correct_structure(self, mock_load_ctx, mock_get_graph):
        """The initial state passed to the graph has the correct structure."""
        mock_load_ctx.return_value = {"messages": []}
        mock_graph = AsyncMock()
        mock_graph.ainvoke.return_value = {
            "messages": [{"role": "user", "content": "Test"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-1",
            "conversation_id": "conv-1",
            "response": "Reply",
        }
        mock_get_graph.return_value = mock_graph

        await process_message("Test", "user-1", conversation_id="conv-1")

        call_args = mock_graph.ainvoke.call_args[0][0]
        assert call_args["messages"] == [{"role": "user", "content": "Test"}]
        assert call_args["intent"] is None
        assert call_args["user_id"] == "user-1"
        assert call_args["conversation_id"] == "conv-1"
        assert call_args["response"] is None


class TestBuildGraph:
    """Tests for the LangGraph graph building."""

    def test_build_graph_compiles_without_error(self):
        """The graph compiles successfully into a runnable."""
        compiled = _build_graph()
        assert compiled is not None

    def test_get_compiled_graph_returns_singleton(self):
        """_get_compiled_graph returns the same instance on repeated calls."""
        import app.core.agent as agent_module
        # Reset to ensure clean state
        agent_module._compiled_graph = None
        graph1 = _get_compiled_graph()
        graph2 = _get_compiled_graph()
        assert graph1 is graph2
        # Cleanup
        agent_module._compiled_graph = None


class TestAgentResponse:
    """Tests for the AgentResponse model."""

    def test_creates_valid_response(self):
        """AgentResponse can be created with all required fields."""
        response = AgentResponse(
            content="Olá!",
            conversation_id="conv-123",
            intent="conversation",
        )
        assert response.content == "Olá!"
        assert response.conversation_id == "conv-123"
        assert response.intent == "conversation"

    def test_serializes_to_dict(self):
        """AgentResponse serializes correctly."""
        response = AgentResponse(
            content="Test",
            conversation_id="id-1",
            intent="iot_command",
        )
        data = response.model_dump()
        assert data == {
            "content": "Test",
            "conversation_id": "id-1",
            "intent": "iot_command",
            "personality_mode": None,
            "mood": "neutral",
            "tool_calls": [],
            "pending_approvals": [],
        }
