"""Bug Condition Exploration Test - Alexa Fast Path Missing Context and Personality.

**Validates: Requirements 1.1, 1.2, 1.3, 1.4, 1.5, 1.6**

This test is EXPECTED TO FAIL on unfixed code.
Failure confirms the bug exists in the Alexa fast path:
- No conversation history loaded from Redis
- No personality mode detection (always "nerd")
- No person identification even when person_name is available
- max_tokens=150 (too restrictive for personality expression)
- No message storage in Redis/PostgreSQL after interaction

Property 1: Bug Condition - Alexa Fast Path Missing Context and Personality

For any IntentRequest with a non-empty message processed by the Alexa endpoint
(where isBugCondition returns true), the function SHALL:
  (a) Load conversation history from Redis and include it as context in the LLM call
  (b) Detect personality mode appropriately (nerd/scientist/mixed) based on message content
  (c) Attempt person identification when person_name/personId is available
  (d) Use max_tokens >= 250
  (e) Store user message and assistant response in Redis and PostgreSQL after generation
"""

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch, call

import pytest
from hypothesis import given, settings as hypothesis_settings, assume, HealthCheck
from hypothesis import strategies as st

from app.api.schemas.alexa import AlexaConversationRequest, AlexaConversationResponse


# ============================================================
# STRATEGIES - Generate IntentRequests under bug condition
# ============================================================

# Messages that should trigger "scientist" mode
SCIENTIST_MESSAGES = st.sampled_from([
    "me explica como funciona a inflação",
    "como funciona a fotossíntese",
    "por que o céu é azul",
    "o que é inteligência artificial",
    "me explica a teoria da relatividade",
    "como funciona o sistema imunológico",
    "por que as plantas são verdes",
    "o que são buracos negros",
])

# Messages that should trigger "nerd" mode
NERD_MESSAGES = st.sampled_from([
    "me fala sobre Python",
    "indica um filme bom pra hoje",
    "o que acha de Star Wars",
    "me recomenda uma série",
    "qual teu anime favorito",
    "Flamengo vai ganhar hoje?",
])

# Any non-empty message for general tests
GENERAL_MESSAGES = st.sampled_from([
    "me fala sobre Python",
    "me conta mais sobre isso",
    "me explica como funciona a inflação",
    "indica um filme bom",
    "como funciona a fotossíntese",
    "o que é machine learning",
    "tô entediado, me ajuda",
    "qual tua opinião sobre isso",
])

# Person names for identification tests
PERSON_NAMES = st.sampled_from(["Hugo", "Maria", "João", "Ana", "Pedro"])


def _mock_alexa_owner():
    """Return a mock authenticated owner user for Alexa endpoint tests."""
    owner = MagicMock()
    owner.id = "alexa-lambda"
    owner.role = "owner"
    return owner


def build_intent_request(
    message: str,
    person_name: str | None = None,
    session_id: str = "test-session-123",
) -> AlexaConversationRequest:
    """Build an IntentRequest that satisfies the bug condition."""
    return AlexaConversationRequest(
        type="IntentRequest",
        user_id="alexa-lambda",
        message=message,
        session_id=session_id,
        locale="pt-BR",
        person_name=person_name,
    )


# ============================================================
# PROPERTY TEST: (a) Conversation history is loaded from Redis
# ============================================================

class TestBugConditionContextLoading:
    """Test that the fast path loads conversation history from Redis."""

    @pytest.mark.asyncio
    @hypothesis_settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(message=GENERAL_MESSAGES)
    async def test_redis_context_loaded_for_intent_request(self, message):
        """For any IntentRequest with a non-empty message, Redis conversation
        history MUST be loaded and included in the LLM call.

        **Validates: Requirements 1.1, 1.2**
        """
        request = build_intent_request(message=message, session_id="session-abc")

        # Mock Redis to return existing conversation history
        existing_history = json.dumps([
            {"role": "user", "content": "me fala sobre Python"},
            {"role": "assistant", "content": "Python é uma linguagem incrível!"},
        ])

        mock_redis = AsyncMock()
        mock_redis.hget.return_value = existing_history
        mock_redis.close = AsyncMock()

        # Mock LLM to capture the messages sent to it
        mock_llm_response = MagicMock()
        mock_llm_response.content = "Resposta da Hermione sobre o tema."

        captured_messages = []

        async def capture_invoke(messages):
            captured_messages.extend(messages)
            return mock_llm_response

        mock_llm_instance = MagicMock()
        mock_llm_instance.ainvoke = AsyncMock(side_effect=capture_invoke)

        mock_db = AsyncMock()

        with patch("app.api.alexa.validate_alexa_request", new_callable=AsyncMock, return_value=_mock_alexa_owner()), \
             patch("app.api.alexa.is_mock_mode", return_value=False), \
             patch("app.api.alexa.get_alexa_llm", return_value=mock_llm_instance), \
             patch("app.core.context._get_redis", return_value=mock_redis):

            from app.api.alexa import alexa_conversation
            response = await alexa_conversation(request=request, db=mock_db)

        # ASSERT: Redis was queried for session history
        # The bug condition: Redis is NEVER queried in the fast path
        assert mock_redis.hget.called, (
            "Redis hget was never called - conversation history not loaded from Redis"
        )

        # ASSERT: History messages are included in the LLM call
        # The bug condition: only SystemMessage + HumanMessage(current) are sent
        assert len(captured_messages) > 2, (
            f"Expected >2 messages in LLM call (system + history + current), "
            f"got {len(captured_messages)} - no conversation history included"
        )


