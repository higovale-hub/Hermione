# -*- coding: utf-8 -*-
"""Alexa Gateway Router - handles Custom Skill and Smart Home requests."""

import asyncio
import json
import logging
import uuid
from typing import Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.devices import get_mqtt_manager
from app.api.schemas.alexa import (
    AlexaConversationRequest,
    AlexaConversationResponse,
    AlexaDiscoveryRequest,
    AlexaDiscoveryResponse,
    AlexaSmartHomeControlRequest,
    AlexaSmartHomeControlResponse,
    AlexaSmartHomeStateRequest,
)
from app.core.alexa_auth import validate_alexa_request
from app.core.alexa_mapper import (
    format_state_report,
    map_device_to_endpoint,
)
from app.core.llm_provider import get_alexa_llm, is_mock_mode
from app.core.personality import build_dynamic_prompt, build_default_prompt_with_mode
from app.models.database import get_db
from app.models.person import Person
from app.models.learned_fact import LearnedFact

logger = logging.getLogger(__name__)

router = APIRouter()

# Timeout for Agent Core processing (leaves buffer for Alexa 8s limit)
AGENT_TIMEOUT_SECONDS = 6.5

# Timeout for pre-loading operations (Redis, mode detection, person lookup)
PRELOAD_TIMEOUT_SECONDS = 2.0

# LLM fallback timeout for mode detection (when keyword heuristic has low confidence)
MODE_LLM_FALLBACK_TIMEOUT_SECONDS = 1.0

# Timeout for person identification operation (DB lookup + fact loading)
PERSON_IDENTIFICATION_TIMEOUT = 1.5

# Alexa-specific rules appended to any system prompt
ALEXA_RULES = """
--- REGRAS PARA ALEXA ---
- Responda SEMPRE em portugu\u00eas brasileiro (pt-BR)
- Respostas CURTAS (m\u00e1ximo 4-5 frases) \u2014 a pessoa est\u00e1 ouvindo, n\u00e3o lendo
- Sem emojis (Alexa n\u00e3o l\u00ea emojis)
- Sem markdown, sem formata\u00e7\u00e3o \u2014 apenas texto falado natural
- Termine com uma pergunta curta para manter a conversa
- NUNCA quebre personagem \u2014 voc\u00ea \u00c9 a Hermione
"""


# --------------------------------------------------------------------------
# Helper: Load conversation history from Redis
# --------------------------------------------------------------------------


async def _load_history_from_redis(user_id: str, session_id: str) -> list:
    """Load conversation history from Redis session.

    Returns list of message dicts (role/content) or empty list on failure/timeout.
    Uses the shared _get_redis() from context module for consistent Redis access.
    """
    from app.core.context import _get_redis

    if not user_id or not session_id:
        return []

    session_key = f"session:{user_id}:{session_id}"
    try:
        redis = await _get_redis()
        try:
            raw = await redis.hget(session_key, "messages")
            if raw:
                messages = json.loads(raw)
                return messages if isinstance(messages, list) else []
        finally:
            await redis.close()
    except Exception as e:
        logger.warning("Alexa: Failed to load history from Redis: %s", e)

    return []


# --------------------------------------------------------------------------
# Helper: Keyword-based personality mode detection
# --------------------------------------------------------------------------

# Keywords derived from MODE_SELECTOR_PROMPT in personality.py
_SCIENTIST_KEYWORDS = [
    "explica", "como funciona", "por que", "ci\u00eancia", "dados",
    "pesquisa", "estudo", "verdade", "fonte", "comprovado",
    "sa\u00fade", "doen\u00e7a", "rem\u00e9dio", "sintoma", "m\u00e9dico",
    "cient\u00edfico", "\u00e9 verdade que", "cientificamente",
    "pol\u00edtica", "economia", "investimento",
    "hist\u00f3ria", "o que \u00e9", "o que s\u00e3o",
]

_NERD_KEYWORDS = [
    "filme", "s\u00e9rie", "anime", "game", "jogo", "m\u00fasica",
    "flamengo", "meng\u00e3o", "futebol", "indica", "recomenda",
    "o que acha", "opini\u00e3o", "favorito", "melhor", "pior",
    "haha", "kkk", "zueira", "piada", "engra\u00e7ado",
    "marvel", "dc", "star wars", "harry potter",
    "netflix", "disney", "hbo", "entediado", "t\u00e9dio",
]

