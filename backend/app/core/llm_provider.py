"""LLM Provider - Multi-IA unified interface for local (Ollama) and cloud LLMs.

Supported providers:
- Ollama (local LLaMA / hermione:latest)
- Anthropic (Claude 3.5 Sonnet / Haiku)
- Google Gemini 4 Family (Gemini 4 Hydrogen & Gemini 4 Helium — search, multimodal vision & fallback)
- OpenAI GPT-6 Family (task-routed: GPT-6.3 Astra, GPT-6.2 Sol, GPT-6.1 Terra, GPT-6 Luna)
- Mock mode (automatic fallback when no real provider is configured)

Features:
- Task-based routing per LLMRole (e.g. Claude for dev_task, Gemini for search, Ollama for local chat)
- Per-role environment overrides (`LLM_PROVIDER_<ROLE>`)
- Automatic failover across configured providers at instantiation AND invocation/streaming time
- Lightweight runtime invocation/fallback counters for observability
"""

from collections import Counter
from collections.abc import AsyncIterator
import logging
from enum import Enum
from typing import Any, Optional

import httpx
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_openai import ChatOpenAI

from app.config import settings

logger = logging.getLogger(__name__)


class LLMProvider(str, Enum):
    """Available LLM providers."""
    OLLAMA = "ollama"
    ANTHROPIC = "anthropic"
    GEMINI = "gemini"
    OPENAI = "openai"
    MOCK = "mock"


class LLMRole(str, Enum):
    """Roles for different LLM tasks (allows task-based provider/model routing)."""
    INTENT = "intent"              # Intent classification (fast, small model → GPT-6 Luna)
    CONVERSATION = "conversation"  # Main daily conversation (expressive personality → GPT-6.2 Sol)
    LEARNING = "learning"          # Fact extraction & memory structuring (→ GPT-6.1 Terra)
    MODE_DETECTION = "mode"        # Personality mode detection (fast → GPT-6 Luna)
    ALEXA = "alexa"                # Alexa voice fast-path (concise, low-latency → GPT-6 Luna)
    DEV_TASK = "dev_task"          # Architecture, coding & Kiro spec generation (→ GPT-6.3 Astra)
    SEARCH = "search"              # Web search synthesis (factual, grounded → GPT-6.2 Sol)
    AUTOMATION = "automation"      # Natural-language routine extraction (JSON → GPT-6 Luna)
    AGENT = "agent"                # ReAct agent loop with native tool calling (→ GPT-6.2 Sol)
    VISION = "vision"              # Multimodal photos, PDFs, spreadsheets & docs (→ GPT-6.1 Terra)
    DEEP_ANALYSIS = "deep_analysis"  # Complex coding, clinical nutrition & deep reasoning (→ GPT-6.3 Astra)


# Default model mapping per role for Ollama
OLLAMA_MODEL_MAP = {
    LLMRole.INTENT: "llama3.1:8b",
    LLMRole.CONVERSATION: "llama3.1:8b",
    LLMRole.LEARNING: "llama3.1:8b",
    LLMRole.MODE_DETECTION: "llama3.1:8b",
    LLMRole.ALEXA: "llama3.1:8b",
    LLMRole.DEV_TASK: "llama3.1:8b",
    LLMRole.SEARCH: "llama3.1:8b",
    LLMRole.AUTOMATION: "llama3.1:8b",
    LLMRole.AGENT: "llama3.1:8b",
    LLMRole.VISION: "llama3.1:8b",
    LLMRole.DEEP_ANALYSIS: "llama3.1:8b",
}

