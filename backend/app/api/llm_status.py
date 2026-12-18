"""LLM Status API - Endpoints for monitoring and managing Multi-IA providers."""

import logging

from fastapi import APIRouter, Depends

from app.config import settings
from app.core.auth import get_current_user
from app.core.authorization import require_owner
from app.core.llm_provider import (
    LLMProvider,
    check_ollama_health,
    get_active_provider,
    get_configured_providers,
    get_gemini_model_routing_table,
    get_llm_metrics,
    get_openai_model_routing_table,
    get_routing_table,
    list_ollama_models,
    pull_ollama_model,
)
from app.models.user import User

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/llm", tags=["llm"])


@router.get("/status")
async def llm_status(current_user: User = Depends(get_current_user)):
    """Get current Multi-IA provider status, routing table, and metrics.

    Requires authentication. Returns active provider, configured cloud/local providers,
    per-role routing table, Ollama health/models, and call/fallback metrics.
    """
    provider = get_active_provider()
    configured = [p.value for p in get_configured_providers()]

    ollama_healthy = False
    ollama_models: list[str] = []
    if LLMProvider.OLLAMA.value in configured:
        ollama_healthy = await check_ollama_health()
        if ollama_healthy:
            ollama_models = await list_ollama_models()

    return {
        "provider": provider.value,
        "mode": settings.llm_provider,
        "routing_enabled": settings.llm_routing_enabled,
        "configured_providers": configured,
        "routing": get_routing_table(),
        "providers": {
            "ollama": {
                "configured": LLMProvider.OLLAMA.value in configured,
                "base_url": settings.ollama_base_url,
                "model": settings.ollama_model,
                "healthy": ollama_healthy,
                "models": ollama_models,
            },
            "anthropic": {
                "configured": LLMProvider.ANTHROPIC.value in configured,
                "model": settings.anthropic_model,
                "fast_model": settings.anthropic_fast_model,
            },
            "gemini": {
                "configured": LLMProvider.GEMINI.value in configured,
                "model": settings.gemini_model,
                "fast_model": settings.gemini_fast_model,
                "models_by_role": get_gemini_model_routing_table(),
            },
            "openai": {
                "configured": LLMProvider.OPENAI.value in configured,
                "model": settings.openai_model,
                "tiers": {
                    "astra": settings.openai_model_astra,
                    "sol": settings.openai_model_sol,
                    "terra": settings.openai_model_terra,
                    "luna": settings.openai_model_luna,
                },
                "models_by_role": get_openai_model_routing_table(),
            },
        },
        # Backward-compatible flat fields
        "ollama_configured": LLMProvider.OLLAMA.value in configured,
        "ollama_base_url": settings.ollama_base_url,
        "ollama_model": settings.ollama_model,
        "ollama_healthy": ollama_healthy,
        "ollama_models": ollama_models,
        "openai_configured": LLMProvider.OPENAI.value in configured,
        "anthropic_configured": LLMProvider.ANTHROPIC.value in configured,
        "gemini_configured": LLMProvider.GEMINI.value in configured,
        "metrics": get_llm_metrics(),
    }


@router.post("/pull-model")
async def pull_model(
    model_name: str = "llama3.1:8b",
    current_user: User = Depends(require_owner),
):
    """Pull (download) a model into Ollama.

    Requires owner role.
    """
    configured = get_configured_providers()
    if LLMProvider.OLLAMA not in configured:
        return {"success": False, "error": "Ollama is not configured"}

    healthy = await check_ollama_health()
    if not healthy:
        return {"success": False, "error": "Ollama server is not reachable"}

    success = await pull_ollama_model(model_name)
    if success:
        return {"success": True, "message": f"Model '{model_name}' pulled successfully"}
    return {"success": False, "error": f"Failed to pull model '{model_name}'"}
