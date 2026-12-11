"""Unit tests for context storage node."""

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.context import (
    MAX_SESSION_MESSAGES,
    REDIS_SESSION_TTL,
    _build_session_key,
    _store_messages_in_redis,
    store_context_node,
)


class TestBuildSessionKey:
    """Tests for _build_session_key."""

    def test_builds_correct_key(self):
        key = _build_session_key("user123", "conv456")
        assert key == "session:user123:conv456"

    def test_handles_uuid_format(self):
        user_id = str(uuid.uuid4())
        conv_id = str(uuid.uuid4())
        key = _build_session_key(user_id, conv_id)
        assert key == f"session:{user_id}:{conv_id}"


class TestStoreMessagesInRedis:
    """Tests for _store_messages_in_redis."""

    @pytest.mark.asyncio
    async def test_stores_new_messages_when_no_existing(self):
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = None

        user_msg = {"role": "user", "content": "Hello"}
        assistant_msg = {"role": "assistant", "content": "Hi there"}

        await _store_messages_in_redis(redis_mock, "session:u:c", user_msg, assistant_msg)

        # Verify hset was called with the messages
        redis_mock.hset.assert_called_once()
        call_kwargs = redis_mock.hset.call_args
        mapping = call_kwargs.kwargs.get("mapping") or call_kwargs[1].get("mapping")
        stored_messages = json.loads(mapping["messages"])
        assert len(stored_messages) == 2
        assert stored_messages[0] == user_msg
        assert stored_messages[1] == assistant_msg

        # Verify TTL was set
        redis_mock.expire.assert_called_once_with("session:u:c", REDIS_SESSION_TTL)

    @pytest.mark.asyncio
    async def test_appends_to_existing_messages(self):
        existing = [
            {"role": "user", "content": "Old message"},
            {"role": "assistant", "content": "Old reply"},
        ]
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = json.dumps(existing)

        user_msg = {"role": "user", "content": "New message"}
        assistant_msg = {"role": "assistant", "content": "New reply"}

        await _store_messages_in_redis(redis_mock, "session:u:c", user_msg, assistant_msg)

        call_kwargs = redis_mock.hset.call_args
        mapping = call_kwargs.kwargs.get("mapping") or call_kwargs[1].get("mapping")
        stored_messages = json.loads(mapping["messages"])
        assert len(stored_messages) == 4
        assert stored_messages[2] == user_msg
        assert stored_messages[3] == assistant_msg

    @pytest.mark.asyncio
    async def test_trims_to_max_messages(self):
        # Create 10 existing messages (the max)
        existing = [
            {"role": "user" if i % 2 == 0 else "assistant", "content": f"msg {i}"}
            for i in range(MAX_SESSION_MESSAGES)
        ]
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = json.dumps(existing)

        user_msg = {"role": "user", "content": "Newest"}
        assistant_msg = {"role": "assistant", "content": "Reply"}

        await _store_messages_in_redis(redis_mock, "session:u:c", user_msg, assistant_msg)

        call_kwargs = redis_mock.hset.call_args
        mapping = call_kwargs.kwargs.get("mapping") or call_kwargs[1].get("mapping")
        stored_messages = json.loads(mapping["messages"])
        # Should keep only the last MAX_SESSION_MESSAGES
        assert len(stored_messages) == MAX_SESSION_MESSAGES
        # Last two should be the new messages
        assert stored_messages[-2] == user_msg
        assert stored_messages[-1] == assistant_msg

    @pytest.mark.asyncio
    async def test_sets_last_activity_timestamp(self):
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = None

        await _store_messages_in_redis(
            redis_mock, "session:u:c",
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello"},
        )

        call_kwargs = redis_mock.hset.call_args
        mapping = call_kwargs.kwargs.get("mapping") or call_kwargs[1].get("mapping")
        assert "last_activity" in mapping
        # Should be a numeric timestamp string
        int(mapping["last_activity"])  # Should not raise