# OpenAI GPT-6 tier assignment per LLMRole:
# - astra (gpt-6.3-astra): Flagship deep reasoning, complex coding, architecture, clinical science
# - sol   (gpt-6.2-sol):   Primary everyday conversation, ReAct agent tools, live search synthesis
# - terra (gpt-6.1-terra): Multimodal vision (photos/docs/spreadsheets) and fact/memory extraction
# - luna  (gpt-6-luna):    Ultra-fast classification, mode detection, IoT automation JSON, Alexa voice
OPENAI_TIER_MAP: dict[LLMRole, str] = {
    LLMRole.DEV_TASK: "astra",
    LLMRole.DEEP_ANALYSIS: "astra",
    LLMRole.CONVERSATION: "sol",
    LLMRole.AGENT: "sol",
    LLMRole.SEARCH: "sol",
    LLMRole.VISION: "terra",
    LLMRole.LEARNING: "terra",
    LLMRole.INTENT: "luna",
    LLMRole.MODE_DETECTION: "luna",
    LLMRole.AUTOMATION: "luna",
    LLMRole.ALEXA: "luna",
}

OPENAI_TIER_DEFAULTS: dict[str, str] = {
    "astra": "gpt-6.3-astra",
    "sol": "gpt-6.2-sol",
    "terra": "gpt-6.1-terra",
    "luna": "gpt-6-luna",
}

# Reasoning effort per role for GPT-6 / Responses API models
OPENAI_REASONING_EFFORT_MAP: dict[LLMRole, str] = {
    LLMRole.DEV_TASK: "medium",
    LLMRole.DEEP_ANALYSIS: "medium",
    LLMRole.CONVERSATION: "low",
    LLMRole.AGENT: "low",
    LLMRole.SEARCH: "low",
    LLMRole.VISION: "low",
    LLMRole.LEARNING: "low",
    LLMRole.INTENT: "low",
    LLMRole.MODE_DETECTION: "low",
    LLMRole.AUTOMATION: "low",
    LLMRole.ALEXA: "low",
}

# Gemini 4 tier assignment per LLMRole:
# - helium   (gemini-4-helium):   Fast multimodal vision (~1.7s), live web search synthesis (~2.3s),
#                                 and low-latency interactive/ReAct fallback
# - hydrogen (gemini-4-hydrogen): Heavy deep-reasoning Gemini 4 fallback for DEV_TASK & DEEP_ANALYSIS
GEMINI_TIER_MAP: dict[LLMRole, str] = {
    LLMRole.DEEP_ANALYSIS: "hydrogen",
    LLMRole.DEV_TASK: "hydrogen",
    LLMRole.SEARCH: "helium",
    LLMRole.VISION: "helium",
    LLMRole.CONVERSATION: "helium",
    LLMRole.AGENT: "helium",
    LLMRole.LEARNING: "helium",
    LLMRole.INTENT: "helium",
    LLMRole.MODE_DETECTION: "helium",
    LLMRole.AUTOMATION: "helium",
    LLMRole.ALEXA: "helium",
}

# Default task-based provider preference order (used in 'auto' routing mode)
# Hybrid strategy:
# - Gemini 4 leads where it shines (SEARCH & multimodal VISION) with OpenAI GPT-6 as fallback
# - OpenAI GPT-6 leads daily chat, ReAct agent, deep analysis, learning & ultra-fast Luna tasks
#   with Gemini 4 as automatic fallback if OpenAI is unavailable
DEFAULT_ROLE_ROUTING: dict[LLMRole, list[LLMProvider]] = {
    LLMRole.DEV_TASK: [
        LLMProvider.ANTHROPIC,
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.OLLAMA,
    ],
    LLMRole.DEEP_ANALYSIS: [
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.ANTHROPIC,
        LLMProvider.OLLAMA,
    ],
    LLMRole.SEARCH: [
        LLMProvider.GEMINI,
        LLMProvider.OPENAI,
        LLMProvider.ANTHROPIC,
        LLMProvider.OLLAMA,
    ],
    LLMRole.VISION: [
        LLMProvider.GEMINI,
        LLMProvider.OPENAI,
        LLMProvider.ANTHROPIC,
        LLMProvider.OLLAMA,
    ],
    LLMRole.CONVERSATION: [
        LLMProvider.OLLAMA,
        LLMProvider.OPENAI,
        LLMProvider.ANTHROPIC,
        LLMProvider.GEMINI,
    ],
    LLMRole.INTENT: [
        LLMProvider.OLLAMA,
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.ANTHROPIC,
    ],
    LLMRole.MODE_DETECTION: [
        LLMProvider.OLLAMA,
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.ANTHROPIC,
    ],
    LLMRole.ALEXA: [
        LLMProvider.OLLAMA,
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.ANTHROPIC,
    ],
    LLMRole.LEARNING: [
        LLMProvider.OLLAMA,
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.ANTHROPIC,
    ],
    LLMRole.AUTOMATION: [
        LLMProvider.OLLAMA,
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.ANTHROPIC,
    ],
    LLMRole.AGENT: [
        LLMProvider.OPENAI,
        LLMProvider.GEMINI,
        LLMProvider.ANTHROPIC,
        LLMProvider.OLLAMA,
    ],
}