# Casual markers that combined with technical keywords trigger "mixed" mode
_CASUAL_MARKERS = [
    "de forma divertida", "traduz isso pra leigo", "de um jeito simples",
    "tipo assim", "como se eu fosse crian\u00e7a", "em resumo",
    "haha", "kkk", "zueira", "mano", "v\u00e9i", "cara",
]


def _detect_mode_by_keywords(message: str) -> Tuple[str, float]:
    """Detect personality mode using keyword heuristics (Layer 1 - instant).

    Returns:
        Tuple of (mode, confidence) where mode is "nerd", "scientist", or "mixed"
        and confidence is a float between 0.0 and 1.0.

    Confidence thresholds:
        - >= 0.7: high confidence, no LLM fallback needed
        - < 0.7: low confidence, caller should use LLM fallback

    Requirements: 2.3
    """
    msg_lower = message.lower()

    scientist_score = sum(1 for kw in _SCIENTIST_KEYWORDS if kw in msg_lower)
    nerd_score = sum(1 for kw in _NERD_KEYWORDS if kw in msg_lower)
    casual_score = sum(1 for kw in _CASUAL_MARKERS if kw in msg_lower)

    # Mixed mode: both technical AND casual markers present
    if scientist_score > 0 and casual_score > 0:
        return ("mixed", 0.85)

    # Clear scientist signal
    if scientist_score > 0 and scientist_score > nerd_score:
        confidence = min(0.9, 0.7 + (scientist_score * 0.05))
        return ("scientist", confidence)

    # Clear nerd signal
    if nerd_score > 0 and nerd_score > scientist_score:
        confidence = min(0.9, 0.7 + (nerd_score * 0.05))
        return ("nerd", confidence)

    # Both scores equal and non-zero - mixed
    if nerd_score > 0 and scientist_score > 0 and nerd_score == scientist_score:
        return ("mixed", 0.75)

    # No keywords matched - default to nerd with lower confidence
    return ("nerd", 0.5)


async def _detect_mode_with_fallback(message: str) -> str:
    """Detect personality mode with keyword heuristic + LLM fallback.

    Layer 1: Instant keyword-based detection.
    Layer 2: If confidence < 0.7, falls back to LLM-based detection with 1s timeout.

    Returns:
        Detected mode string: "nerd", "scientist", or "mixed".

    Requirements: 2.3
    """
    mode, confidence = _detect_mode_by_keywords(message)

    if confidence >= 0.7:
        return mode

    # Low confidence - use LLM fallback with 1s timeout
    try:
        from app.core.agent import _detect_personality_mode
        detected_mode = await asyncio.wait_for(
            _detect_personality_mode(message),
            timeout=MODE_LLM_FALLBACK_TIMEOUT_SECONDS,
        )
        if detected_mode in ("nerd", "scientist", "mixed"):
            return detected_mode
    except asyncio.TimeoutError:
        logger.debug("Mode detection LLM fallback timed out, using keyword result: %s", mode)
    except Exception as e:
        logger.debug("Mode detection LLM fallback failed: %s, using keyword result: %s", e, mode)

    return mode


# --------------------------------------------------------------------------
# Helper: Person identification and dynamic prompt building
# --------------------------------------------------------------------------


