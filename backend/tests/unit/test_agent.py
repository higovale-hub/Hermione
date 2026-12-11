"""Unit tests for Agent Core - classify_intent_node and handle_iot_command_node."""

from unittest.mock import AsyncMock, patch, MagicMock

import pytest

from app.core.agent import (
    AgentState,
    classify_intent_node,
    handle_iot_command_node,
    _extract_intent,
    _parse_iot_command,
    _build_iot_response,
    VALID_INTENTS,
    VALID_IOT_ACTIONS,
    IOT_ERROR_EXTRACTION,
    IOT_ERROR_INVALID_ACTION,
)


class TestExtractIntent:
    """Tests for the _extract_intent helper function."""

    def test_valid_intents_recognized(self):
        """Each valid intent string is correctly extracted."""
        for intent in VALID_INTENTS:
            assert _extract_intent(intent) == intent

    def test_intent_with_whitespace(self):
        """Intents with leading/trailing whitespace are cleaned."""
        assert _extract_intent("  iot_command  ") == "iot_command"
        assert _extract_intent("\nconversation\n") == "conversation"

    def test_intent_with_punctuation(self):
        """Intents with trailing punctuation are cleaned."""
        assert _extract_intent("search.") == "search"
        assert _extract_intent("automation,") == "automation"

    def test_intent_case_insensitive(self):
        """Intent extraction is case-insensitive."""
        assert _extract_intent("IOT_COMMAND") == "iot_command"
        assert _extract_intent("Conversation") == "conversation"
        assert _extract_intent("SEARCH") == "search"

    def test_intent_found_within_text(self):
        """Intent can be found within a longer response text."""
        assert _extract_intent("The intent is iot_command here") == "iot_command"
        assert _extract_intent("I classify this as search") == "search"

    def test_invalid_intent_defaults_to_conversation(self):
        """Unknown text defaults to conversation."""
        assert _extract_intent("unknown") == "conversation"
        assert _extract_intent("") == "conversation"
        assert _extract_intent("something_else") == "conversation"


class TestClassifyIntentNode:
    """Tests for the classify_intent_node LangGraph node function."""

    def _make_state(self, messages=None, **kwargs) -> AgentState:
        """Helper to create a valid AgentState."""
        return AgentState(
            messages=messages or [],
            intent=None,
            context={},
            user_id="test-user",
            conversation_id="test-conv",
            response=None,
            **kwargs,
        )

    @pytest.mark.asyncio
    async def test_empty_messages_defaults_to_conversation(self):
        """When no messages exist, intent defaults to conversation."""
        state = self._make_state(messages=[])
        result = await classify_intent_node(state)
        assert result["intent"] == "conversation"

    @pytest.mark.asyncio
    async def test_empty_message_content_defaults_to_conversation(self):
        """When latest message has empty content, intent defaults to conversation."""
        state = self._make_state(messages=[{"role": "user", "content": ""}])
        result = await classify_intent_node(state)
        assert result["intent"] == "conversation"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_llm")
    async def test_classifies_iot_command(self, mock_get_llm):
        """LLM returning 'iot_command' classifies correctly."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "iot_command"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Liga a luz da sala"}])
        result = await classify_intent_node(state)
        assert result["intent"] == "iot_command"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_llm")
    async def test_classifies_conversation(self, mock_get_llm):
        """LLM returning 'conversation' classifies correctly."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "conversation"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Bom dia, como vai?"}])
        result = await classify_intent_node(state)
        assert result["intent"] == "conversation"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_llm")
    async def test_classifies_search(self, mock_get_llm):
        """LLM returning 'search' classifies correctly."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "search"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Pesquise sobre Python"}])
        result = await classify_intent_node(state)
        assert result["intent"] == "search"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_llm")
    async def test_classifies_automation(self, mock_get_llm):
        """LLM returning 'automation' classifies correctly."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "automation"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(
            messages=[{"role": "user", "content": "Crie uma rotina para ligar a luz às 18h"}]
        )
        result = await classify_intent_node(state)
        assert result["intent"] == "automation"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_llm")
    async def test_invalid_llm_response_defaults_to_conversation(self, mock_get_llm):
        """When LLM returns an invalid intent, default to conversation."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "I'm not sure what this means"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "teste"}])
        result = await classify_intent_node(state)
        assert result["intent"] == "conversation"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_llm")
    async def test_llm_error_defaults_to_conversation(self, mock_get_llm):
        """When LLM raises an exception, default to conversation."""
        mock_llm = AsyncMock()
        mock_llm.ainvoke = AsyncMock(side_effect=Exception("API error"))
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Liga a luz"}])
        result = await classify_intent_node(state)
        assert result["intent"] == "conversation"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_llm")
    async def test_uses_latest_message(self, mock_get_llm):
        """The node classifies the latest message in the list."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "search"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(
            messages=[
                {"role": "user", "content": "Bom dia"},
                {"role": "assistant", "content": "Olá!"},
                {"role": "user", "content": "Pesquise algo"},
            ]
        )
        result = await classify_intent_node(state)
        assert result["intent"] == "search"
        # Verify the LLM was called with the latest message content
        call_args = mock_llm.ainvoke.call_args[0][0]
        assert call_args[1].content == "Pesquise algo"

    @pytest.mark.asyncio
    async def test_returns_agent_state(self):
        """The node returns a valid AgentState with intent set."""
        state = self._make_state(messages=[])
        result = await classify_intent_node(state)
        assert "intent" in result
        assert "messages" in result
        assert "context" in result
        assert "user_id" in result
        assert "conversation_id" in result
        assert "response" in result


