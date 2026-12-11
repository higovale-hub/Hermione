"""Property-based preservation tests for Alexa endpoint non-buggy paths.

These tests capture existing behavior of the Alexa endpoint for all request types
where isBugCondition returns False (LaunchRequest, SessionEndedRequest, IntentRequest
with empty message, mock mode, timeout scenarios, exception scenarios).

Written BEFORE implementing the fix to establish baseline behavior.
Tests MUST PASS on unfixed code — they verify preservation of existing behavior.

Library: Hypothesis
Minimum iterations: 100 per property
"""

import asyncio
import pytest
from hypothesis import given, settings, assume, HealthCheck
from hypothesis import strategies as st
from unittest.mock import patch, AsyncMock, MagicMock

from app.api.schemas.alexa import AlexaConversationRequest, AlexaConversationResponse


# ============================================================
# STRATEGIES
# ============================================================

# Person names that could appear in Alexa requests
PERSON_NAMES = st.one_of(
    st.none(),
    st.sampled_from(["Hugo", "Maria", "João", "Ana", "Pedro", "Luísa"]),
    st.text(
        alphabet=st.characters(whitelist_categories=("L",)),
        min_size=2,
        max_size=15,
    ),
)

# Session IDs
SESSION_IDS = st.one_of(
    st.just(""),
    st.text(
        alphabet=st.characters(whitelist_categories=("L", "Nd")),
        min_size=5,
        max_size=30,
    ),
)

# User IDs
USER_IDS = st.one_of(
    st.just(""),
    st.text(
        alphabet=st.characters(whitelist_categories=("L", "Nd")),
        min_size=3,
        max_size=20,
    ),
)

# Locales
LOCALES = st.sampled_from(["pt-BR", "en-US", "es-ES", "pt-PT"])

# Non-empty messages for IntentRequest with mock mode
NON_EMPTY_MESSAGES = st.text(
    alphabet=st.characters(whitelist_categories=("L", "Zs", "Nd", "Po")),
    min_size=1,
    max_size=100,
).filter(lambda s: s.strip() != "")

# Empty/null messages for IntentRequest empty-message path
EMPTY_MESSAGES = st.one_of(
    st.none(),
    st.just(""),
    st.just("   "),  # whitespace-only won't trigger empty path since it's truthy
)


# ============================================================
# HELPER: Create FastAPI TestClient request
# ============================================================

@pytest.fixture(autouse=True)
def _mock_alexa_owner_auth():
    """Authenticate Alexa requests as owner in preservation property tests."""
    owner = MagicMock()
    owner.id = "alexa-lambda"
    owner.role = "owner"
    with patch("app.api.alexa.validate_alexa_request", new_callable=AsyncMock, return_value=owner):
        yield