async def _identify_person_and_build_prompt(
    person_name: str | None,
    person_id: str | None,
    mode: str,
    db: AsyncSession,
) -> str:
    """Identify person and build a personalized system prompt.

    Queries the Person model by name (or person_id), loads LearnedFacts,
    and builds a dynamic prompt. Falls back to default prompt with mode
    if person is not found or on any error.

    The entire operation is wrapped in a 1.5s timeout to ensure the Alexa
    response stays within limits.

    Args:
        person_name: Person name from Alexa voice profile (if available).
        person_id: Person ID from Alexa voice profile (if available).
        mode: Detected personality mode ("nerd", "scientist", "mixed").
        db: Async database session.

    Returns:
        Complete system prompt string (personalized or default) with Alexa rules.

    Requirements: 2.4
    """
    try:
        async def _do_identification() -> str:
            person = None

            # Try to find person by name first (case-insensitive)
            if person_name:
                stmt = (
                    select(Person)
                    .options(selectinload(Person.learned_facts))
                    .where(Person.name.ilike(person_name))
                )
                result = await db.execute(stmt)
                person = result.scalar_one_or_none()

            # Fallback: try by person_id if name didn't match
            if person is None and person_id:
                try:
                    pid = uuid.UUID(person_id)
                    stmt = (
                        select(Person)
                        .options(selectinload(Person.learned_facts))
                        .where(Person.id == pid)
                    )
                    result = await db.execute(stmt)
                    person = result.scalar_one_or_none()
                except (ValueError, AttributeError):
                    # Invalid UUID format - skip
                    pass

            if person:
                # Person found - build personalized prompt with their facts
                facts = person.learned_facts or []
                prompt = build_dynamic_prompt(person, facts, mode)
                logger.info(
                    "Person identified: %s (facts=%d, mode=%s)",
                    person.name,
                    len(facts),
                    mode,
                )
                return prompt + ALEXA_RULES
            else:
                # Person not found - use default prompt with detected mode
                logger.info(
                    "Person not found (name=%s, id=%s), using default prompt with mode=%s",
                    person_name,
                    person_id,
                    mode,
                )
                return build_default_prompt_with_mode(mode) + ALEXA_RULES

        # Apply 1.5s timeout for the entire identification operation
        return await asyncio.wait_for(
            _do_identification(),
            timeout=PERSON_IDENTIFICATION_TIMEOUT,
        )

    except asyncio.TimeoutError:
        logger.warning(
            "Person identification timed out (>%.1fs), falling back to default prompt",
            PERSON_IDENTIFICATION_TIMEOUT,
        )
        return build_default_prompt_with_mode(mode) + ALEXA_RULES

    except Exception as e:
        logger.error("Error during person identification: %s", e)
        return build_default_prompt_with_mode(mode) + ALEXA_RULES


# --------------------------------------------------------------------------
# Helper: Fire-and-forget message storage after Alexa response
# --------------------------------------------------------------------------


async def _store_alexa_messages(
    user_id: str,
    session_id: str,
    user_content: str,
    assistant_content: str,
    mode: str | None = None,
) -> None:
    """Store user + assistant messages in Redis and PostgreSQL (fire-and-forget).

    This function is designed to be called via asyncio.create_task() so it runs
    in the background without blocking the Alexa response delivery.

    Redis storage:
      - Key: session:{user_id}:{session_id}
      - Appends user + assistant messages to existing history
      - Trims to MAX_SESSION_MESSAGES=10 (keeps most recent)
      - Sets TTL=3600 (1 hour)

    PostgreSQL storage:
      - Persists messages for long-term history via _persist_messages_to_db()

    All errors are logged but never raised — storage failures must not crash
    or affect the response in any way.

    Requirements: 2.6
    """
    from app.core.context import (
        _get_redis,
        _store_messages_in_redis,
        _persist_messages_to_db,
        REDIS_SESSION_TTL,
        MAX_SESSION_MESSAGES,
    )

    # Build message dicts
    user_message = {"role": "user", "content": user_content}
    assistant_message = {"role": "assistant", "content": assistant_content}
    session_key = f"session:{user_id}:{session_id}"

    # Store in Redis
    try:
        redis = await _get_redis()
        try:
            await _store_messages_in_redis(redis, session_key, user_message, assistant_message)
            logger.info("Alexa: Stored messages in Redis: %s", session_key)
        finally:
            await redis.close()
    except Exception as e:
        logger.error("Alexa: Failed to store messages in Redis: %s", e)

    # Persist to PostgreSQL
    try:
        # Use session_id as conversation_id for Alexa interactions
        # Generate a deterministic UUID from session_id for DB storage
        conv_uuid_str = str(uuid.uuid5(uuid.NAMESPACE_DNS, f"alexa:{user_id}:{session_id}"))
        await _persist_messages_to_db(
            conv_uuid_str,
            user_content,
            assistant_content,
            user_id=user_id,
            intent="conversation",
            personality_mode=mode,
        )
        logger.info("Alexa: Persisted messages to PostgreSQL for session: %s", session_id)
    except Exception as e:
        logger.error("Alexa: Failed to persist messages to PostgreSQL: %s", e)


# --------------------------------------------------------------------------
# Helper: Parallel context preparation for Alexa fast path
# --------------------------------------------------------------------------