from app.core.agent import handle_conversation_node, HERMIONE_PERSONALITY_PROMPT


class TestHandleConversationNode:
    """Tests for the handle_conversation_node LangGraph node function."""

    def _make_state(self, messages=None, context=None, **kwargs) -> AgentState:
        """Helper to create a valid AgentState."""
        return AgentState(
            messages=messages or [],
            intent="conversation",
            context=context or {},
            user_id="test-user",
            conversation_id="test-conv",
            response=None,
            **kwargs,
        )

    @pytest.mark.asyncio
    async def test_empty_messages_returns_greeting(self):
        """When no messages exist, return a default greeting."""
        state = self._make_state(messages=[])
        result = await handle_conversation_node(state)
        assert result["response"] == "E aí! Sou a Hermione. Pode falar, tô ouvindo! 💜"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_conversation_llm")
    async def test_generates_response_from_user_message(self, mock_get_llm):
        """Generates a response based on the user's message."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "Olá! Estou muito bem, obrigada por perguntar!"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Bom dia, como vai?"}])
        result = await handle_conversation_node(state)
        assert result["response"] == "Olá! Estou muito bem, obrigada por perguntar!"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_conversation_llm")
    async def test_includes_personality_system_prompt(self, mock_get_llm):
        """The personality system prompt is included in the LLM call."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "Resposta da Hermione"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Oi"}])
        await handle_conversation_node(state)

        call_args = mock_llm.ainvoke.call_args[0][0]
        # First message should be a personality system prompt that starts with "Você é Hermione"
        assert call_args[0].content.startswith("Você é Hermione")

    @pytest.mark.asyncio
    @patch("app.core.agent._get_conversation_llm")
    async def test_includes_context_messages_for_continuity(self, mock_get_llm):
        """Recent messages from context are included for conversational continuity."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "Continuando a conversa..."
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        context = {
            "messages": [
                {"role": "user", "content": "Mensagem anterior"},
                {"role": "assistant", "content": "Resposta anterior"},
            ]
        }
        state = self._make_state(
            messages=[{"role": "user", "content": "Nova mensagem"}],
            context=context,
        )
        await handle_conversation_node(state)

        call_args = mock_llm.ainvoke.call_args[0][0]
        # System prompt + 2 context messages + current user message = 4
        assert len(call_args) == 4
        assert call_args[1].content == "Mensagem anterior"  # HumanMessage
        assert call_args[2].content == "Resposta anterior"  # AIMessage
        assert call_args[3].content == "Nova mensagem"  # HumanMessage (current)

    @pytest.mark.asyncio
    @patch("app.core.agent._get_conversation_llm")
    async def test_empty_context_messages_still_works(self, mock_get_llm):
        """When context has no messages, only personality + user message are sent."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "Olá!"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(
            messages=[{"role": "user", "content": "Oi"}],
            context={},
        )
        await handle_conversation_node(state)

        call_args = mock_llm.ainvoke.call_args[0][0]
        # System prompt + current user message = 2
        assert len(call_args) == 2

    @pytest.mark.asyncio
    @patch("app.core.agent._get_conversation_llm")
    async def test_llm_error_returns_apologetic_message(self, mock_get_llm):
        """When LLM raises an exception, return an apologetic message in Portuguese."""
        mock_llm = AsyncMock()
        mock_llm.ainvoke = AsyncMock(side_effect=Exception("API connection error"))
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Olá"}])
        result = await handle_conversation_node(state)
        assert "Desculpe" in result["response"]
        assert "tentar novamente" in result["response"]

    @pytest.mark.asyncio
    @patch("app.core.agent._get_conversation_llm")
    async def test_sets_response_in_state(self, mock_get_llm):
        """The node sets state['response'] with the generated text."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "Teste de resposta"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Teste"}])
        result = await handle_conversation_node(state)
        assert result["response"] == "Teste de resposta"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_conversation_llm")
    async def test_handles_string_messages(self, mock_get_llm):
        """The node handles messages that are plain strings (not dicts)."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "Resposta"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_get_llm.return_value = mock_llm

        state = self._make_state(messages=["Mensagem como string"])
        result = await handle_conversation_node(state)
        assert result["response"] == "Resposta"
        # Verify it sent the string as user message
        call_args = mock_llm.ainvoke.call_args[0][0]
        assert call_args[-1].content == "Mensagem como string"