def _get_test_client():
    """Create a FastAPI TestClient for the Alexa router."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.api.alexa import router

    app = FastAPI()
    app.include_router(router, prefix="/api/v1/alexa")

    # Override DB dependency
    from app.models.database import get_db

    async def override_get_db():
        yield MagicMock()

    app.dependency_overrides[get_db] = override_get_db

    return TestClient(app)


# ============================================================
# PROPERTY 2.1: LaunchRequest Preservation
# For all LaunchRequest inputs (with/without person_name):
# response matches observed greeting pattern, should_end_session=false
# ============================================================


class TestPreservationLaunchRequest:
    """Property 2.1: LaunchRequest returns greeting with should_end_session=False.

    **Validates: Requirements 3.1**
    """

    @given(
        person_name=PERSON_NAMES,
        session_id=SESSION_IDS,
        user_id=USER_IDS,
        locale=LOCALES,
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_launch_request_without_person_name_returns_greeting(
        self, person_name, session_id, user_id, locale
    ):
        """LaunchRequest returns proper greeting with should_end_session=False.

        Without person_name: "Olá! Eu sou a Hermione. Como posso ajudar?"
        With person_name: "Olá, {person_name}! Eu sou a Hermione. Como posso ajudar?"

        **Validates: Requirements 3.1**
        """
        client = _get_test_client()

        payload = {
            "type": "LaunchRequest",
            "user_id": user_id,
            "session_id": session_id,
            "locale": locale,
        }
        if person_name is not None:
            payload["person_name"] = person_name

        response = client.post("/api/v1/alexa/conversation", json=payload)

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}. Body: {response.text}"
        )

        data = response.json()

        # should_end_session is always False for LaunchRequest
        assert data["should_end_session"] is False, (
            f"LaunchRequest must have should_end_session=False, got {data['should_end_session']}"
        )

        # Response text pattern check
        if person_name:
            expected = f"Olá, {person_name}! Eu sou a Hermione. Como posso ajudar?"
            assert data["response_text"] == expected, (
                f"Expected personalized greeting '{expected}', got '{data['response_text']}'"
            )
        else:
            expected = "Olá! Eu sou a Hermione. Como posso ajudar?"
            assert data["response_text"] == expected, (
                f"Expected default greeting '{expected}', got '{data['response_text']}'"
            )

        # Reprompt is set
        assert data["reprompt"] == "Pode falar, estou ouvindo.", (
            f"Expected reprompt 'Pode falar, estou ouvindo.', got '{data['reprompt']}'"
        )


# ============================================================
# PROPERTY 2.2: SessionEndedRequest Preservation
# For all SessionEndedRequest inputs: farewell with should_end_session=true
# ============================================================


class TestPreservationSessionEndedRequest:
    """Property 2.2: SessionEndedRequest returns farewell with should_end_session=True.

    **Validates: Requirements 3.2**
    """

    @given(
        person_name=PERSON_NAMES,
        session_id=SESSION_IDS,
        user_id=USER_IDS,
        locale=LOCALES,
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_session_ended_returns_farewell(
        self, person_name, session_id, user_id, locale
    ):
        """SessionEndedRequest always returns 'Até logo!' with should_end_session=True.

        **Validates: Requirements 3.2**
        """
        client = _get_test_client()

        payload = {
            "type": "SessionEndedRequest",
            "user_id": user_id,
            "session_id": session_id,
            "locale": locale,
        }
        if person_name is not None:
            payload["person_name"] = person_name

        response = client.post("/api/v1/alexa/conversation", json=payload)

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}. Body: {response.text}"
        )

        data = response.json()

        # should_end_session is always True for SessionEndedRequest
        assert data["should_end_session"] is True, (
            f"SessionEndedRequest must have should_end_session=True, got {data['should_end_session']}"
        )

        # Response text is always "Até logo!"
        assert data["response_text"] == "Até logo!", (
            f"Expected 'Até logo!', got '{data['response_text']}'"
        )


# ============================================================
# PROPERTY 2.3: IntentRequest with empty message Preservation
# For all IntentRequest inputs with empty/null message:
# response is "não entendi" pattern
# ============================================================


class TestPreservationEmptyMessage:
    """Property 2.3: IntentRequest with empty/null message returns 'não entendi' response.

    **Validates: Requirements 3.1**
    """

    @given(
        session_id=SESSION_IDS,
        user_id=USER_IDS,
        locale=LOCALES,
        person_name=PERSON_NAMES,
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_intent_request_empty_message_returns_nao_entendi(
        self, session_id, user_id, locale, person_name
    ):
        """IntentRequest with empty/null message returns 'Desculpe, não entendi. Pode repetir?'.

        **Validates: Requirements 3.1**
        """
        client = _get_test_client()

        # Test with null message (None serialized as missing or null)
        payload = {
            "type": "IntentRequest",
            "user_id": user_id,
            "session_id": session_id,
            "locale": locale,
            "message": None,
        }
        if person_name is not None:
            payload["person_name"] = person_name

        response = client.post("/api/v1/alexa/conversation", json=payload)

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}. Body: {response.text}"
        )

        data = response.json()

        assert data["response_text"] == "Desculpe, não entendi. Pode repetir?", (
            f"Expected 'Desculpe, não entendi. Pode repetir?', got '{data['response_text']}'"
        )
        assert data["should_end_session"] is False, (
            f"Empty message IntentRequest must have should_end_session=False"
        )
        assert data["reprompt"] == "O que gostaria de saber?", (
            f"Expected reprompt 'O que gostaria de saber?', got '{data['reprompt']}'"
        )

    @given(
        session_id=SESSION_IDS,
        user_id=USER_IDS,
        locale=LOCALES,
        person_name=PERSON_NAMES,
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_intent_request_empty_string_returns_nao_entendi(
        self, session_id, user_id, locale, person_name
    ):
        """IntentRequest with empty string message returns 'Desculpe, não entendi. Pode repetir?'.

        **Validates: Requirements 3.1**
        """
        client = _get_test_client()

        payload = {
            "type": "IntentRequest",
            "user_id": user_id,
            "session_id": session_id,
            "locale": locale,
            "message": "",
        }
        if person_name is not None:
            payload["person_name"] = person_name

        response = client.post("/api/v1/alexa/conversation", json=payload)

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}. Body: {response.text}"
        )

        data = response.json()

        assert data["response_text"] == "Desculpe, não entendi. Pode repetir?", (
            f"Expected 'Desculpe, não entendi. Pode repetir?', got '{data['response_text']}'"
        )
        assert data["should_end_session"] is False
        assert data["reprompt"] == "O que gostaria de saber?"


# ============================================================
# PROPERTY 2.4: Mock Mode Preservation
# For all requests in mock mode: mock_process_message is called,
# no real LLM invoked
# ============================================================


class TestPreservationMockMode:
    """Property 2.4: Mock mode uses mock_process_message without real LLM calls.

    **Validates: Requirements 3.6**
    """

    @given(
        message=NON_EMPTY_MESSAGES,
        session_id=SESSION_IDS,
        user_id=USER_IDS,
        locale=LOCALES,
        person_name=PERSON_NAMES,
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_mock_mode_uses_mock_process_message(
        self, message, session_id, user_id, locale, person_name
    ):
        """In mock mode, IntentRequest uses mock_process_message, never real LLM.

        **Validates: Requirements 3.6**
        """
        client = _get_test_client()

        payload = {
            "type": "IntentRequest",
            "user_id": user_id,
            "session_id": session_id,
            "locale": locale,
            "message": message,
        }
        if person_name is not None:
            payload["person_name"] = person_name

        # Patch mock mode to be active and track calls
        with patch("app.api.alexa.is_mock_mode", return_value=True) as mock_active, \
             patch("app.core.mock_llm.mock_process_message", return_value=("Mock response text", "nerd")) as mock_process:

            response = client.post("/api/v1/alexa/conversation", json=payload)

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}. Body: {response.text}"
        )

        data = response.json()

        # mock_process_message was called
        mock_process.assert_called_once_with(message)

        # Response uses mock text
        assert data["response_text"] == "Mock response text", (
            f"Expected mock response text, got '{data['response_text']}'"
        )
        assert data["should_end_session"] is False
        assert data["reprompt"] == "Posso ajudar com mais alguma coisa?"


# ============================================================
# PROPERTY 2.5: Timeout Preservation
# For all timeout scenarios (>6.5s): graceful timeout message returned
# ============================================================


class TestPreservationTimeout:
    """Property 2.5: LLM timeout (>6.5s) returns graceful timeout message.

    **Validates: Requirements 3.3**
    """

    @given(
        message=NON_EMPTY_MESSAGES,
        session_id=SESSION_IDS,
        user_id=USER_IDS,
        locale=LOCALES,
        person_name=PERSON_NAMES,
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_timeout_returns_graceful_message(
        self, message, session_id, user_id, locale, person_name
    ):
        """When LLM times out (>6.5s), returns graceful timeout message without crash.

        **Validates: Requirements 3.3**
        """
        client = _get_test_client()

        payload = {
            "type": "IntentRequest",
            "user_id": user_id,
            "session_id": session_id,
            "locale": locale,
            "message": message,
        }
        if person_name is not None:
            payload["person_name"] = person_name

        # Mock: mock mode inactive, LLM ainvoke raises TimeoutError
        with patch("app.api.alexa.is_mock_mode", return_value=False), \
             patch("app.api.alexa.get_alexa_llm") as mock_llm_class:

            mock_instance = MagicMock()
            mock_instance.ainvoke = AsyncMock(side_effect=asyncio.TimeoutError())
            mock_llm_class.return_value = mock_instance

            # Patch asyncio.wait_for to raise TimeoutError
            with patch("asyncio.wait_for", side_effect=asyncio.TimeoutError()):
                response = client.post("/api/v1/alexa/conversation", json=payload)

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}. Body: {response.text}"
        )

        data = response.json()

        # Graceful timeout message
        assert data["response_text"] == "Desculpe, estou demorando para responder. Tente novamente.", (
            f"Expected timeout message, got '{data['response_text']}'"
        )
        assert data["should_end_session"] is False
        assert data["reprompt"] == "Pode tentar de novo?"


# ============================================================
# PROPERTY 2.6: Exception Handling Preservation
# For all exception scenarios: generic error response returned
# ============================================================


class TestPreservationExceptionHandling:
    """Property 2.6: Exceptions during processing return generic error response.

    **Validates: Requirements 3.4**
    """

    @given(
        message=NON_EMPTY_MESSAGES,
        session_id=SESSION_IDS,
        user_id=USER_IDS,
        locale=LOCALES,
        person_name=PERSON_NAMES,
        error_msg=st.sampled_from([
            "Connection refused",
            "API key invalid",
            "Rate limit exceeded",
            "Internal server error",
            "Database connection failed",
            "Unexpected JSON format",
        ]),
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_exception_returns_generic_error(
        self, message, session_id, user_id, locale, person_name, error_msg
    ):
        """Any exception during processing returns generic error without internal details.

        **Validates: Requirements 3.4**
        """
        client = _get_test_client()

        payload = {
            "type": "IntentRequest",
            "user_id": user_id,
            "session_id": session_id,
            "locale": locale,
            "message": message,
        }
        if person_name is not None:
            payload["person_name"] = person_name

        # Mock: mock mode inactive, raise exception during LLM processing
        with patch("app.api.alexa.is_mock_mode", return_value=False), \
             patch("app.api.alexa.get_alexa_llm") as mock_llm_class:

            mock_instance = MagicMock()
            mock_instance.ainvoke = AsyncMock(side_effect=Exception(error_msg))
            mock_llm_class.return_value = mock_instance

            # Patch asyncio.wait_for to raise the exception
            with patch("asyncio.wait_for", side_effect=Exception(error_msg)):
                response = client.post("/api/v1/alexa/conversation", json=payload)

        assert response.status_code == 200, (
            f"Expected 200, got {response.status_code}. Body: {response.text}"
        )

        data = response.json()

        # Generic error response - no internal details exposed
        assert data["response_text"] == "Desculpe, ocorreu um erro. Tente novamente.", (
            f"Expected generic error message, got '{data['response_text']}'"
        )
        assert data["should_end_session"] is False
        assert data["reprompt"] == "Pode tentar de novo?"

        # CRITICAL: Internal error details MUST NOT be in the response
        assert error_msg not in data["response_text"], (
            f"Internal error details '{error_msg}' leaked in response text!"
        )