# Fast roles that benefit from smaller/faster cloud models (e.g., Claude Haiku, GPT-6 Luna)
_FAST_ROLES = {
    LLMRole.INTENT,
    LLMRole.MODE_DETECTION,
    LLMRole.ALEXA,
    LLMRole.AUTOMATION,
}

# Default temperature per role (used by models that support custom temperature)
TEMPERATURE_MAP = {
    LLMRole.INTENT: 0.0,
    LLMRole.CONVERSATION: 0.7,
    LLMRole.LEARNING: 0.0,
    LLMRole.MODE_DETECTION: 0.0,
    LLMRole.ALEXA: 0.7,
    LLMRole.DEV_TASK: 0.3,
    LLMRole.SEARCH: 0.3,
    LLMRole.AUTOMATION: 0.0,
    LLMRole.AGENT: 0.4,
    LLMRole.VISION: 0.4,
    LLMRole.DEEP_ANALYSIS: 0.3,
}

# Default max_tokens per role
MAX_TOKENS_MAP = {
    LLMRole.INTENT: 20,
    LLMRole.CONVERSATION: 1800,
    LLMRole.LEARNING: 600,
    LLMRole.MODE_DETECTION: 10,
    LLMRole.ALEXA: 350,
    LLMRole.DEV_TASK: 4096,
    LLMRole.SEARCH: 1800,
    LLMRole.AUTOMATION: 600,
    LLMRole.AGENT: 2000,
    LLMRole.VISION: 1600,
    LLMRole.DEEP_ANALYSIS: 3200,
}

_DEEP_ANALYSIS_KEYWORDS = (
    "arquitetura",
    "refatore",
    "refatorar",
    "otimize o código",
    "otimizar código",
    "debug",
    "depurar",
    "algoritmo",
    "complexidade",
    "plano alimentar completo",
    "cardápio semanal",
    "prescrição nutricional",
    "análise clínica",
    "analise clinica",
    "protocolo clínico",
    "estudo científico",
    "revisão sistemática",
    "compare detalhadamente",
    "análise profunda",
    "analise profunda",
    "plano estratégico",
    "plano estrategico",
    "migração de banco",
    "escreva o código",
    "implemente",
)


def is_gpt6_or_reasoning_model(model_name: str | None) -> bool:
    """Return True for OpenAI reasoning/GPT-6/GPT-5/o-series models requiring Responses API."""
    lower = (model_name or "").strip().lower()
    return lower.startswith(("gpt-6", "gpt-5", "o1", "o3", "o4"))


def resolve_openai_model(role: LLMRole) -> str:
    """Resolve the best OpenAI model for `role` (GPT-6.3 Astra / 6.2 Sol / 6.1 Terra / 6 Luna).

    Precedence:
    1. Explicit per-role override (`OPENAI_MODEL_<ROLE>`)
    2. Configured tier model (`OPENAI_MODEL_ASTRA|SOL|TERRA|LUNA`)
    3. Fallback `settings.openai_model` or `OPENAI_TIER_DEFAULTS[tier]`
    """
    role_override = (getattr(settings, f"openai_model_{role.value}", "") or "").strip()
    if role_override:
        return role_override

    tier = OPENAI_TIER_MAP.get(role, "sol")
    tier_model = (getattr(settings, f"openai_model_{tier}", "") or "").strip()
    if tier_model:
        return tier_model

    return (
        getattr(settings, "openai_model", "")
        or OPENAI_TIER_DEFAULTS.get(tier, "gpt-6.2-sol")
    )


