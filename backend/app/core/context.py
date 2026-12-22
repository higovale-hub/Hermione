"""Context storage node - Redis session + PostgreSQL persistence."""

import json
import logging
import time
import uuid
from datetime import datetime, timezone

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.agent import AgentState
from app.models.conversation import Conversation
from app.models.database import async_session
from app.models.message import Message
from app.models.user import User

logger = logging.getLogger(__name__)

# Redis TTL for session data (1 hour)
REDIS_SESSION_TTL = 3600

# Maximum messages to keep in Redis session
MAX_SESSION_MESSAGES = 10


def _build_session_key(user_id: str, conversation_id: str) -> str:
    """Build the Redis session key."""
    return f"session:{user_id}:{conversation_id}"


async def _get_redis() -> aioredis.Redis:
    """Create a Redis connection."""
    return aioredis.from_url(settings.redis_url, decode_responses=True)


async def _store_messages_in_redis(
    redis: aioredis.Redis,
    session_key: str,
    user_message: dict,
    assistant_message: dict,
) -> None:
    """Store messages in Redis hash, keeping only the last 10.

    Redis hash structure:
      - messages: JSON array of last 10 messages
      - last_activity: Unix timestamp
    """
    # Get existing messages from Redis
    existing_raw = await redis.hget(session_key, "messages")
    if existing_raw:
        try:
            existing_messages = json.loads(existing_raw)
        except (json.JSONDecodeError, TypeError):
            existing_messages = []
    else:
        existing_messages = []

    # Append new messages
    existing_messages.append(user_message)
    existing_messages.append(assistant_message)

    # Keep only the last MAX_SESSION_MESSAGES
    trimmed_messages = existing_messages[-MAX_SESSION_MESSAGES:]

    # Update Redis hash fields
    await redis.hset(session_key, mapping={
        "messages": json.dumps(trimmed_messages, ensure_ascii=False),
        "last_activity": str(int(time.time())),
    })

    # Set TTL
    await redis.expire(session_key, REDIS_SESSION_TTL)


async def _persist_messages_to_db(
    conversation_id: str,
    user_content: str,
    assistant_content: str,
    user_id: str | None = None,
    intent: str | None = None,
    personality_mode: str | None = None,
) -> None:
    """Persist user + assistant message pair to PostgreSQL.

    Ensures the parent Conversation record exists (creating it if needed)
    before inserting Message rows so foreign key constraints are always satisfied.
    """
    async with async_session() as session:
        async with session.begin():
            conv_uuid = (
                uuid.UUID(conversation_id)
                if isinstance(conversation_id, str)
                else conversation_id
            )

            # Ensure parent Conversation exists before inserting Messages
            conv_result = await session.execute(
                select(Conversation).where(Conversation.id == conv_uuid)
            )
            conversation = conv_result.scalar_one_or_none()

            now = datetime.now(timezone.utc)
            if conversation is None:
                if not user_id:
                    logger.warning(
                        "Cannot create Conversation %s without user_id; skipping DB message persistence",
                        conversation_id,
                    )
                    return

                try:
                    user_uuid = (
                        uuid.UUID(user_id) if isinstance(user_id, str) else user_id
                    )
                except ValueError:
                    logger.warning(
                        "Non-UUID user_id '%s' for Conversation %s; skipping DB message persistence",
                        user_id,
                        conversation_id,
                    )
                    return

                # Verify user exists to avoid FK error
                user_result = await session.execute(
                    select(User.id).where(User.id == user_uuid)
                )
                if user_result.scalar_one_or_none() is None:
                    logger.warning(
                        "User %s not found in DB; skipping Conversation %s creation",
                        user_id,
                        conversation_id,
                    )
                    return

                title = (user_content or "Nova conversa").strip()[:100]
                conversation = Conversation(
                    id=conv_uuid,
                    user_id=user_uuid,
                    title=title,
                    last_personality_mode=personality_mode,
                )
                session.add(conversation)
                await session.flush()
            else:
                conversation.updated_at = now
                if personality_mode:
                    conversation.last_personality_mode = personality_mode

            user_msg = Message(
                id=uuid.uuid4(),
                conversation_id=conv_uuid,
                role="user",
                content=user_content,
            )
            assistant_msg = Message(
                id=uuid.uuid4(),
                conversation_id=conv_uuid,
                role="assistant",
                content=assistant_content,
                intent=intent,
                personality_mode=personality_mode,
            )

            session.add(user_msg)
            session.add(assistant_msg)


async def store_context_node(state: AgentState) -> AgentState:
    """LangGraph node that stores context in Redis and persists messages to PostgreSQL.

    1. Gets user_id and conversation_id from state
    2. Gets the latest user message and the generated response
    3. Stores both in Redis session hash (last 10 messages)
    4. Persists both to PostgreSQL Message table
    5. Sets Redis TTL to 3600 seconds
    6. If person_id is set, triggers Learning Engine asynchronously

    Errors are logged but do not crash the agent.
    """
    import asyncio
    from app.core.learning import run_learning_extraction

    user_id = state.get("user_id", "")
    conversation_id = state.get("conversation_id", "")
    messages = state.get("messages", [])
    response = state.get("response", "")

    if not user_id or not conversation_id:
        logger.warning("store_context_node: missing user_id or conversation_id, skipping storage")
        return state

    # Extract the latest user message content
    user_content = ""
    if messages:
        latest = messages[-1]
        if isinstance(latest, dict):
            user_content = latest.get("content", "")
        else:
            user_content = str(latest)

    if not user_content and not response:
        logger.warning("store_context_node: no user message or response to store")
        return state

    # Build message dicts for Redis
    user_message = {"role": "user", "content": user_content}
    assistant_message = {"role": "assistant", "content": response or ""}

    # Store in Redis
    try:
        redis = await _get_redis()
        try:
            session_key = _build_session_key(user_id, conversation_id)
            await _store_messages_in_redis(redis, session_key, user_message, assistant_message)
            logger.info(f"Stored messages in Redis: {session_key}")
        finally:
            await redis.close()
    except Exception as e:
        logger.error(f"Failed to store messages in Redis: {e}")

    # Persist to PostgreSQL
    try:
        await _persist_messages_to_db(
            conversation_id,
            user_content,
            response or "",
            user_id=user_id,
            intent=state.get("intent"),
            personality_mode=state.get("personality_mode"),
        )
        logger.info(f"Persisted messages to PostgreSQL for conversation: {conversation_id}")
    except Exception as e:
        logger.error(f"Failed to persist messages to PostgreSQL: {e}")

    # Trigger Learning Engine asynchronously (fire and forget)
    from app.core.continuous_learning import run_continuous_learning

    person_id = state.get("person_id")
    if person_id and user_content and response:
        asyncio.create_task(run_learning_extraction(
            person_id=person_id,
            user_message=user_content,
            assistant_response=response,
        ))

    if user_id and user_content and response:
        asyncio.create_task(
            run_continuous_learning(
                user_id=user_id,
                user_message=user_content,
                assistant_response=response,
                intent=state.get("intent"),
            )
        )

    return state