# ============================================================
# PROPERTY TEST: (b) Personality mode detected based on content
# ============================================================

class TestBugConditionModeDetection:
    """Test that mode is detected based on message content, not hardcoded."""

    @pytest.mark.asyncio
    @hypothesis_settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(message=SCIENTIST_MESSAGES)
    async def test_scientist_mode_detected_for_technical_messages(self, message):
        """For messages about science/technical topics, mode MUST be detected
        as 'scientist' (not hardcoded 'nerd').

        **Validates: Requirements 1.3**
        """
        request = build_intent_request(message=message)

        mock_llm_response = MagicMock()
        mock_llm_response.content = "Resposta no modo cientista sobre o tema."

        captured_system_prompt = []

        async def capture_invoke(messages):
            for msg in messages:
                if hasattr(msg, 'content') and hasattr(msg, 'type'):
                    if msg.type == "system":
                        captured_system_prompt.append(msg.content)
            return mock_llm_response

        mock_llm_instance = MagicMock()
        mock_llm_instance.ainvoke = AsyncMock(side_effect=capture_invoke)

        mock_redis = AsyncMock()
        mock_redis.hget.return_value = None
        mock_redis.close = AsyncMock()

        mock_db = AsyncMock()

        with patch("app.api.alexa.validate_alexa_request", new_callable=AsyncMock, return_value=_mock_alexa_owner()), \
             patch("app.api.alexa.is_mock_mode", return_value=False), \
             patch("app.api.alexa.get_alexa_llm", return_value=mock_llm_instance), \
             patch("app.core.context._get_redis", return_value=mock_redis):

            from app.api.alexa import alexa_conversation
            response = await alexa_conversation(request=request, db=mock_db)

        # ASSERT: System prompt should contain PERSONALITY_SCIENTIST for technical messages
        # The bug condition: system prompt ALWAYS uses PERSONALITY_NERD
        assert len(captured_system_prompt) > 0, "No system prompt captured"

        from app.core.personality import PERSONALITY_SCIENTIST
        system_text = captured_system_prompt[0]

        # For technical/science messages, the mode should be "scientist", not "nerd"
        assert PERSONALITY_SCIENTIST in system_text or "A Cientista" in system_text, (
            f"Message '{message}' should trigger scientist mode, "
            f"but system prompt uses nerd mode (always hardcoded). "
            f"Bug confirmed: no mode detection in fast path."
        )


# ============================================================
# PROPERTY TEST: (c) Person identification when person_name is available
# ============================================================

class TestBugConditionPersonIdentification:
    """Test that person is identified when person_name is provided."""

    @pytest.mark.asyncio
    @hypothesis_settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(
        message=GENERAL_MESSAGES,
        person_name=PERSON_NAMES,
    )
    async def test_person_identified_when_name_provided(self, message, person_name):
        """When person_name is available in the request, the system MUST attempt
        to identify the person and build a dynamic prompt with their data.

        **Validates: Requirements 1.4**
        """
        request = build_intent_request(message=message, person_name=person_name)

        mock_llm_response = MagicMock()
        mock_llm_response.content = f"Olá {person_name}! Resposta personalizada."

        captured_system_prompt = []

        async def capture_invoke(messages):
            for msg in messages:
                if hasattr(msg, 'content') and hasattr(msg, 'type'):
                    if msg.type == "system":
                        captured_system_prompt.append(msg.content)
            return mock_llm_response

        mock_llm_instance = MagicMock()
        mock_llm_instance.ainvoke = AsyncMock(side_effect=capture_invoke)

        mock_redis = AsyncMock()
        mock_redis.hget.return_value = None
        mock_redis.close = AsyncMock()

        # Create a mock Person object with the person_name
        mock_person = MagicMock()
        mock_person.name = person_name
        mock_person.personality_config = {}
        mock_person.preferences = {}
        mock_person.learned_facts = []

        # Mock db.execute() to return the person when queried
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_person
        mock_db = AsyncMock()
        mock_db.execute = AsyncMock(return_value=mock_result)

        with patch("app.api.alexa.validate_alexa_request", new_callable=AsyncMock, return_value=_mock_alexa_owner()), \
             patch("app.api.alexa.is_mock_mode", return_value=False), \
             patch("app.api.alexa.get_alexa_llm", return_value=mock_llm_instance), \
             patch("app.core.context._get_redis", return_value=mock_redis):

            from app.api.alexa import alexa_conversation
            response = await alexa_conversation(request=request, db=mock_db)

        # ASSERT: The system prompt should contain the person's name (personalized)
        # The bug condition: person_name is completely ignored in the fast path
        assert len(captured_system_prompt) > 0, "No system prompt captured"

        system_text = captured_system_prompt[0]
        assert person_name in system_text, (
            f"Person name '{person_name}' was provided in the request but is NOT "
            f"included in the system prompt. Bug confirmed: person identification "
            f"is never attempted in the Alexa fast path."
        )