def get_openai_model_routing_table() -> dict[str, str]:
    """Return the active OpenAI model selected for every LLMRole."""
    return {role.value: resolve_openai_model(role) for role in LLMRole}


def resolve_gemini_model(role: LLMRole) -> str:
    """Resolve the best Gemini model for `role` (Gemini 4 Hydrogen / Gemini 4 Helium)."""
    role_override = (getattr(settings, f"gemini_model_{role.value}", "") or "").strip()
    if role_override:
        return role_override

    tier = GEMINI_TIER_MAP.get(role, "hydrogen")
    if tier == "helium":
        return (
            getattr(settings, "gemini_fast_model", "")
            or getattr(settings, "gemini_model", "")
            or "gemini-4-helium"
        )
    return getattr(settings, "gemini_model", "") or "gemini-4-hydrogen"


def get_gemini_model_routing_table() -> dict[str, str]:
    """Return the active Gemini model selected for every LLMRole."""
    return {role.value: resolve_gemini_model(role) for role in LLMRole}


def select_conversation_role(user_text: str, mode: str = "nerd") -> LLMRole:
    """Choose between GPT-6.2 Sol (`CONVERSATION`) and GPT-6.3 Astra (`DEEP_ANALYSIS`).

    Escalates to `DEEP_ANALYSIS` (GPT-6.3 Astra) when the prompt involves heavy coding,
    architecture, deep scientific/clinical analysis, or long multi-part specifications.
    """
    text = (user_text or "").strip()
    lower = text.lower()
    if any(kw in lower for kw in _DEEP_ANALYSIS_KEYWORDS):
        return LLMRole.DEEP_ANALYSIS
    if "```" in text or (mode == "scientist" and len(text) >= 450):
        return LLMRole.DEEP_ANALYSIS
    return LLMRole.CONVERSATION


def extract_llm_text(message_or_content: Any) -> str:
    """Extract plain text from any LangChain AIMessage, chunk, str, or Responses API block list."""
    content = getattr(message_or_content, "content", message_or_content)
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                item_type = item.get("type")
                if item_type in ("text", "output_text") and item.get("text"):
                    parts.append(str(item["text"]))
                elif item_type is None and "text" in item and item["text"]:
                    parts.append(str(item["text"]))
        return "".join(parts)
    return str(content)

_PLACEHOLDER_KEYS = {"", "sk-placeholder", "change-me", "your-api-key", "placeholder"}

# Lightweight in-process metrics for observability
llm_metrics: dict[str, Counter] = {
    "calls": Counter(),
    "errors": Counter(),
    "fallbacks": Counter(),
}


def get_llm_metrics() -> dict[str, dict[str, int]]:
    """Return a JSON-serializable snapshot of LLM provider counters."""
    return {
        "calls": dict(llm_metrics["calls"]),
        "errors": dict(llm_metrics["errors"]),
        "fallbacks": dict(llm_metrics["fallbacks"]),
    }


def _is_valid_api_key(key: str | None, min_len: int = 10) -> bool:
    """Check whether an API key looks genuinely configured."""
    if not key:
        return False
    stripped = key.strip()
    if stripped.lower() in _PLACEHOLDER_KEYS:
        return False
    if len(stripped) < min_len:
        return False
    return True


def _is_ollama_configured() -> bool:
    """Check if Ollama is configured in settings."""
    provider = (settings.llm_provider or "").strip().lower()
    return bool(settings.ollama_base_url and provider in ("ollama", "auto"))


def _is_openai_configured() -> bool:
    """Check if OpenAI API key is configured and valid."""
    key = settings.openai_api_key
    if not _is_valid_api_key(key):
        return False
    if key.startswith("sk-") and len(key) < 30:
        return False
    return True


