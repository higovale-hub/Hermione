"""Hermione - Agente Inteligente de Conversação"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

import redis.asyncio as aioredis
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api import router as api_router
from app.api.devices import set_mqtt_manager
from app.api.voice import set_voice_engine
from app.config import settings, validate_jwt_secret
from app.core.mqtt_client import MQTTManager
from app.core.routine_scheduler import RoutineScheduler
from app.core.security_headers import SecurityHeadersMiddleware
from app.core.voice import VoiceEngine
from app.models.database import engine

logger = logging.getLogger(__name__)

# Global instances for health checks
_mqtt_manager: MQTTManager | None = None
_routine_scheduler: RoutineScheduler | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: startup and shutdown logic.

    On startup:
    - Validates JWT secret configuration
    - Creates database tables if they don't exist
    - Creates VoiceEngine instance and sets it in app state
    - Creates MQTTManager instance from settings and connects
    - Stores references for health checks

    On shutdown:
    - Disconnects MQTTManager from broker
    """
    global _mqtt_manager, _routine_scheduler

    # Validate JWT secret (will exit if insecure in production)
    validate_jwt_secret()

    # Create database tables automatically on startup
    from app.models.base import Base
    from app.models import (  # noqa: F401 - ensure models are loaded
        User,
        Conversation,
        Message,
        Device,
        Person,
        LearnedFact,
        RefreshToken,
        Routine,
        PushToken,
        NotificationPreference,
        PersonalTask,
        Reminder,
        PersonalNote,
        UserIntegration,
        UserMemory,
        AgentActionApproval,
        AgentActionLog,
        KnowledgeSource,
        KnowledgeChunk,
    )

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Database tables created/verified")
    except Exception as e:
        logger.error("Failed to create database tables: %s", e)

    # Create VoiceEngine instance (non-fatal if API keys are missing)
    try:
        voice_engine = VoiceEngine()
        set_voice_engine(voice_engine)
        logger.info("VoiceEngine initialized")
    except Exception as e:
        logger.warning("Failed to initialize VoiceEngine: %s", e)

    # Initialize LLM provider (check Ollama health + auto-pull model)
    try:
        from app.core.llm_provider import get_active_provider, check_ollama_health, pull_ollama_model, list_ollama_models, LLMProvider
        provider = get_active_provider()
        logger.info("LLM provider: %s", provider.value)

        if provider == LLMProvider.OLLAMA:
            healthy = await check_ollama_health()
            if healthy:
                models = await list_ollama_models()
                target_model = settings.ollama_model
                if not any(target_model in m for m in models):
                    logger.info("Model '%s' not found in Ollama, pulling...", target_model)
                    import asyncio
                    asyncio.create_task(pull_ollama_model(target_model))
                else:
                    logger.info("Ollama model '%s' ready", target_model)
            else:
                logger.warning("Ollama not reachable at %s", settings.ollama_base_url)
    except Exception as e:
        logger.warning("LLM provider initialization check failed: %s", e)

    # Create MQTTManager instance from settings (supports TLS on port 8883)
    mqtt_manager = MQTTManager(
        host=settings.mqtt_broker_host,
        port=settings.mqtt_broker_port,
        username=settings.mqtt_username,
        password=settings.mqtt_password,
        use_tls=settings.mqtt_use_tls,
        ca_certs=settings.mqtt_ca_certs,
        tls_insecure=settings.mqtt_tls_insecure,
    )
    set_mqtt_manager(mqtt_manager)
    _mqtt_manager = mqtt_manager

    # Restore previously registered devices from PostgreSQL
    await mqtt_manager.load_persisted_devices()

    # Connect MQTT (non-fatal if broker unavailable)
    try:
        await mqtt_manager.connect()
        logger.info("MQTTManager connected to %s:%d", settings.mqtt_broker_host, settings.mqtt_broker_port)
    except Exception as e:
        logger.warning("Failed to connect MQTT on startup (will retry later): %s", e)

    # Start background routine scheduler
    scheduler = RoutineScheduler(mqtt_manager)
    _routine_scheduler = scheduler
    await scheduler.start()

    yield

    # Shutdown: stop routine scheduler and disconnect MQTT
    try:
        await scheduler.stop()
    except Exception as e:
        logger.warning("Error stopping RoutineScheduler: %s", e)

    try:
        await mqtt_manager.disconnect()
        logger.info("MQTTManager disconnected")
    except Exception as e:
        logger.warning("Error disconnecting MQTT: %s", e)


app = FastAPI(
    title="Hermione API",
    description="Agente Inteligente de Conversação com Voz",
    version="0.1.0",
    lifespan=lifespan,
)

# Security Headers middleware (applied to ALL responses including errors)
app.add_middleware(SecurityHeadersMiddleware)

# CORS configuration: environment-aware
is_production = settings.environment.lower() == "production"
if is_production:
    # Production: restrict to configured origins only
    cors_origins = settings.cors_origins_production
else:
    # Development: allow configured origins (default includes localhost)
    cors_origins = settings.cors_origins if settings.cors_origins else ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/health")
async def health_check():
    """Health check endpoint reporting status of all service connections.

    Returns status of:
    - PostgreSQL database connection
    - Redis connection
    - MQTT broker connection

    Does not require authentication.
    """
    services = {}
    overall_healthy = True

    # Check PostgreSQL
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        services["database"] = "up"
    except Exception as e:
        services["database"] = "down"
        overall_healthy = False

    # Check Redis
    try:
        redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
        try:
            await redis_client.ping()
            services["redis"] = "up"
        finally:
            await redis_client.close()
    except Exception as e:
        services["redis"] = "down"
        overall_healthy = False

    # Check MQTT
    if _mqtt_manager and _mqtt_manager._connected:
        services["mqtt"] = "up"
    else:
        services["mqtt"] = "down"
        overall_healthy = False

    # Check active LLM providers (non-critical — degraded but not unhealthy)
    try:
        from app.core.llm_provider import (
            get_active_provider,
            get_configured_providers,
            check_ollama_health,
            LLMProvider,
        )
        provider = get_active_provider()
        configured = [p.value for p in get_configured_providers()]
        if provider == LLMProvider.OLLAMA:
            ollama_ok = await check_ollama_health()
            services["ollama"] = "up" if ollama_ok else "down"
        elif configured:
            services["llm"] = "+".join(configured)
        else:
            services["llm"] = provider.value
    except Exception:
        services["llm"] = "unknown"

    return {
        "status": "healthy" if overall_healthy else "degraded",
        "service": "hermione",
        "services": services,
    }


# Mount static files for the web interface (must be AFTER API routes)
# Serves index.html at / and all static assets (css, js, assets)
_static_dir = Path(__file__).parent.parent / "static"
if _static_dir.exists():
    app.mount("/", StaticFiles(directory=str(_static_dir), html=True), name="static")