class TestParseIotCommand:
    """Tests for the _parse_iot_command helper function."""

    def test_valid_turn_on_command(self):
        """Parses a valid turn_on command JSON."""
        result = _parse_iot_command('{"device_id": "luz_sala", "action": "turn_on", "params": {}}')
        assert result == {"device_id": "luz_sala", "action": "turn_on", "params": {}}

    def test_valid_turn_off_command(self):
        """Parses a valid turn_off command JSON."""
        result = _parse_iot_command('{"device_id": "ventilador_quarto", "action": "turn_off", "params": {}}')
        assert result == {"device_id": "ventilador_quarto", "action": "turn_off", "params": {}}

    def test_valid_set_brightness_command(self):
        """Parses a valid set_brightness command with params."""
        result = _parse_iot_command('{"device_id": "luz_escritorio", "action": "set_brightness", "params": {"brightness": 75}}')
        assert result == {"device_id": "luz_escritorio", "action": "set_brightness", "params": {"brightness": 75}}

    def test_valid_status_command(self):
        """Parses a valid status command."""
        result = _parse_iot_command('{"device_id": "lampada_cozinha", "action": "status", "params": {}}')
        assert result == {"device_id": "lampada_cozinha", "action": "status", "params": {}}

    def test_json_with_surrounding_text(self):
        """Extracts JSON from response with surrounding text."""
        text = 'Here is the extracted command: {"device_id": "luz_sala", "action": "turn_on", "params": {}} hope that helps!'
        result = _parse_iot_command(text)
        assert result == {"device_id": "luz_sala", "action": "turn_on", "params": {}}

    def test_null_device_id_returns_none(self):
        """Returns None when device_id is null."""
        result = _parse_iot_command('{"device_id": null, "action": null, "params": {}}')
        assert result is None

    def test_invalid_action_returns_none(self):
        """Returns None when action is not in valid set."""
        result = _parse_iot_command('{"device_id": "luz_sala", "action": "explode", "params": {}}')
        assert result is None

    def test_missing_json_returns_none(self):
        """Returns None when no JSON found in response."""
        result = _parse_iot_command("I couldn't understand the command")
        assert result is None

    def test_invalid_json_returns_none(self):
        """Returns None when JSON is malformed."""
        result = _parse_iot_command('{"device_id": "luz", "action": }')
        assert result is None

    def test_empty_string_returns_none(self):
        """Returns None for empty string."""
        result = _parse_iot_command("")
        assert result is None

    def test_missing_params_defaults_to_empty_dict(self):
        """When params key is missing, defaults to empty dict."""
        result = _parse_iot_command('{"device_id": "luz_sala", "action": "turn_on"}')
        assert result == {"device_id": "luz_sala", "action": "turn_on", "params": {}}