def _is_anthropic_configured() -> bool:
    """Check if Anthropic (Claude) API key is configured and valid."""
    return _is_valid_api_key(getattr(settings, "anthropic_api_key", ""), min_len=16)


def _is_gemini_configured() -> bool:
    """Check if Google Gemini API key is configured and valid."""
    return _is_valid_api_key(getattr(settings, "gemini_api_key", ""), min_len=16)


def _is_provider_configured(provider: LLMProvider) -> bool:
    """Return True if the specified provider has valid credentials/config."""
    if provider == LLMProvider.OLLAMA:
        return bool(settings.ollama_base_url)
    if provider == LLMProvider.OPENAI:
        return _is_openai_configured()
    if provider == LLMProvider.ANTHROPIC:
        return _is_anthropic_configured()
    if provider == LLMProvider.GEMINI:
        return _is_gemini_configured()
    return False


def get_configured_providers() -> list[LLMProvider]:
    """Return all providers currently configured in settings."""
    configured: list[LLMProvider] = []
    if _is_ollama_configured():
        configured.append(LLMProvider.OLLAMA)
    if _is_anthropic_configured():
        configured.append(LLMProvider.ANTHROPIC)
    if _is_gemini_configured():
        configured.append(LLMProvider.GEMINI)
    if _is_openai_configured():
        configured.append(LLMProvider.OPENAI)
    return configured


async def check_ollama_health() -> bool:
    """Check if Ollama server is reachable and responding."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{settings.ollama_base_url}/api/tags")
            return response.status_code == 200
    except Exception:
        return False


async def list_ollama_models() -> list[str]:
    """List models available in the Ollama instance."""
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
    """Pull a model in Ollama (download if not present)."""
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
    """Create a ChatOllama instance for the given role."""
    from langchain_community.chat_models import ChatOllama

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
    """Create a task-routed ChatOpenAI instance (GPT-6.3 Astra / 6.2 Sol / 6.1 Terra / 6 Luna)."""
    model = resolve_openai_model(role)
    tokens = MAX_TOKENS_MAP[role] if max_tokens is None else max_tokens

    if is_gpt6_or_reasoning_model(model):
        # OpenAI GPT-6 models require the Responses API for native tool calling,
        # do not accept custom temperature values (default=1 only), and count internal
        # reasoning tokens inside max_output_tokens (so tiny limits like 10–30 must be raised).
        effective_tokens = max(tokens, 320)
        effort = OPENAI_REASONING_EFFORT_MAP.get(role, "low")
        return ChatOpenAI(
            model=model,
            api_key=settings.openai_api_key,
            max_tokens=effective_tokens,
            use_responses_api=True,
            reasoning={"effort": effort},
        )

    temp = TEMPERATURE_MAP[role] if temperature is None else temperature
    return ChatOpenAI(
        model=model,
        temperature=temp,
        api_key=settings.openai_api_key,
        max_tokens=tokens,
    )


def _create_anthropic_llm(
    role: LLMRole,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> BaseChatModel:
    """Create a ChatAnthropic (Claude) instance for the given role."""
    from langchain_anthropic import ChatAnthropic

    if role in _FAST_ROLES:
        model = getattr(settings, "anthropic_fast_model", "claude-3-5-haiku-latest") or "claude-3-5-haiku-latest"
    else:
        model = getattr(settings, "anthropic_model", "claude-3-5-sonnet-latest") or "claude-3-5-sonnet-latest"

    temp = TEMPERATURE_MAP[role] if temperature is None else temperature
    tokens = MAX_TOKENS_MAP[role] if max_tokens is None else max_tokens

    return ChatAnthropic(
        model=model,
        temperature=temp,
        anthropic_api_key=settings.anthropic_api_key,
        max_tokens=tokens,
    )


def _create_gemini_llm(
    role: LLMRole,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> BaseChatModel:
    """Create a task-routed ChatGoogleGenerativeAI instance (Gemini 4 Helium / Hydrogen)."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    model = resolve_gemini_model(role)
    temp = TEMPERATURE_MAP[role] if temperature is None else temperature
    tokens = MAX_TOKENS_MAP[role] if max_tokens is None else max_tokens
    if role == LLMRole.SEARCH:
        req_timeout = 9
    elif role in (LLMRole.DEV_TASK, LLMRole.DEEP_ANALYSIS):
        req_timeout = 35
    else:
        req_timeout = 18

    return ChatGoogleGenerativeAI(
        model=model,
        temperature=temp,
        google_api_key=settings.gemini_api_key,
        max_output_tokens=max(tokens, 256),
        transport="rest",
        timeout=req_timeout,
        max_retries=1,
    )