# ============================================================
# PROPERTY TEST: (d) max_tokens is at least 250
# ============================================================

class TestBugConditionMaxTokens:
    """Test that max_tokens is set to at least 250."""

    @pytest.mark.asyncio
    @hypothesis_settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(message=GENERAL_MESSAGES)
    async def test_max_tokens_at_least_250(self, message):
        """max_tokens MUST be set to at least 250 to allow adequate personality expression.

        **Validates: Requirements 1.5**
        """
        request = build_intent_request(message=message)

        captured_max_tokens = []

        mock_llm_response = MagicMock()
        mock_llm_response.content = "Resposta da Hermione."

        mock_llm_instance = MagicMock()
        mock_llm_instance.ainvoke = AsyncMock(return_value=mock_llm_response)

        def capture_chat_openai(**kwargs):
            captured_max_tokens.append(kwargs.get("max_tokens"))
            return mock_llm_instance

        mock_redis = AsyncMock()
        mock_redis.hget.return_value = None
        mock_redis.close = AsyncMock()

        mock_db = AsyncMock()

        with patch("app.api.alexa.validate_alexa_request", new_callable=AsyncMock, return_value=_mock_alexa_owner()), \
             patch("app.api.alexa.is_mock_mode", return_value=False), \
             patch("app.api.alexa.get_alexa_llm", side_effect=capture_chat_openai), \
             patch("app.core.context._get_redis", return_value=mock_redis):

            from app.api.alexa import alexa_conversation
            response = await alexa_conversation(request=request, db=mock_db)

        # ASSERT: max_tokens should be >= 250
        # The bug condition: max_tokens is 150
        assert len(captured_max_tokens) > 0, "ChatOpenAI was not called"
        assert captured_max_tokens[0] >= 250, (
            f"max_tokens is {captured_max_tokens[0]}, expected >= 250. "
            f"Bug confirmed: max_tokens=150 is too restrictive for personality expression."
        )


# ============================================================
# PROPERTY TEST: (e) Messages stored in Redis and PostgreSQL
# ============================================================

class TestBugConditionMessageStorage:
    """Test that messages are stored after interaction."""

    @pytest.mark.asyncio
    @hypothesis_settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @given(message=GENERAL_MESSAGES)
    async def test_messages_stored_in_redis_after_response(self, message):
        """After generating a response, user message and assistant response
        MUST be stored in Redis session.

        **Validates: Requirements 1.6**
        """
        request = build_intent_request(message=message, session_id="session-store-test")

        mock_llm_response = MagicMock()
        mock_llm_response.content = "Resposta da Hermione sobre o assunto."

        mock_llm_instance = MagicMock()
        mock_llm_instance.ainvoke = AsyncMock(return_value=mock_llm_response)

        mock_redis = AsyncMock()
        mock_redis.hget.return_value = None
        mock_redis.hset = AsyncMock()
        mock_redis.expire = AsyncMock()
        mock_redis.close = AsyncMock()

        mock_db = AsyncMock()

        with patch("app.api.alexa.validate_alexa_request", new_callable=AsyncMock, return_value=_mock_alexa_owner()), \
             patch("app.api.alexa.is_mock_mode", return_value=False), \
             patch("app.api.alexa.get_alexa_llm", return_value=mock_llm_instance), \
             patch("app.core.context._get_redis", return_value=mock_redis), \
             patch("app.core.context._persist_messages_to_db", new_callable=AsyncMock):

            from app.api.alexa import alexa_conversation
            response = await alexa_conversation(request=request, db=mock_db)

            # Allow fire-and-forget tasks to execute
            await asyncio.sleep(0.1)

        # ASSERT: Redis hset was called to store messages after interaction
        # The bug condition: no messages are ever stored in Redis
        assert mock_redis.hset.called, (
            f"Redis hset was never called after generating response for message '{message}'. "
            f"Bug confirmed: no messages are stored in Redis after Alexa interaction."
        )
