"""Unit tests for the WebSocket conversation endpoint."""

from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.conversation import router
from app.core.agent import AgentResponse
from app.core.auth import TokenPayload

# Create a minimal app for testing
app = FastAPI()
app.include_router(router, prefix="/conversation")


class TestWebSocketAuthentication:
    """Tests for WebSocket JWT authentication."""

    def test_valid_token_in_query_param_connects(self):
        """WebSocket connects when a valid JWT is passed as query param."""
        fake_payload = TokenPayload(
            user_id="user-123",
            email="test@example.com",
            exp="2099-01-01T00:00:00+00:00",
        )
        fake_response = AgentResponse(
            content="Olá!",
            conversation_id="conv-abc",
            intent="conversation",
        )

        with patch("app.api.conversation.verify_token", return_value=fake_payload):
            with patch("app.api.conversation.process_message", new_callable=AsyncMock, return_value=fake_response):
                client = TestClient(app)
                with client.websocket_connect("/conversation/ws?token=valid.jwt.token") as ws:
                    ws.send_text("Olá Hermione")
                    response = ws.receive_json()
                    assert response["content"] == "Olá!"
                    assert response["conversation_id"] == "conv-abc"
                    assert response["intent"] == "conversation"

    def test_invalid_token_in_query_param_closes_1008(self):
        """WebSocket closes with 1008 when an invalid JWT is passed."""
        from starlette.websockets import WebSocketDisconnect

        with patch("app.api.conversation.verify_token", side_effect=Exception("Invalid")):
            client = TestClient(app)
            with pytest.raises(WebSocketDisconnect) as exc_info:
                with client.websocket_connect("/conversation/ws?token=bad.token"):
                    pass
            assert exc_info.value.code == 1008

    def test_no_token_expects_first_message_as_token(self):
        """When no query param token, first message is treated as token."""
        fake_payload = TokenPayload(
            user_id="user-456",
            email="user@example.com",
            exp="2099-01-01T00:00:00+00:00",
        )
        fake_response = AgentResponse(
            content="Resposta",
            conversation_id="conv-xyz",
            intent="conversation",
        )

        with patch("app.api.conversation.verify_token", return_value=fake_payload):
            with patch("app.api.conversation.process_message", new_callable=AsyncMock, return_value=fake_response):
                client = TestClient(app)
                with client.websocket_connect("/conversation/ws") as ws:
                    # First message is the token
                    ws.send_text("valid.jwt.token")
                    # Second message is the actual conversation
                    ws.send_text("Como vai?")
                    response = ws.receive_json()
                    assert response["content"] == "Resposta"
                    assert response["conversation_id"] == "conv-xyz"

    def test_no_token_invalid_first_message_closes_1008(self):
        """When no query param and first message is invalid token, closes 1008."""
        from starlette.websockets import WebSocketDisconnect

        with patch("app.api.conversation.verify_token", side_effect=Exception("Bad token")):
            client = TestClient(app)
            with pytest.raises(WebSocketDisconnect) as exc_info:
                with client.websocket_connect("/conversation/ws") as ws:
                    ws.send_text("not.a.valid.token")
                    # Try to receive — should get disconnect
                    ws.receive_json()
            assert exc_info.value.code == 1008


class TestWebSocketMessageLoop:
    """Tests for WebSocket message processing loop."""

    def test_multiple_messages_use_same_conversation_id(self):
        """Conversation ID persists across multiple messages in one session."""
        fake_payload = TokenPayload(
            user_id="user-789",
            email="multi@example.com",
            exp="2099-01-01T00:00:00+00:00",
        )

        call_count = 0

        async def mock_process(message, user_id, conversation_id):
            nonlocal call_count
            call_count += 1
            return AgentResponse(
                content=f"Response {call_count}",
                conversation_id="persistent-conv-id",
                intent="conversation",
            )

        with patch("app.api.conversation.verify_token", return_value=fake_payload):
            with patch("app.api.conversation.process_message", side_effect=mock_process):
                client = TestClient(app)
                with client.websocket_connect("/conversation/ws?token=valid") as ws:
                    # First message
                    ws.send_text("Primeira mensagem")
                    r1 = ws.receive_json()
                    assert r1["conversation_id"] == "persistent-conv-id"

                    # Second message
                    ws.send_text("Segunda mensagem")
                    r2 = ws.receive_json()
                    assert r2["conversation_id"] == "persistent-conv-id"

    def test_empty_messages_are_ignored(self):
        """Empty or whitespace-only messages don't trigger processing."""
        fake_payload = TokenPayload(
            user_id="user-empty",
            email="empty@example.com",
            exp="2099-01-01T00:00:00+00:00",
        )
        fake_response = AgentResponse(
            content="Real response",
            conversation_id="conv-id",
            intent="conversation",
        )

        with patch("app.api.conversation.verify_token", return_value=fake_payload):
            with patch("app.api.conversation.process_message", new_callable=AsyncMock, return_value=fake_response) as mock_proc:
                client = TestClient(app)
                with client.websocket_connect("/conversation/ws?token=valid") as ws:
                    # Send empty message — should be ignored
                    ws.send_text("   ")
                    # Send real message
                    ws.send_text("Hello")
                    response = ws.receive_json()
                    assert response["content"] == "Real response"
                    # process_message should only be called once (for non-empty msg)
                    mock_proc.assert_called_once()

    def test_response_json_structure(self):
        """Response JSON has content, conversation_id, and intent fields."""
        fake_payload = TokenPayload(
            user_id="user-json",
            email="json@example.com",
            exp="2099-01-01T00:00:00+00:00",
        )
        fake_response = AgentResponse(
            content="Structured response",
            conversation_id="conv-struct",
            intent="iot_command",
        )

        with patch("app.api.conversation.verify_token", return_value=fake_payload):
            with patch("app.api.conversation.process_message", new_callable=AsyncMock, return_value=fake_response):
                client = TestClient(app)
                with client.websocket_connect("/conversation/ws?token=valid") as ws:
                    ws.send_text("Liga a luz")
                    response = ws.receive_json()
                    # Verify all expected keys exist
                    assert "content" in response
                    assert "conversation_id" in response
                    assert "intent" in response
                    assert response["intent"] == "iot_command"