class TestBuildIotResponse:
    """Tests for the _build_iot_response helper function."""

    def test_turn_on_response(self):
        """Builds correct Portuguese response for turn_on."""
        command = {"device_id": "luz_sala", "action": "turn_on", "params": {}}
        result = _build_iot_response(command)
        assert "ligando" in result
        assert "luz_sala" in result

    def test_turn_off_response(self):
        """Builds correct Portuguese response for turn_off."""
        command = {"device_id": "ventilador_quarto", "action": "turn_off", "params": {}}
        result = _build_iot_response(command)
        assert "desligando" in result
        assert "ventilador_quarto" in result

    def test_set_brightness_response_includes_value(self):
        """Builds response for set_brightness including brightness value."""
        command = {"device_id": "luz_escritorio", "action": "set_brightness", "params": {"brightness": 75}}
        result = _build_iot_response(command)
        assert "brilho" in result.lower()
        assert "75" in result
        assert "luz_escritorio" in result

    def test_status_response(self):
        """Builds correct Portuguese response for status."""
        command = {"device_id": "lampada_cozinha", "action": "status", "params": {}}
        result = _build_iot_response(command)
        assert "status" in result.lower()
        assert "lampada_cozinha" in result


class TestHandleIotCommandNode:
    """Tests for the handle_iot_command_node LangGraph node function."""

    def _make_state(self, messages=None, **kwargs) -> AgentState:
        """Helper to create a valid AgentState."""
        return AgentState(
            messages=messages or [],
            intent="iot_command",
            context=kwargs.get("context", {}),
            user_id="test-user",
            conversation_id="test-conv",
            response=None,
        )

    @pytest.mark.asyncio
    async def test_empty_messages_returns_extraction_error(self):
        """When no messages exist, returns extraction error."""
        state = self._make_state(messages=[])
        result = await handle_iot_command_node(state)
        assert result["response"] == IOT_ERROR_EXTRACTION

    @pytest.mark.asyncio
    async def test_empty_message_content_returns_extraction_error(self):
        """When latest message has empty content, returns extraction error."""
        state = self._make_state(messages=[{"role": "user", "content": ""}])
        result = await handle_iot_command_node(state)
        assert result["response"] == IOT_ERROR_EXTRACTION

    @pytest.mark.asyncio
    async def test_whitespace_only_message_returns_extraction_error(self):
        """When latest message has only whitespace, returns extraction error."""
        state = self._make_state(messages=[{"role": "user", "content": "   "}])
        result = await handle_iot_command_node(state)
        assert result["response"] == IOT_ERROR_EXTRACTION

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_successful_turn_on_extraction(self, mock_chat_class):
        """Successful extraction of a turn_on command."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": "luz_sala", "action": "turn_on", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Liga a luz da sala"}])
        result = await handle_iot_command_node(state)

        assert "ligando" in result["response"]
        assert "luz_sala" in result["response"]
        assert result["context"]["last_iot_command"] == {
            "device_id": "luz_sala",
            "action": "turn_on",
            "params": {},
        }

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_successful_turn_off_extraction(self, mock_chat_class):
        """Successful extraction of a turn_off command."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": "ventilador_quarto", "action": "turn_off", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Desliga o ventilador do quarto"}])
        result = await handle_iot_command_node(state)

        assert "desligando" in result["response"]
        assert "ventilador_quarto" in result["response"]

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_successful_set_brightness_extraction(self, mock_chat_class):
        """Successful extraction of a set_brightness command with params."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": "luz_escritorio", "action": "set_brightness", "params": {"brightness": 50}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Coloca a luz do escritório em 50%"}])
        result = await handle_iot_command_node(state)

        assert "brilho" in result["response"].lower()
        assert "50" in result["response"]
        assert result["context"]["last_iot_command"]["params"]["brightness"] == 50

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_successful_status_extraction(self, mock_chat_class):
        """Successful extraction of a status command."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": "lampada_cozinha", "action": "status", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Qual o status da lâmpada da cozinha?"}])
        result = await handle_iot_command_node(state)

        assert "status" in result["response"].lower()
        assert "lampada_cozinha" in result["response"]

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_llm_returns_null_fields_error(self, mock_chat_class):
        """When LLM returns null device_id/action, returns extraction error."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": null, "action": null, "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "faz algo aí"}])
        result = await handle_iot_command_node(state)

        assert result["response"] == IOT_ERROR_EXTRACTION

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_llm_error_returns_extraction_error(self, mock_chat_class):
        """When LLM raises an exception, returns extraction error."""
        mock_llm = AsyncMock()
        mock_llm.ainvoke = AsyncMock(side_effect=Exception("API error"))
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Liga a luz"}])
        result = await handle_iot_command_node(state)

        assert result["response"] == IOT_ERROR_EXTRACTION

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_llm_returns_invalid_json_error(self, mock_chat_class):
        """When LLM returns non-JSON text, returns extraction error."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = "I don't understand what device you mean"
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "bla bla bla"}])
        result = await handle_iot_command_node(state)

        assert result["response"] == IOT_ERROR_EXTRACTION

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_stores_command_in_context(self, mock_chat_class):
        """Successful command is stored in state context for later MQTT dispatch."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": "luz_sala", "action": "turn_on", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Liga a luz da sala"}])
        result = await handle_iot_command_node(state)

        assert "last_iot_command" in result["context"]
        cmd = result["context"]["last_iot_command"]
        assert cmd["device_id"] == "luz_sala"
        assert cmd["action"] == "turn_on"
        assert cmd["params"] == {}

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_response_is_in_portuguese(self, mock_chat_class):
        """All response messages are in Portuguese."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": "luz_sala", "action": "turn_on", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(messages=[{"role": "user", "content": "Liga a luz"}])
        result = await handle_iot_command_node(state)

        # Should contain Portuguese words
        assert "Pronto" in result["response"]

    @pytest.mark.asyncio
    @patch("app.core.agent.ChatOpenAI")
    async def test_uses_latest_message_for_extraction(self, mock_chat_class):
        """The node uses the latest message for command extraction."""
        mock_llm = AsyncMock()
        mock_response = MagicMock()
        mock_response.content = '{"device_id": "ventilador_quarto", "action": "turn_off", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_response)
        mock_chat_class.return_value = mock_llm

        state = self._make_state(
            messages=[
                {"role": "user", "content": "Liga a luz"},
                {"role": "assistant", "content": "Feito!"},
                {"role": "user", "content": "Desliga o ventilador do quarto"},
            ]
        )
        result = await handle_iot_command_node(state)

        # Verify the LLM was called with the latest message
        call_args = mock_llm.ainvoke.call_args[0][0]
        assert call_args[1].content == "Desliga o ventilador do quarto"