_PROVIDER_CREATORS = {
    LLMProvider.OLLAMA: _create_ollama_llm,
    LLMProvider.ANTHROPIC: _create_anthropic_llm,
    LLMProvider.GEMINI: _create_gemini_llm,
    LLMProvider.OPENAI: _create_openai_llm,
}


def _parse_provider_name(name: str | None) -> LLMProvider | None:
    """Parse a provider string into an LLMProvider enum value."""
    if not name:
        return None
    normalized = name.strip().lower()
    if normalized in ("claude", "anthropic"):
        return LLMProvider.ANTHROPIC
    if normalized in ("google", "gemini"):
        return LLMProvider.GEMINI
    for p in LLMProvider:
        if p.value == normalized:
            return p
    return None


def _get_fallback_chain() -> list[LLMProvider]:
    """Parse configured fallback order from settings."""
    raw = getattr(settings, "llm_fallback_order", "ollama,anthropic,gemini,openai") or ""
    order: list[LLMProvider] = []
    for part in raw.split(","):
        parsed = _parse_provider_name(part)
        if parsed and parsed != LLMProvider.MOCK and parsed not in order:
            order.append(parsed)
    for default_p in (LLMProvider.OLLAMA, LLMProvider.ANTHROPIC, LLMProvider.GEMINI, LLMProvider.OPENAI):
        if default_p not in order:
            order.append(default_p)
    return order


def get_provider_chain_for_role(role: LLMRole) -> list[LLMProvider]:
    """Compute the ordered list of configured providers to try for a given role.

    Resolution order:
    1. Explicit per-role override (`LLM_PROVIDER_<ROLE>`), if configured
    2. If `settings.llm_provider == "auto"` (and routing enabled): `DEFAULT_ROLE_ROUTING[role]`
    3. If `settings.llm_provider` is an explicit provider (e.g. `ollama`, `anthropic`, `gemini`, `openai`):
       that provider first, followed by other configured providers in `llm_fallback_order`
    4. Fallback: all configured providers in `llm_fallback_order`
    """
    candidates: list[LLMProvider] = []

    # 1. Per-role override
    role_override_raw = getattr(settings, f"llm_provider_{role.value}", "")
    role_override = _parse_provider_name(role_override_raw)
    if role_override and role_override != LLMProvider.MOCK:
        candidates.append(role_override)

    # 2. Global provider mode
    global_mode = (settings.llm_provider or "").strip().lower()
    if global_mode == "auto" and getattr(settings, "llm_routing_enabled", True):
        for p in DEFAULT_ROLE_ROUTING.get(role, _get_fallback_chain()):
            if p not in candidates:
                candidates.append(p)
    else:
        explicit = _parse_provider_name(global_mode)
        if explicit and explicit != LLMProvider.MOCK and explicit not in candidates:
            candidates.append(explicit)
        for p in _get_fallback_chain():
            if p not in candidates:
                candidates.append(p)

    # Filter to only providers that are actually configured
    result: list[LLMProvider] = []
    for p in candidates:
        if p == LLMProvider.OLLAMA:
            # Ollama is only eligible if explicitly selected, in auto mode, or override
            if _is_ollama_configured() or role_override == LLMProvider.OLLAMA:
                result.append(p)
        elif _is_provider_configured(p):
            result.append(p)

    return result


def get_routing_table() -> dict[str, list[str]]:
    """Return the active provider fallback chain for every LLMRole."""
    return {
        role.value: [p.value for p in get_provider_chain_for_role(role)]
        for role in LLMRole
    }


