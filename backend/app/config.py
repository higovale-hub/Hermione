"""Configurações da aplicação."""

import logging
import secrets

from pydantic_settings import BaseSettings

logger = logging.getLogger(__name__)


class Settings(BaseSettings):
    # App
    app_name: str = "Hermione"
    debug: bool = False
    environment: str = "development"

    # Database
    database_url: str = "postgresql+asyncpg://user:pass@localhost:5432/hermione"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # MQTT
    mqtt_broker_host: str = "localhost"
    mqtt_broker_port: int = 1883
    mqtt_username: str = ""
    mqtt_password: str = ""
    mqtt_use_tls: bool = False
    mqtt_ca_certs: str = ""
    mqtt_tls_insecure: bool = False

    # LLM Provider (ollama, openai, anthropic, gemini, or auto)
    llm_provider: str = "ollama"
    llm_fallback_order: str = "ollama,anthropic,gemini,openai"
    llm_routing_enabled: bool = True

    # OpenAI (GPT-6 family task-based routing)
    openai_api_key: str = ""
    openai_model: str = "gpt-6.2-sol"
    openai_model_astra: str = "gpt-6.3-astra"
    openai_model_sol: str = "gpt-6.2-sol"
    openai_model_terra: str = "gpt-6.1-terra"
    openai_model_luna: str = "gpt-6-luna"
    # Optional per-role OpenAI model overrides
    openai_model_intent: str = ""
    openai_model_conversation: str = ""
    openai_model_learning: str = ""
    openai_model_mode: str = ""
    openai_model_alexa: str = ""
    openai_model_dev_task: str = ""
    openai_model_search: str = ""
    openai_model_automation: str = ""
    openai_model_agent: str = ""
    openai_model_vision: str = ""
    openai_model_deep_analysis: str = ""

    # Anthropic (Claude)
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-sonnet-latest"
    anthropic_fast_model: str = "claude-3-5-haiku-latest"

    # Google Gemini (Gemini 4 family: Hydrogen for search/reasoning + Helium for fast vision/fallback)
    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    gemini_fast_model: str = "gemini-4-helium"
    gemini_model_search: str = ""
    gemini_model_vision: str = ""
    gemini_model_conversation: str = ""
    gemini_model_agent: str = ""
    gemini_model_deep_analysis: str = ""
    gemini_model_dev_task: str = ""
    gemini_model_intent: str = ""
    gemini_model_mode: str = ""
    gemini_model_learning: str = ""
    gemini_model_automation: str = ""
    gemini_model_alexa: str = ""

    # Optional per-role provider overrides (e.g., LLM_PROVIDER_DEV_TASK=anthropic)
    llm_provider_intent: str = ""
    llm_provider_conversation: str = ""
    llm_provider_learning: str = ""
    llm_provider_mode: str = ""
    llm_provider_alexa: str = ""
    llm_provider_dev_task: str = ""
    llm_provider_search: str = ""
    llm_provider_automation: str = ""
    llm_provider_agent: str = ""
    llm_provider_vision: str = ""
    llm_provider_deep_analysis: str = ""

    # Web Search (optional Tavily API key; falls back to DuckDuckGo + Wikipedia)
    tavily_api_key: str = ""

    # Ollama (Local LLaMA)
    ollama_base_url: str = "http://ollama:11434"
    ollama_model: str = "llama3.1:8b"
    ollama_model_intent: str = ""
    ollama_model_conversation: str = ""
    ollama_model_learning: str = ""
    ollama_model_mode: str = ""
    ollama_model_alexa: str = ""
    ollama_model_dev_task: str = ""
    ollama_model_search: str = ""
    ollama_model_automation: str = ""

    # Voice
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = ""

    # Security
    jwt_secret: str = "change-me-in-production"
    jwt_algorithm: str = "HS256"
    jwt_access_expiration_minutes: int = 15
    jwt_refresh_expiration_days: int = 7

    # Registration
    registration_enabled: bool = False

    # Rate Limiting
    login_rate_limit_max: int = 5
    login_rate_limit_window_minutes: int = 15

    # Alexa
    alexa_skill_id: str = ""
    alexa_client_id: str = ""
    alexa_client_secret: str = ""
    alexa_backend_url: str = "http://localhost:8000"
    alexa_owner_only: bool = True

    # Kiro Integration
    kiro_workspace_path: str = ""

    # Firebase Cloud Messaging (FCM HTTP v1)
    fcm_project_id: str = ""
    fcm_credentials_path: str = ""

    # Google OAuth 2.0 (Calendar / Gmail) & Integrations Encryption
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/v1/integrations/google/callback"
    integrations_encryption_key: str = ""

    # Telegram Bot Channel (webhook + proactive messaging)
    telegram_bot_token: str = ""
    telegram_webhook_secret: str = ""
    telegram_bot_username: str = ""

    # CORS
    cors_origins: list[str] = ["http://localhost:3000", "http://localhost:8080"]
    cors_origins_production: list[str] = []

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()


def validate_jwt_secret() -> None:
    """Validate JWT secret on application startup.

    In production:
    - Refuses to start if secret is empty/whitespace, equals default, or < 32 chars.

    In development:
    - Auto-generates a 256-bit secret if not configured and logs a warning.
    """
    global settings
    is_production = settings.environment.lower() == "production"
    secret = settings.jwt_secret

    if is_production:
        if not secret or secret.strip() == "":
            raise SystemExit(
                "FATAL: JWT_SECRET must be explicitly configured in production. "
                "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
            )
        if secret == "change-me-in-production":
            raise SystemExit(
                "FATAL: JWT_SECRET still has the insecure default value 'change-me-in-production'. "
                "Set a secure secret for production deployment."
            )
        if len(secret) < 32:
            raise SystemExit(
                f"FATAL: JWT_SECRET is too short ({len(secret)} chars). "
                "Minimum 32 characters required in production."
            )
    else:
        if not secret or secret.strip() == "" or secret == "change-me-in-production":
            generated = secrets.token_hex(32)
            settings = settings.model_copy(update={"jwt_secret": generated})
            logger.warning(
                "JWT_SECRET not configured — generated transient secret for this session. "
                "Set a persistent JWT_SECRET for consistent token verification across restarts."
            )
