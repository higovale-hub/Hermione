"""Unit tests for the conversation API endpoint (Task 8.1)."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api.conversation import MessageRequest, MessageResponse, send_message
from app.core.agent import AgentResponse


class TestSendMessageEndpoint:
    """Tests for POST /conversation/message."""

    @pytest.mark.asyncio
    async def test_returns_agent_response_with_intent(self):
        """Calling send_message returns content, conversation_id, and intent from Agent Core."""
        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_user.email = "user@test.com"

        expected_conv_id = str(uuid.uuid4())
        mock_agent_response = AgentResponse(
            content="Olá! Como posso te ajudar?",
            conversation_id=expected_conv_id,
            intent="conversation",
        )

        request = MessageRequest(content="Oi Hermione", conversation_id=None)

        with patch(
            "app.api.conversation.process_message",
            new_callable=AsyncMock,
            return_value=mock_agent_response,
        ) as mock_process:
            response = await send_message(request=request, current_user=mock_user)

        mock_process.assert_awaited_once_with(
            message="Oi Hermione",
            user_id=str(mock_user.id),
            conversation_id=None,
        )
        assert response.content == "Olá! Como posso te ajudar?"
        assert response.conversation_id == expected_conv_id
        assert response.intent == "conversation"

    @pytest.mark.asyncio
    async def test_passes_conversation_id_to_agent(self):
        """Existing conversation_id is forwarded to process_message."""
        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()

        existing_conv_id = str(uuid.uuid4())
        mock_agent_response = AgentResponse(
            content="Resposta da Hermione",
            conversation_id=existing_conv_id,
            intent="iot_command",
        )

        request = MessageRequest(
            content="Liga a luz da sala", conversation_id=existing_conv_id
        )

        with patch(
            "app.api.conversation.process_message",
            new_callable=AsyncMock,
            return_value=mock_agent_response,
        ) as mock_process:
            response = await send_message(request=request, current_user=mock_user)

        mock_process.assert_awaited_once_with(
            message="Liga a luz da sala",
            user_id=str(mock_user.id),
            conversation_id=existing_conv_id,
        )
        assert response.conversation_id == existing_conv_id
        assert response.intent == "iot_command"

    @pytest.mark.asyncio
    async def test_user_id_is_string(self):
        """User id is converted to string before passing to process_message."""
        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()

        mock_agent_response = AgentResponse(
            content="Test", conversation_id="conv-1", intent="conversation"
        )

        request = MessageRequest(content="Hello")

        with patch(
            "app.api.conversation.process_message",
            new_callable=AsyncMock,
            return_value=mock_agent_response,
        ) as mock_process:
            await send_message(request=request, current_user=mock_user)

        call_kwargs = mock_process.call_args.kwargs
        assert isinstance(call_kwargs["user_id"], str)
        assert call_kwargs["user_id"] == str(mock_user.id)

    @pytest.mark.asyncio
    async def test_response_matches_message_response_schema(self):
        """Response conforms to MessageResponse model (content, conversation_id, intent)."""
        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()

        mock_agent_response = AgentResponse(
            content="Pronto! Estou ligando o dispositivo luz_sala.",
            conversation_id="abc-123",
            intent="iot_command",
        )

        request = MessageRequest(content="Liga a luz")

        with patch(
            "app.api.conversation.process_message",
            new_callable=AsyncMock,
            return_value=mock_agent_response,
        ):
            response = await send_message(request=request, current_user=mock_user)

        # Verify response is a valid MessageResponse instance
        assert isinstance(response, MessageResponse)
        assert response.content == "Pronto! Estou ligando o dispositivo luz_sala."
        assert response.conversation_id == "abc-123"
        assert response.intent == "iot_command"