def get_active_provider() -> LLMProvider:
    """Determine which primary LLM provider is currently active.

    Respects explicit `settings.llm_provider` when configured; otherwise selects
    the first configured provider in fallback order, or `LLMProvider.MOCK`.
    """
    global_mode = (settings.llm_provider or "").strip().lower()

    if global_mode == "mock":
        return LLMProvider.MOCK

    explicit = _parse_provider_name(global_mode)
    if explicit == LLMProvider.OLLAMA and _is_ollama_configured():
        return LLMProvider.OLLAMA
    if explicit in (LLMProvider.ANTHROPIC, LLMProvider.GEMINI, LLMProvider.OPENAI):
        if _is_provider_configured(explicit):
            return explicit

    if _is_ollama_configured():
        return LLMProvider.OLLAMA
    if _is_anthropic_configured():
        return LLMProvider.ANTHROPIC
    if _is_gemini_configured():
        return LLMProvider.GEMINI
    if _is_openai_configured():
        return LLMProvider.OPENAI
    return LLMProvider.MOCK


def get_fallback_llms(
    role: LLMRole,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> list[tuple[LLMProvider, BaseChatModel]]:
    """Instantiate all available LLM clients for `role` in priority/fallback order."""
    if (settings.llm_provider or "").strip().lower() == "mock":
        return []

    chain = get_provider_chain_for_role(role)
    instances: list[tuple[LLMProvider, BaseChatModel]] = []
    for provider in chain:
        creator = _PROVIDER_CREATORS.get(provider)
        if creator is None:
            continue
        try:
            llm = creator(role, temperature=temperature, max_tokens=max_tokens)
            instances.append((provider, llm))
        except Exception as e:
            logger.warning(
                "Failed to instantiate %s LLM for role=%s: %s",
                provider.value,
                role.value,
                e,
            )
            llm_metrics["errors"][provider.value] += 1
    return instances


def get_llm(
    role: LLMRole,
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> Optional[BaseChatModel]:
    """Get the primary LLM instance for the given role (with instantiation fallback).

    Returns None if only mock mode is available.
    """
    candidates = get_fallback_llms(role, temperature=temperature, max_tokens=max_tokens)
    if not candidates:
        return None
    return candidates[0][1]


async def invoke_with_fallback(
    role: LLMRole,
    messages: list[Any],
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> tuple[Any, LLMProvider]:
    """Invoke an LLM for `role`, automatically failing over to backup providers on error.

    Returns:
        Tuple of (LLM response object, provider that succeeded).

    Raises:
        RuntimeError: If no real LLM provider is configured or all providers failed.
    """
    candidates = get_fallback_llms(role, temperature=temperature, max_tokens=max_tokens)
    if not candidates:
        raise RuntimeError(f"No LLM provider available for role '{role.value}'")

    last_error: Exception | None = None
    for idx, (provider, llm) in enumerate(candidates):
        if idx > 0:
            llm_metrics["fallbacks"][f"{role.value}->{provider.value}"] += 1
            logger.warning(
                "Failing over role=%s to fallback provider=%s",
                role.value,
                provider.value,
            )
        try:
            llm_metrics["calls"][provider.value] += 1
            model_name = getattr(llm, "model_name", None) or getattr(llm, "model", None)
            if model_name:
                llm_metrics["calls"][f"{provider.value}:{model_name}"] += 1
            response = await llm.ainvoke(messages)
            return response, provider
        except Exception as e:
            last_error = e
            llm_metrics["errors"][provider.value] += 1
            logger.warning(
                "Provider %s failed for role=%s: %s",
                provider.value,
                role.value,
                e,
            )

    raise RuntimeError(
        f"All LLM providers failed for role '{role.value}': {last_error}"
    ) from last_error


async def invoke_with_tools_fallback(
    role: LLMRole,
    messages: list[Any],
    tools: list[Any],
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> tuple[Any, LLMProvider]:
    """Invoke an LLM with bound tools (`llm.bind_tools(tools)`), failing over across providers.

    If a provider does not support `bind_tools` or raises at runtime, automatically
    tries the next configured provider in the chain.
    """
    candidates = get_fallback_llms(role, temperature=temperature, max_tokens=max_tokens)
    if not candidates:
        raise RuntimeError(f"No LLM provider available for tool-calling role '{role.value}'")

    last_error: Exception | None = None
    for idx, (provider, llm) in enumerate(candidates):
        if idx > 0:
            llm_metrics["fallbacks"][f"{role.value}->{provider.value}"] += 1
            logger.warning(
                "Failing over tool-calling role=%s to fallback provider=%s",
                role.value,
                provider.value,
            )
        try:
            llm_metrics["calls"][provider.value] += 1
            model_name = getattr(llm, "model_name", None) or getattr(llm, "model", None)
            if model_name:
                llm_metrics["calls"][f"{provider.value}:{model_name}"] += 1
            if tools and hasattr(llm, "bind_tools"):
                bound = llm.bind_tools(tools)
                response = await bound.ainvoke(messages)
            else:
                response = await llm.ainvoke(messages)
            return response, provider
        except Exception as e:
            last_error = e
            llm_metrics["errors"][provider.value] += 1
            logger.warning(
                "Tool-calling provider %s failed for role=%s: %s",
                provider.value,
                role.value,
                e,
            )

    raise RuntimeError(
        f"All LLM providers failed tool calling for role '{role.value}': {last_error}"
    ) from last_error


async def stream_with_fallback(
    role: LLMRole,
    messages: list[Any],
    temperature: float | None = None,
    max_tokens: int | None = None,
) -> AsyncIterator[tuple[str, LLMProvider]]:
    """Stream text chunks from an LLM for `role` with automatic provider failover.

    Failover occurs cleanly if a provider fails before yielding any chunk.
    """
    candidates = get_fallback_llms(role, temperature=temperature, max_tokens=max_tokens)
    if not candidates:
        raise RuntimeError(f"No LLM provider available for streaming role '{role.value}'")

    last_error: Exception | None = None
    for idx, (provider, llm) in enumerate(candidates):
        if idx > 0:
            llm_metrics["fallbacks"][f"{role.value}->{provider.value}"] += 1
            logger.warning(
                "Failing over stream role=%s to fallback provider=%s",
                role.value,
                provider.value,
            )
        yielded_any = False
        try:
            llm_metrics["calls"][provider.value] += 1
            model_name = getattr(llm, "model_name", None) or getattr(llm, "model", None)
            if model_name:
                llm_metrics["calls"][f"{provider.value}:{model_name}"] += 1
            async for chunk in llm.astream(messages):
                text = extract_llm_text(chunk)
                if text:
                    yielded_any = True
                    yield text, provider
            return
        except Exception as e:
            last_error = e
            llm_metrics["errors"][provider.value] += 1
            logger.warning(
                "Streaming failed on provider %s for role=%s: %s",
                provider.value,
                role.value,
                e,
            )
            if yielded_any:
                # Mid-stream failure: cannot cleanly replay partial output
                raise

    raise RuntimeError(
        f"All LLM providers failed streaming for role '{role.value}': {last_error}"
    ) from last_error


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


def get_search_llm() -> Optional[BaseChatModel]:
    """Get LLM for web search synthesis."""
    return get_llm(LLMRole.SEARCH)


def get_automation_llm() -> Optional[BaseChatModel]:
    """Get LLM for natural-language automation extraction."""
    return get_llm(LLMRole.AUTOMATION)


def get_vision_llm() -> Optional[BaseChatModel]:
    """Get LLM for multimodal images, PDFs, and spreadsheets (GPT-6.1 Terra)."""
    return get_llm(LLMRole.VISION)


def get_deep_analysis_llm() -> Optional[BaseChatModel]:
    """Get flagship LLM for complex coding, architecture & deep science (GPT-6.3 Astra)."""
    return get_llm(LLMRole.DEEP_ANALYSIS)