class TestStoreContextNode:
    """Tests for store_context_node."""

    @pytest.mark.asyncio
    @patch("app.core.context._persist_messages_to_db")
    @patch("app.core.context._get_redis")
    async def test_stores_user_and_assistant_messages(self, mock_get_redis, mock_persist_db):
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = None
        mock_get_redis.return_value = redis_mock
        mock_persist_db.return_value = None

        state = {
            "messages": [{"role": "user", "content": "Olá, Hermione!"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-123",
            "conversation_id": str(uuid.uuid4()),
            "response": "Olá! Como posso te ajudar?",
        }

        result = await store_context_node(state)

        # Redis should have been called
        redis_mock.hset.assert_called_once()
        redis_mock.expire.assert_called_once()

        # DB should have been called
        mock_persist_db.assert_called_once_with(
            state["conversation_id"],
            "Olá, Hermione!",
            "Olá! Como posso te ajudar?",
            user_id="user-123",
            intent="conversation",
            personality_mode=None,
        )

        # State should be returned unchanged
        assert result == state

    @pytest.mark.asyncio
    @patch("app.core.context._persist_messages_to_db")
    @patch("app.core.context._get_redis")
    async def test_skips_when_missing_user_id(self, mock_get_redis, mock_persist_db):
        state = {
            "messages": [{"role": "user", "content": "Hello"}],
            "intent": "conversation",
            "context": {},
            "user_id": "",
            "conversation_id": "conv-123",
            "response": "Hi",
        }

        result = await store_context_node(state)

        mock_get_redis.assert_not_called()
        mock_persist_db.assert_not_called()
        assert result == state

    @pytest.mark.asyncio
    @patch("app.core.context._persist_messages_to_db")
    @patch("app.core.context._get_redis")
    async def test_skips_when_missing_conversation_id(self, mock_get_redis, mock_persist_db):
        state = {
            "messages": [{"role": "user", "content": "Hello"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-123",
            "conversation_id": "",
            "response": "Hi",
        }

        result = await store_context_node(state)

        mock_get_redis.assert_not_called()
        mock_persist_db.assert_not_called()
        assert result == state

    @pytest.mark.asyncio
    @patch("app.core.context._persist_messages_to_db")
    @patch("app.core.context._get_redis")
    async def test_handles_redis_error_gracefully(self, mock_get_redis, mock_persist_db):
        mock_get_redis.side_effect = Exception("Redis connection failed")
        mock_persist_db.return_value = None

        state = {
            "messages": [{"role": "user", "content": "Hello"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-123",
            "conversation_id": str(uuid.uuid4()),
            "response": "Hi there!",
        }

        # Should not raise
        result = await store_context_node(state)

        # DB should still be attempted
        mock_persist_db.assert_called_once()
        assert result == state

    @pytest.mark.asyncio
    @patch("app.core.context._persist_messages_to_db")
    @patch("app.core.context._get_redis")
    async def test_handles_db_error_gracefully(self, mock_get_redis, mock_persist_db):
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = None
        mock_get_redis.return_value = redis_mock
        mock_persist_db.side_effect = Exception("DB connection failed")

        state = {
            "messages": [{"role": "user", "content": "Hello"}],
            "intent": "conversation",
            "context": {},
            "user_id": "user-123",
            "conversation_id": str(uuid.uuid4()),
            "response": "Hi there!",
        }

        # Should not raise
        result = await store_context_node(state)

        # Redis should still have been called
        redis_mock.hset.assert_called_once()
        assert result == state

    @pytest.mark.asyncio
    @patch("app.core.context._persist_messages_to_db")
    @patch("app.core.context._get_redis")
    async def test_uses_correct_redis_session_key(self, mock_get_redis, mock_persist_db):
        redis_mock = AsyncMock()
        redis_mock.hget.return_value = None
        mock_get_redis.return_value = redis_mock
        mock_persist_db.return_value = None

        user_id = "abc-def"
        conv_id = "ghi-jkl"
        state = {
            "messages": [{"role": "user", "content": "Test"}],
            "intent": "conversation",
            "context": {},
            "user_id": user_id,
            "conversation_id": conv_id,
            "response": "Response",
        }

        await store_context_node(state)

        # Verify Redis was queried with the correct key
        expected_key = f"session:{user_id}:{conv_id}"
        redis_mock.hget.assert_called_with(expected_key, "messages")
        redis_mock.expire.assert_called_with(expected_key, REDIS_SESSION_TTL)
