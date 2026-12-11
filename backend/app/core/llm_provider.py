"""LLM Provider - Unified interface for local (LLaMA/Ollama) and cloud LLMs.

Priority order:
1. Local LLaMA via Ollama (if configured and available)
2. OpenAI (if API key configured)
3. Mock mode (fallback)

This module centralizes all LLM creation so the rest of the codebase
doesn't need to know which provider is active.
"""

import logging
from enum import Enum
from typing import Optional

import httpx
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.config import settings

logger = logging.getLogger(__name__)


class LLMProvider(str, Enum):
    """Available LLM providers."""
    OLLAMA = "ollama"
    OPENAI = "openai"
    MOCK = "mock"


class LLMRole(str, Enum):
    """Roles for different LLM tasks (allows different models per task)."""
    INTENT = "intent"           # Intent classification (fast, small model)
    CONVERSATION = "conversation"  # Main conversation (larger model, creative)
    LEARNING = "learning"       # Fact extraction (structured output)
    MODE_DETECTION = "mode"     # Personality mode detection (fast)
    ALEXA = "alexa"             # Alexa voice fast-path (concise, expressive)
    DEV_TASK = "dev_task"       # Kiro spec generation (structured, long output)


# Default model mapping per role for Ollama
OLLAMA_MODEL_MAP = {
    LLMRole.INTENT: "llama3.1:8b",
    LLMRole.CONVERSATION: "llama3.1:8b",
    LLMRole.LEARNING: "llama3.1:8b",
    LLMRole.MODE_DETECTION: "llama3.1:8b",
    LLMRole.ALEXA: "llama3.1:8b",
    LLMRole.DEV_TASK: "llama3.1:8b",
}

# Default temperature per role
TEMPERATURE_MAP = {
    LLMRole.INTENT: 0.0,
    LLMRole.CONVERSATION: 0.7,
    LLMRole.LEARNING: 0.0,
    LLMRole.MODE_DETECTION: 0.0,
    LLMRole.ALEXA: 0.7,
    LLMRole.DEV_TASK: 0.3,
}

# Default max_tokens per role
MAX_TOKENS_MAP = {
    LLMRole.INTENT: 20,
    LLMRole.CONVERSATION: 500,
    LLMRole.LEARNING: 500,
    LLMRole.MODE_DETECTION: 10,
    LLMRole.ALEXA: 250,
    LLMRole.DEV_TASK: 4000,
}


def _is_ollama_configured() -> bool:
    """Check if Ollama is configured in settings."""
    return bool(settings.ollama_base_url and settings.llm_provider == "ollama")


def _is_openai_configured() -> bool:
    """Check if OpenAI API key is configured and valid."""
    key = settings.openai_api_key
    if not key or key.strip() == "":
        return False
    if key in ("sk-placeholder", "change-me"):
        return False
    if key.startswith("sk-") and len(key) < 30:
        return False
    return True


async def check_ollama_health() -> bool:
    """Check if Ollama server is reachable and responding.

    Returns True if healthy, False otherwise.
    """
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            return response.status_code == 200
    except Exception:
        return False


async def list_ollama_models() -> list[str]:
    """List models available in the Ollama instance.

    Returns list of model names, empty list on error.
    """
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            if response.status_code == 200:
                data = response.json()
                return [model["name"] for model in data.get("models", [])]
    except Exception as e:
        logger.warning("Failed to list Ollama models: %s", e)
    return []


async def pull_ollama_model(model_name: str) -> bool:
    """Pull a model in Ollama (download if not present).

    Returns True if successful, False otherwise.
    """
    try:
        async with httpx.AsyncClient(timeout=600.0) as client:
            response = await client.post(
                f"{settings.ollama_base_url}/api/pull",
                json={"name": model_name, "stream": False},
            )
            return response.status_code == 200
    except Exception as e:
        logger.error("Failed to pull Ollama model %s: %s", model_name, e)
        return False


def _create_ollama_llm(
    role: LLMRole,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> BaseChatModel:
    """Create a ChatOllama instance for the given role.

    Uses langchain-community's ChatOllama which communicates via Ollama's API.
    """
    from langchain_community.chat_models import ChatOllama

    # Allow override per role from settings
    model = getattr(settings, f"ollama_model_{role.value}", None)
    if not model:
        model = settings.ollama_model or OLLAMA_MODEL_MAP[role]

    temp = TEMPERATURE_MAP[role] if temperature is None else temperature
    tokens = MAX_TOKENS_MAP[role] if max_tokens is None else max_tokens

    return ChatOllama(
        model=model,
        base_url=settings.ollama_base_url,
        temperature=temp,
        num_predict=tokens,
    )


def _create_openai_llm(
    role: LLMRole,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> ChatOpenAI:
    """Create a ChatOpenAI instance for the given role."""
    model = "gpt-4o-mini"
    temp = TEMPERATURE_MAP[role] if temperature is None else temperature
    tokens = MAX_TOKENS_MAP[role] if max_tokens is None else max_tokens

    return ChatOpenAI(
        model=model,
        temperature=temp,
        api_key=settings.openai_api_key,
        max_tokens=tokens,
    )


def get_active_provider() -> LLMProvider:
    """Determine which LLM provider is currently active.

    Priority: ollama (if configured) → openai (if key valid) → mock
    """
    if _is_ollama_configured():
        return LLMProvider.OLLAMA
    if _is_openai_configured():
        return LLMProvider.OPENAI
    return LLMProvider.MOCK


def get_llm(
    role: LLMRole,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> Optional[BaseChatModel]:
    """Get the appropriate LLM instance for the given role.

    Returns None if only mock mode is available (caller should handle mock logic).
    Falls back through providers: Ollama → OpenAI → None (mock).
    """
    provider = get_active_provider()

    if provider == LLMProvider.OLLAMA:
        try:
            return _create_ollama_llm(role, temperature=temperature, max_tokens=max_tokens)
        except Exception as e:
            logger.warning("Failed to create Ollama LLM for %s, falling back: %s", role, e)
            # Fall through to OpenAI
            if _is_openai_configured():
                return _create_openai_llm(role, temperature=temperature, max_tokens=max_tokens)
            return None

    if provider == LLMProvider.OPENAI:
        return _create_openai_llm(role, temperature=temperature, max_tokens=max_tokens)

    # Mock mode
    return None


def is_mock_mode() -> bool:
    """Check if we're in mock mode (no real LLM available)."""
    return get_active_provider() == LLMProvider.MOCK


# --- Convenience functions for backward compatibility ---

def get_intent_llm() -> Optional[BaseChatModel]:
    """Get LLM for intent classification."""
    return get_llm(LLMRole.INTENT)


def get_conversation_llm() -> Optional[BaseChatModel]:
    """Get LLM for conversation generation."""
    return get_llm(LLMRole.CONVERSATION)


def get_learning_llm() -> Optional[BaseChatModel]:
    """Get LLM for fact extraction/learning."""
    return get_llm(LLMRole.LEARNING)


def get_mode_detection_llm() -> Optional[BaseChatModel]:
    """Get LLM for personality mode detection."""
    return get_llm(LLMRole.MODE_DETECTION)


def get_alexa_llm(max_tokens: int = 250) -> Optional[BaseChatModel]:
    """Get LLM for Alexa fast-path responses."""
    return get_llm(LLMRole.ALEXA, max_tokens=max_tokens)


def get_dev_task_llm(
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> Optional[BaseChatModel]:
    """Get LLM for Kiro dev_task spec generation."""
    return get_llm(LLMRole.DEV_TASK, temperature=temperature, max_tokens=max_tokens)