async def _alexa_prepare_context(
    user_id: str,
    session_id: str,
    message: str,
    person_name: Optional[str] = None,
    person_id: Optional[str] = None,
    db: Optional[AsyncSession] = None,
) -> Tuple[list, str, str]:
    """Prepare context for Alexa fast path by executing operations in parallel.

    Executes concurrently via asyncio.gather:
      1. Load conversation history from Redis (session key: session:{user_id}:{session_id})
      2. Detect personality mode via keyword heuristics (with LLM fallback if low confidence, ~1s timeout)
      3. Lookup person by person_name/personId if available (~50ms query)

    Each operation has an individual timeout of ~2s with graceful fallback:
      - History: falls back to empty list
      - Mode: falls back to "nerd"
      - Person lookup: falls back to None (default prompt used)

    After all three complete, builds the system prompt using detected mode + person data.

    Args:
        user_id: The user identifier (e.g., "alexa-lambda").
        session_id: The Alexa session identifier.
        message: The user's message text (for mode detection).
        person_name: Optional person name from Alexa voice profile.
        person_id: Optional person ID from Alexa voice profile.
        db: Optional async database session for person lookup.

    Returns:
        Tuple of (history_messages, mode, system_prompt):
          - history_messages: List of prior message dicts [{role, content}, ...]
          - mode: Detected personality mode ("nerd", "scientist", "mixed")
          - system_prompt: Complete system prompt (personalized or default with mode) + Alexa rules

    Requirements: 2.1, 2.3, 2.4
    """

    # Wrap each operation with individual timeout and graceful fallback
    async def _safe_load_history() -> list:
        try:
            return await asyncio.wait_for(
                _load_history_from_redis(user_id, session_id),
                timeout=PRELOAD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning("Alexa: Redis history load timed out (>%.1fs)", PRELOAD_TIMEOUT_SECONDS)
            return []
        except Exception as e:
            logger.warning("Alexa: Redis history load failed: %s", e)
            return []

    async def _safe_detect_mode() -> str:
        try:
            return await asyncio.wait_for(
                _detect_mode_with_fallback(message),
                timeout=PRELOAD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning("Alexa: Mode detection timed out (>%.1fs)", PRELOAD_TIMEOUT_SECONDS)
            return "nerd"
        except Exception as e:
            logger.warning("Alexa: Mode detection failed: %s", e)
            return "nerd"

    async def _safe_lookup_person() -> Tuple[Optional[object], list]:
        """Lookup person by name/id and load facts. Returns (person, facts) or (None, [])."""
        if not (person_name or person_id) or not db:
            return None, []
        try:
            async def _do_lookup():
                person = None
                # Try by name first (case-insensitive)
                if person_name:
                    stmt = (
                        select(Person)
                        .options(selectinload(Person.learned_facts))
                        .where(Person.name.ilike(person_name))
                    )
                    result = await db.execute(stmt)
                    person = result.scalar_one_or_none()

                # Fallback: try by person_id
                if person is None and person_id:
                    try:
                        import uuid
                        pid = uuid.UUID(person_id)
                        stmt = (
                            select(Person)
                            .options(selectinload(Person.learned_facts))
                            .where(Person.id == pid)
                        )
                        result = await db.execute(stmt)
                        person = result.scalar_one_or_none()
                    except (ValueError, AttributeError):
                        pass

                if person:
                    facts = person.learned_facts or []
                    return person, facts
                return None, []

            return await asyncio.wait_for(
                _do_lookup(),
                timeout=PRELOAD_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning("Alexa: Person lookup timed out (>%.1fs)", PRELOAD_TIMEOUT_SECONDS)
            return None, []
        except Exception as e:
            logger.warning("Alexa: Person lookup failed: %s", e)
            return None, []

    # Run ALL THREE operations in parallel using asyncio.gather
    history_messages, mode, person_result = await asyncio.gather(
        _safe_load_history(),
        _safe_detect_mode(),
        _safe_lookup_person(),
    )

    person, facts = person_result

    # Build system prompt based on person identification + detected mode
    if person:
        system_prompt = build_dynamic_prompt(person, facts, mode=mode) + ALEXA_RULES
        logger.info("Person identified: %s (facts=%d, mode=%s)", person.name, len(facts), mode)
    else:
        system_prompt = build_default_prompt_with_mode(mode) + ALEXA_RULES

    return history_messages, mode, system_prompt


# --------------------------------------------------------------------------
# POST /conversation - Custom Skill handler
# --------------------------------------------------------------------------


@router.post("/conversation", response_model=AlexaConversationResponse)
async def alexa_conversation(
    request: AlexaConversationRequest,
    db: AsyncSession = Depends(get_db),
):
    """Handle Alexa Custom Skill requests (LaunchRequest, IntentRequest, SessionEndedRequest).

    Enforces Alexa Skill ID validation and owner-only authentication via Account Linking.
    """
    user = await validate_alexa_request(
        access_token=request.access_token,
        skill_id=request.skill_id,
        db=db,
    )
    user_id = str(user.id)

    # Handle LaunchRequest
    if request.type == "LaunchRequest":
        greeting = "Ol\u00e1! Eu sou a Hermione. Como posso ajudar?"
        if request.person_name:
            greeting = f"Ol\u00e1, {request.person_name}! Eu sou a Hermione. Como posso ajudar?"
        return AlexaConversationResponse(
            response_text=greeting,
            should_end_session=False,
            reprompt="Pode falar, estou ouvindo.",
        )

    # Handle SessionEndedRequest
    if request.type == "SessionEndedRequest":
        return AlexaConversationResponse(
            response_text="At\u00e9 logo!",
            should_end_session=True,
        )

    # Handle IntentRequest
    if request.type == "IntentRequest":
        message = request.message
        if not message:
            return AlexaConversationResponse(
                response_text="Desculpe, n\u00e3o entendi. Pode repetir?",
                should_end_session=False,
                reprompt="O que gostaria de saber?",
            )

        try:
            # Fast path for Alexa: single LLM call with personality prompt
            # Avoids full LangGraph pipeline (3-4 LLM calls) to stay within 8s Alexa limit
            from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
            from app.core.mock_llm import is_mock_mode_active, mock_process_message

            if is_mock_mode():
                # Use mock response in dev mode
                mock_text, _ = mock_process_message(message)
                return AlexaConversationResponse(
                    response_text=mock_text,
                    should_end_session=False,
                    reprompt="Posso ajudar com mais alguma coisa?",
                )

            # Prepare context in parallel: load history, detect mode, identify person
            session_id = request.session_id or ""
            history_messages, mode, system_prompt = await _alexa_prepare_context(
                user_id=user_id,
                session_id=session_id,
                message=message,
                person_name=request.person_name,
                person_id=request.person_id,
                db=db,
            )

            # Build messages list: SystemMessage + history + current HumanMessage
            messages = [SystemMessage(content=system_prompt)]

            # Append conversation history as context for continuity
            for msg in history_messages:
                role = msg.get("role", "")
                content = msg.get("content", "")
                if role == "user":
                    messages.append(HumanMessage(content=content))
                elif role == "assistant":
                    messages.append(AIMessage(content=content))

            # Append current user message
            messages.append(HumanMessage(content=message))

            # Unified LLM provider call (respects LLM_PROVIDER: Ollama or OpenAI)
            llm = get_alexa_llm(max_tokens=250)
            if llm is None:
                mock_text, _ = mock_process_message(message, mode)
                return AlexaConversationResponse(
                    response_text=mock_text,
                    should_end_session=False,
                    reprompt="Posso ajudar com mais alguma coisa?",
                )

            response = await asyncio.wait_for(
                llm.ainvoke(messages),
                timeout=AGENT_TIMEOUT_SECONDS,
            )

            response_text = response.content.strip()
            # Remove emojis for Alexa TTS
            import re
            emoji_pattern = r'[^\w\s.,!?;:\'\"()\-\u2013\u2014/\u00e0\u00e1\u00e2\u00e3\u00e9\u00ea\u00ed\u00f3\u00f4\u00f5\u00fa\u00fc\u00e7\u00c0\u00c1\u00c2\u00c3\u00c9\u00ca\u00cd\u00d3\u00d4\u00d5\u00da\u00dc\u00c7]'
            response_text = re.sub(emoji_pattern, '', response_text)
            response_text = re.sub(r'\s+', ' ', response_text).strip()

            # Fire-and-forget: store messages in Redis + PostgreSQL (non-blocking)
            if session_id:
                asyncio.create_task(
                    _store_alexa_messages(
                        user_id=user_id,
                        session_id=session_id,
                        user_content=message,
                        assistant_content=response_text,
                        mode=mode,
                    )
                )

            return AlexaConversationResponse(
                response_text=response_text,
                should_end_session=False,
                reprompt="Posso ajudar com mais alguma coisa?",
            )

        except asyncio.TimeoutError:
            logger.warning("Agent Core timeout for Alexa request (>%.1fs)", AGENT_TIMEOUT_SECONDS)
            return AlexaConversationResponse(
                response_text="Desculpe, estou demorando para responder. Tente novamente.",
                should_end_session=False,
                reprompt="Pode tentar de novo?",
            )
        except Exception as e:
            logger.error("Error processing Alexa conversation: %s", e)
            return AlexaConversationResponse(
                response_text="Desculpe, ocorreu um erro. Tente novamente.",
                should_end_session=False,
                reprompt="Pode tentar de novo?",
            )

    # Unknown request type
    return AlexaConversationResponse(
        response_text="Tipo de requisi\u00e7\u00e3o n\u00e3o reconhecido.",
        should_end_session=True,
    )


# --------------------------------------------------------------------------
# POST /smarthome/discovery - Smart Home device discovery
# --------------------------------------------------------------------------


@router.post("/smarthome/discovery", response_model=AlexaDiscoveryResponse)
async def alexa_smarthome_discovery(
    request: AlexaDiscoveryRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    """Return all registered devices formatted as Alexa Smart Home endpoints.

    Requires owner authentication via Account Linking token.
    """
    await validate_alexa_request(
        access_token=request.access_token if request else None,
        skill_id=request.skill_id if request else None,
        db=db,
    )

    mqtt_manager = get_mqtt_manager()
    devices = await mqtt_manager.list_devices()

    endpoints = [map_device_to_endpoint(device) for device in devices]

    return AlexaDiscoveryResponse(endpoints=endpoints)


# --------------------------------------------------------------------------
# POST /smarthome/control - Smart Home device control
# --------------------------------------------------------------------------


@router.post("/smarthome/control", response_model=AlexaSmartHomeControlResponse)
async def alexa_smarthome_control(
    request: AlexaSmartHomeControlRequest,
    db: AsyncSession = Depends(get_db),
):
    """Execute device commands via MQTT and return Alexa-formatted response.

    Requires owner authentication via Account Linking token.
    """
    # Validate owner access for Smart Home
    await validate_alexa_request(
        access_token=getattr(request, "access_token", None),
        skill_id=getattr(request, "skill_id", None),
        db=db,
    )

    mqtt_manager = get_mqtt_manager()

    # Map action
    action = request.action
    params = request.params

    # Execute command via MQTT
    result = await mqtt_manager.send_device_command(
        device_id=request.device_id,
        action=action,
        params=params,
    )

    if result.success:
        return AlexaSmartHomeControlResponse(
            success=True,
            endpoint_id=request.device_id,
            payload={
                "type": "Response",
                "message": result.message,
            },
        )
    else:
        # Determine error type
        error_type = "ENDPOINT_UNREACHABLE"
        if "not found" in result.message.lower():
            error_type = "NO_SUCH_ENDPOINT"
        elif "not connected" in result.message.lower():
            error_type = "INTERNAL_ERROR"

        return AlexaSmartHomeControlResponse(
            success=False,
            endpoint_id=request.device_id,
            payload={
                "type": "ErrorResponse",
                "error_type": error_type,
                "message": result.message,
            },
        )


# --------------------------------------------------------------------------
# POST /smarthome/state - Smart Home state reporting
# --------------------------------------------------------------------------


@router.post("/smarthome/state")
async def alexa_smarthome_state(
    request: AlexaSmartHomeStateRequest,
    db: AsyncSession = Depends(get_db),
):
    """Return device state in Alexa StateReport format.

    Requires owner authentication via Account Linking token.
    """
    # Validate owner access for Smart Home state
    await validate_alexa_request(
        access_token=getattr(request, "access_token", None),
        skill_id=getattr(request, "skill_id", None),
        db=db,
    )

    mqtt_manager = get_mqtt_manager()
    device = await mqtt_manager.get_device_state(request.device_id)

    if device is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "type": "ErrorResponse",
                "error_type": "ENDPOINT_UNREACHABLE",
                "message": f"Device '{request.device_id}' not found",
            },
        )

    return format_state_report(device)
