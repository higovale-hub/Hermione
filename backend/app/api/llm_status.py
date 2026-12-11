"""LLM Status API - Endpoints for monitoring and managing the local LLM."""

import logging

from fastapi import APIRouter, Depends

from app.core.auth import get_current_user
from app.core.authorization import require_owner
from app.core.llm_provider import (
    get_active_provider,
    check_ollama_health,
    list_ollama_models,
    pull_ollama_model,
    LLMProvider,
)
from app.config import settings
from app.models.user import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/llm", tags=["llm"])


@router.get("/status")
async def llm_status(current_user: User = Depends(get_current_user)):
    """Get current LLM provider status and configuration.

    Requires authentication. Returns which provider is active, model info, and health status.
    """
    provider = get_active_provider()

    status = {
        "provider": provider.value,
        "ollama_configured": settings.llm_provider == "ollama",
        "ollama_base_url": settings.ollama_base_url,
        "ollama_model": settings.ollama_model,
        "openai_configured": bool(settings.openai_api_key and settings.openai_api_key not in ("", "sk-placeholder")),
    }

    if provider == LLMProvider.OLLAMA:
        status["ollama_healthy"] = await check_ollama_health()
        status["ollama_models"] = await list_ollama_models()
    else:
        status["ollama_healthy"] = False
        status["ollama_models"] = []

    return status


@router.post("/pull-model")
async def pull_model(
    model_name: str = "llama3.1:8b",
    current_user: User = Depends(require_owner),
):
    """Pull (download) a model into Ollama.

    Requires owner role. This can take several minutes for large models.
    The endpoint waits for completion before responding.
    """
    provider = get_active_provider()
    if provider != LLMProvider.OLLAMA:
        return {"success": False, "error": "Ollama is not the active provider"}

    healthy = await check_ollama_health()
    if not healthy:
        return {"success": False, "error": "Ollama server is not reachable"}

    success = await pull_ollama_model(model_name)
    if success:
        return {"success": True, "message": f"Model '{model_name}' pulled successfully"}
    else:
        return {"success": False, "error": f"Failed to pull model '{model_name}'"}
