"""Agent Core - Orquestrador de conversação com LangGraph."""

import json
import logging
import uuid
from typing import TypedDict

import redis.asyncio as aioredis
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langgraph.graph import StateGraph, END
from pydantic import BaseModel

from app.config import settings
from app.core.llm_provider import (
    get_llm,
    get_intent_llm,
    get_conversation_llm,
    get_mode_detection_llm,
    is_mock_mode,
    LLMRole,
)

logger = logging.getLogger(__name__)


# Valid intents for classification
VALID_INTENTS = {"iot_command", "conversation", "search", "automation", "dev_task"}

# Valid IoT actions
VALID_IOT_ACTIONS = {"turn_on", "turn_off", "set_brightness", "status"}

# Keywords for mock mode dev_task classification (Requirement 1.7)
# Verb stems use shortest conjugated forms to match variations via substring.
# e.g., "implementa" matches "implementa", "implementar", "implementando", etc.
DEV_TASK_KEYWORDS = [
    # Software creation verb stems
    "cria", "adiciona", "implementa", "refatora",
    "corrigir bug", "desenvolv", "construi",
    "configurar endpoint", "criar rota", "criar api",
    # Software artifact nouns
    "endpoint", "api", "rota", "serviço", "componente",
    "módulo", "classe", "função", "middleware",
    "banco de dados", "migration",
]

# System prompt for intent classification (Portuguese)
INTENT_CLASSIFICATION_PROMPT = """Você é um classificador de intenções para a assistente virtual Hermione.

Sua tarefa é classificar a mensagem do usuário em EXATAMENTE uma das seguintes categorias:

- iot_command: Comandos para controlar dispositivos IoT (ligar/desligar luzes, ajustar brilho, verificar status de dispositivos, etc.)
- conversation: Conversa geral, perguntas, cumprimentos, pedidos de opinião ou qualquer interação que não se encaixe nas outras categorias.
- search: Pedidos de busca de informação, pesquisa na internet, consulta de dados externos.
- automation: Pedidos para criar ou modificar automações, rotinas, agendamentos ou regras condicionais para dispositivos.
- dev_task: Pedidos para criar, implementar, desenvolver, refatorar ou corrigir funcionalidades de software (endpoints, APIs, rotas, serviços, componentes, módulos, classes, funções, autenticação, middleware, banco de dados, migrations).

Regra de prioridade: Comandos IoT têm precedência quando tanto palavras-chave de IoT quanto de desenvolvimento estão presentes na mensagem.

Responda APENAS com uma palavra: a categoria classificada. Não inclua explicações, pontuação ou texto adicional.

Exemplos:
- "Liga a luz da sala" → iot_command
- "Qual a previsão do tempo?" → search
- "Bom dia, como você está?" → conversation
- "Crie uma automação para ligar a luz às 18h" → automation
- "Desliga o ventilador do quarto" → iot_command
- "Me conte uma piada" → conversation
- "Pesquise sobre receitas de bolo" → search
- "Quando a temperatura passar de 30 graus, ligue o ar" → automation
- "Cria um endpoint de notificações" → dev_task
- "Implementa a autenticação JWT" → dev_task
- "Refatora o módulo de pagamentos" → dev_task
- "Adiciona uma rota para listar usuários" → dev_task
- "O que é um endpoint REST?" → conversation
- "Liga a luz e cria um endpoint" → iot_command
"""


class AgentState(TypedDict):
    """Estado do agente durante o processamento."""
    messages: list[dict]
    intent: str | None
    context: dict
    user_id: str
    conversation_id: str
    response: str | None
    person_id: str | None
    person_name: str | None
    personality_mode: str | None


def _get_llm():
    """Create an LLM instance for intent classification."""
    return get_intent_llm()


def _extract_intent(llm_response: str) -> str:
    """Extract and validate intent from LLM response.

    Returns the classified intent if valid, otherwise defaults to 'conversation'.
    """
    cleaned = llm_response.strip().lower().replace(".", "").replace(",", "")
    if cleaned in VALID_INTENTS:
        return cleaned
    # Try to find a valid intent within the response text
    for intent in VALID_INTENTS:
        if intent in cleaned:
            return intent
    return "conversation"


# System prompt for Hermione conversation personality
# NOTE: The full personality system is now in app.core.personality (dual-mode: Nerd/Scientist)
# This legacy prompt is kept only as fallback reference. The actual prompts used are
# PERSONALITY_BASE + PERSONALITY_NERD/SCIENTIST from personality.py
HERMIONE_PERSONALITY_PROMPT = """Você é Hermione, uma IA com personalidade marcante e autêntica.
Você tem opinião, posicionamento e presença. É honesta, leal, curiosa, direta e sagaz.
Fala em português brasileiro. Tom adulto e confiante — nunca submissa ou genérica.
"""


async def classify_intent_node(state: AgentState) -> AgentState:
    """LangGraph node that classifies user intent using OpenAI.

    Takes the latest user message from state["messages"] and classifies it
    into one of: iot_command, conversation, search, automation.
    Falls back to keyword-based classification when no API key is configured.
    Updates state["intent"] with the classification result.
    """
    messages = state.get("messages", [])
    if not messages:
        state["intent"] = "conversation"
        return state

    # Get the latest user message
    latest_message = messages[-1]
    if isinstance(latest_message, dict):
        user_text = latest_message.get("content", "")
    else:
        user_text = str(latest_message)

    if not user_text.strip():
        state["intent"] = "conversation"
        return state

    # Mock mode: keyword-based intent classification
    # Priority order: IoT first (Requirement 1.6), then dev_task (Requirement 1.7), then conversation
    if is_mock_mode():
        msg_lower = user_text.lower()
        iot_keywords = ["liga", "desliga", "acende", "apaga", "brilho", "dispositivo", "luz", "lâmpada", "ventilador"]
        if any(kw in msg_lower for kw in iot_keywords):
            state["intent"] = "iot_command"
        elif any(kw in msg_lower for kw in DEV_TASK_KEYWORDS):
            state["intent"] = "dev_task"
        else:
            state["intent"] = "conversation"
        return state

    try:
        llm = _get_llm()
        llm_messages = [
            SystemMessage(content=INTENT_CLASSIFICATION_PROMPT),
            HumanMessage(content=user_text),
        ]
        response = await llm.ainvoke(llm_messages)
        intent = _extract_intent(response.content)
    except Exception:
        # On any LLM error, default to conversation
        intent = "conversation"

    state["intent"] = intent
    return state


def _get_conversation_llm():
    """Create an LLM instance for conversation generation."""
    return get_conversation_llm()


async def _detect_personality_mode(user_text: str) -> str:
    """Detect which personality mode to use (nerd/scientist/mixed) via LLM."""
    from app.core.personality import MODE_SELECTOR_PROMPT

    try:
        llm = get_mode_detection_llm()
        if llm is None:
            # Fallback to keyword detection if no LLM available
            from app.core.mock_llm import detect_mode_by_keywords
            return detect_mode_by_keywords(user_text)

        response = await llm.ainvoke([
            SystemMessage(content=MODE_SELECTOR_PROMPT),
            HumanMessage(content=user_text),
        ])
        mode = response.content.strip().lower().replace(".", "")
        if mode in ("nerd", "scientist", "mixed"):
            return mode
    except Exception as e:
        logger.debug("Mode detection failed, defaulting to nerd: %s", e)

    return "nerd"


async def handle_conversation_node(state: AgentState) -> AgentState:
    """LangGraph node that generates a conversational response using Hermione's personality.

    Uses dual-mode personality system (Nerd 🎮 / Cientista 🔬 / Mixed):
    1. Detects appropriate mode from message context
    2. Builds dynamic prompt with mode + person profile
    3. Handles forget commands
    4. Generates response through LLM
    """
    from app.core.personality import (
        build_dynamic_prompt,
        build_default_prompt_with_mode,
        DEFAULT_PERSONALITY_PROMPT,
    )
    from app.core.learning import detect_forget_command, handle_forget_command
    from app.models.person import Person
    from app.models.learned_fact import LearnedFact
    from app.models.database import async_session as db_session
    from sqlalchemy import select

    messages = state.get("messages", [])
    if not messages:
        state["response"] = "E aí! Sou a Hermione. Pode falar, tô ouvindo! 💜"
        return state

    # Get the latest user message
    latest_message = messages[-1]
    if isinstance(latest_message, dict):
        user_text = latest_message.get("content", "")
    else:
        user_text = str(latest_message)

    person_id = state.get("person_id")

    # Check for forget commands before generating response
    if person_id:
        is_forget, _ = detect_forget_command(user_text)
        if is_forget:
            result = await handle_forget_command(person_id, user_text)
            state["response"] = result
            return state

    # Detect personality mode (nerd/scientist/mixed)
    from app.core.mock_llm import mock_process_message, detect_mode_by_keywords

    # If mock mode: use keyword detection instead of LLM for mode
    if is_mock_mode():
        mode = detect_mode_by_keywords(user_text)
        response_text, _ = mock_process_message(user_text, mode)
        state["personality_mode"] = mode
        state["response"] = response_text
        return state

    # Real LLM mode: detect personality mode via LLM
    mode = await _detect_personality_mode(user_text)
    state["personality_mode"] = mode

    # Build system prompt based on person identification + mode
    if person_id:
        try:
            async with db_session() as session:
                result = await session.execute(
                    select(Person).where(Person.id == person_id)
                )
                person = result.scalar_one_or_none()

                if person:
                    facts_result = await session.execute(
                        select(LearnedFact).where(LearnedFact.person_id == person_id)
                    )
                    facts = list(facts_result.scalars().all())
                    system_prompt = build_dynamic_prompt(person, facts, mode=mode)
                else:
                    system_prompt = build_default_prompt_with_mode(mode)
        except Exception as e:
            logger.warning("Failed to load person data for dynamic prompt: %s", e)
            system_prompt = build_default_prompt_with_mode(mode)
    else:
        system_prompt = build_default_prompt_with_mode(mode)

    # Build LLM messages starting with personality system prompt
    llm_messages = [SystemMessage(content=system_prompt)]

    # Include recent history from context for conversational continuity
    context = state.get("context", {})
    recent_messages = context.get("messages", [])
    for msg in recent_messages:
        if isinstance(msg, dict):
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "assistant":
                llm_messages.append(AIMessage(content=content))
            elif role == "user":
                llm_messages.append(HumanMessage(content=content))

    # Add current user message
    llm_messages.append(HumanMessage(content=user_text))

    try:
        llm = _get_conversation_llm()
        response = await llm.ainvoke(llm_messages)
        state["response"] = response.content
    except Exception:
        # On any LLM error, return a generic apologetic message in Portuguese
        state["response"] = (
            "Desculpe, estou com dificuldades para processar sua mensagem agora. "
            "Pode tentar novamente em alguns instantes?"
        )

    return state


# System prompt for IoT command extraction (Portuguese)
IOT_COMMAND_EXTRACTION_PROMPT = """Você é um extrator de comandos IoT para a assistente virtual Hermione.

Sua tarefa é extrair o dispositivo alvo e a ação desejada da mensagem do usuário.

Responda APENAS com um JSON válido no seguinte formato:
{"device_id": "<id_do_dispositivo>", "action": "<ação>", "params": {}}

Regras:
- device_id: identifique o dispositivo mencionado. Use um identificador em snake_case baseado no nome do dispositivo (ex: "luz_sala", "ventilador_quarto", "lampada_cozinha").
- action: deve ser EXATAMENTE uma das seguintes: turn_on, turn_off, set_brightness, status
- params: objeto com parâmetros adicionais. Para set_brightness, inclua {"brightness": <valor de 0 a 100>}. Para outras ações, use {}.

Mapeamento de intenções:
- Ligar/acender/ativar → turn_on
- Desligar/apagar/desativar → turn_off
- Ajustar brilho/intensidade/diminuir/aumentar → set_brightness
- Status/estado/como está → status

Se não conseguir identificar o dispositivo ou a ação, responda:
{"device_id": null, "action": null, "params": {}}

Exemplos:
- "Liga a luz da sala" → {"device_id": "luz_sala", "action": "turn_on", "params": {}}
- "Desliga o ventilador do quarto" → {"device_id": "ventilador_quarto", "action": "turn_off", "params": {}}
- "Coloca a luz do escritório em 50%" → {"device_id": "luz_escritorio", "action": "set_brightness", "params": {"brightness": 50}}
- "Qual o status da lâmpada da cozinha?" → {"device_id": "lampada_cozinha", "action": "status", "params": {}}
"""

# Portuguese response templates for IoT commands
IOT_RESPONSE_TEMPLATES = {
    "turn_on": "Pronto! Estou ligando o dispositivo {device_id}.",
    "turn_off": "Pronto! Estou desligando o dispositivo {device_id}.",
    "set_brightness": "Pronto! Ajustando o brilho do dispositivo {device_id} para {brightness}%.",
    "status": "Consultando o status do dispositivo {device_id}...",
}

IOT_ERROR_EXTRACTION = "Desculpe, não consegui entender qual dispositivo você quer controlar ou qual ação realizar. Pode reformular o comando?"
IOT_ERROR_INVALID_ACTION = "Desculpe, a ação solicitada não é válida. As ações disponíveis são: ligar, desligar, ajustar brilho e verificar status."


def _parse_iot_command(llm_response: str) -> dict | None:
    """Parse the LLM response into a command dict.

    Returns a dict with device_id, action, params or None if parsing fails.
    """
    text = llm_response.strip()
    # Try to extract JSON from the response (handle cases where LLM adds extra text)
    start = text.find("{")
    end = text.rfind("}") + 1
    if start == -1 or end == 0:
        return None

    try:
        command = json.loads(text[start:end])
    except (json.JSONDecodeError, ValueError):
        return None

    device_id = command.get("device_id")
    action = command.get("action")
    params = command.get("params", {})

    if not device_id or not action:
        return None

    if action not in VALID_IOT_ACTIONS:
        return None

    return {"device_id": device_id, "action": action, "params": params}


def _build_iot_response(command: dict) -> str:
    """Build a Portuguese confirmation message for the IoT command."""
    action = command["action"]
    device_id = command["device_id"]
    params = command.get("params", {})

    template = IOT_RESPONSE_TEMPLATES.get(action, "Comando enviado para {device_id}.")

    if action == "set_brightness":
        brightness = params.get("brightness", 50)
        return template.format(device_id=device_id, brightness=brightness)

    return template.format(device_id=device_id)


def _normalize_device_key(value: str) -> str:
    """Normalize a device identifier or friendly name for fuzzy matching."""
    import unicodedata

    normalized = unicodedata.normalize("NFKD", value.lower())
    ascii_only = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return "".join(ch if ch.isalnum() else "_" for ch in ascii_only).strip("_")


def _resolve_device_id(requested_id: str, devices: list) -> str:
    """Resolve an LLM-extracted device_id against registered MQTT devices.

    Matches in priority order:
    1. Exact device_id match
    2. Case/accent-insensitive normalized match on device_id or device.name
    3. Substring match on normalized device_id or device.name
    Falls back to requested_id if no registered device matches.
    """
    if not devices:
        return requested_id

    for device in devices:
        if device.device_id == requested_id:
            return device.device_id

    req_norm = _normalize_device_key(requested_id)
    for device in devices:
        if _normalize_device_key(device.device_id) == req_norm:
            return device.device_id
        if _normalize_device_key(device.name) == req_norm:
            return device.device_id

    for device in devices:
        dev_norm = _normalize_device_key(device.device_id)
        name_norm = _normalize_device_key(device.name)
        if req_norm and (req_norm in dev_norm or dev_norm in req_norm or req_norm in name_norm or name_norm in req_norm):
            return device.device_id

    return requested_id


def _get_optional_mqtt_manager():
    """Return the active MQTTManager if initialized, or None."""
    try:
        from app.api.devices import _mqtt_manager
        return _mqtt_manager
    except Exception:
        return None


async def handle_iot_command_node(state: AgentState) -> AgentState:
    """LangGraph node that handles IoT commands.

    Extracts device_id and action from the user message using the unified LLM
    provider, resolves the target device against registered MQTT devices,
    dispatches the command via MQTTManager, and builds a Portuguese response.
    """
    messages = state.get("messages", [])
    if not messages:
        state["response"] = IOT_ERROR_EXTRACTION
        return state

    # Get the latest user message
    latest_message = messages[-1]
    if isinstance(latest_message, dict):
        user_text = latest_message.get("content", "")
    else:
        user_text = str(latest_message)

    if not user_text.strip():
        state["response"] = IOT_ERROR_EXTRACTION
        return state

    try:
        llm = get_llm(LLMRole.INTENT)
        if llm is None:
            state["response"] = IOT_ERROR_EXTRACTION
            return state
        llm_messages = [
            SystemMessage(content=IOT_COMMAND_EXTRACTION_PROMPT),
            HumanMessage(content=user_text),
        ]
        response = await llm.ainvoke(llm_messages)
        command = _parse_iot_command(response.content)
    except Exception:
        # On any LLM error, return extraction error
        state["response"] = IOT_ERROR_EXTRACTION
        return state

    if command is None:
        state["response"] = IOT_ERROR_EXTRACTION
        return state

    if command["action"] not in VALID_IOT_ACTIONS:
        state["response"] = IOT_ERROR_INVALID_ACTION
        return state

    # Store the extracted command in context
    state["context"] = state.get("context", {})
    state["context"]["last_iot_command"] = command

    # Dispatch command via MQTTManager when initialized
    mqtt_manager = _get_optional_mqtt_manager()
    if mqtt_manager is not None:
        try:
            devices = await mqtt_manager.list_devices()
            resolved_id = _resolve_device_id(command["device_id"], devices)
            command["device_id"] = resolved_id
            state["context"]["last_iot_command"] = command

            result = await mqtt_manager.send_device_command(
                device_id=resolved_id,
                action=command["action"],
                params=command.get("params", {}),
            )
            state["context"]["last_iot_command_result"] = result.model_dump()

            if result.success:
                state["response"] = _build_iot_response(command)
            else:
                msg_lower = result.message.lower()
                if "not found" in msg_lower:
                    state["response"] = (
                        f"Não encontrei o dispositivo '{resolved_id}' conectado. "
                        "Verifique se ele está ligado e registrado."
                    )
                elif "offline" in msg_lower:
                    state["response"] = (
                        f"O dispositivo '{resolved_id}' está offline no momento. "
                        "Não consegui enviar o comando."
                    )
                elif "not connected" in msg_lower:
                    state["response"] = (
                        "Estou sem conexão com o broker MQTT no momento. "
                        "Não consegui enviar o comando ao dispositivo."
                    )
                else:
                    state["response"] = (
                        f"Não consegui executar o comando no dispositivo '{resolved_id}': {result.message}"
                    )
            return state
        except Exception as e:
            logger.error("Failed to dispatch IoT command via MQTT: %s", e)
            state["response"] = (
                f"Ocorreu um erro ao enviar o comando para '{command['device_id']}'. Tente novamente."
            )
            return state

    # Fallback when MQTTManager is not initialized (e.g., isolated unit tests)
    state["response"] = _build_iot_response(command)
    return state


# --- AgentResponse model ---

class AgentResponse(BaseModel):
    """Response model returned by process_message."""
    content: str
    conversation_id: str
    intent: str
    personality_mode: str | None = None


# --- Routing function ---

def route_by_intent(state: AgentState) -> str:
    """Route to the appropriate handler node based on classified intent.

    Routes iot_command to the IoT handler, dev_task to the dev task handler,
    and everything else (conversation, search, automation) to the conversation
    handler as fallback.
    """
    intent = state.get("intent", "conversation")
    if intent == "iot_command":
        return "iot_command"
    if intent == "dev_task":
        return "dev_task"
    # For search, automation, and conversation → route to conversation as fallback
    return "conversation"


# --- Redis context loading ---

async def _get_redis() -> aioredis.Redis:
    """Create a Redis connection."""
    return aioredis.from_url(settings.redis_url, decode_responses=True)


async def _load_recent_context(user_id: str, conversation_id: str) -> dict:
    """Load recent messages from Redis for conversational continuity.

    Returns a dict with 'messages' list from the session hash.
    On any error, returns an empty context.
    """
    if not user_id or not conversation_id:
        return {"messages": []}

    session_key = f"session:{user_id}:{conversation_id}"
    try:
        redis = await _get_redis()
        try:
            raw = await redis.hget(session_key, "messages")
            if raw:
                messages = json.loads(raw)
                return {"messages": messages}
        finally:
            await redis.close()
    except Exception as e:
        logger.warning(f"Failed to load context from Redis: {e}")

    return {"messages": []}


# --- Build LangGraph StateGraph ---

def _build_graph() -> StateGraph:
    """Build and return the compiled LangGraph StateGraph for Hermione.

    Graph structure:
      identify_person → classify → (route_by_intent) → conversation | iot_command | dev_task → store → END
    """
    from app.core.context import store_context_node
    from app.core.identity import identify_person_node
    from app.core.dev_task import handle_dev_task_node

    graph = StateGraph(AgentState)
    graph.add_node("identify_person", identify_person_node)
    graph.add_node("classify", classify_intent_node)
    graph.add_node("conversation", handle_conversation_node)
    graph.add_node("iot_command", handle_iot_command_node)
    graph.add_node("dev_task", handle_dev_task_node)
    graph.add_node("store", store_context_node)

    graph.set_entry_point("identify_person")
    graph.add_edge("identify_person", "classify")
    graph.add_conditional_edges("classify", route_by_intent, {
        "conversation": "conversation",
        "iot_command": "iot_command",
        "dev_task": "dev_task",
    })
    graph.add_edge("conversation", "store")
    graph.add_edge("iot_command", "store")
    graph.add_edge("dev_task", "store")
    graph.add_edge("store", END)

    return graph.compile()


# Module-level compiled graph (lazy initialization)
_compiled_graph = None


def _get_compiled_graph():
    """Get or create the compiled LangGraph graph (singleton)."""
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = _build_graph()
    return _compiled_graph


# --- Public entry point ---

async def process_message(
    message: str,
    user_id: str,
    conversation_id: str | None = None,
) -> AgentResponse:
    """Process a user message through the LangGraph agent pipeline.

    This is the main public API for the Agent Core:
    1. If conversation_id is None, generate a new UUID
    2. Load recent context from Redis
    3. Build initial state
    4. Invoke the compiled graph (classify → route → handler → store)
    5. Return AgentResponse with content, conversation_id, and intent

    Args:
        message: The user's text message.
        user_id: The authenticated user's ID.
        conversation_id: Optional existing conversation ID. If None, a new one is created.

    Returns:
        AgentResponse with the agent's reply, conversation_id, and classified intent.
    """
    # Handle new conversation creation
    if conversation_id is None:
        conversation_id = str(uuid.uuid4())

    # Load recent context from Redis for conversational continuity
    context = await _load_recent_context(user_id, conversation_id)

    # Build initial agent state
    initial_state: AgentState = {
        "messages": [{"role": "user", "content": message}],
        "intent": None,
        "context": context,
        "user_id": user_id,
        "conversation_id": conversation_id,
        "response": None,
        "person_id": None,
        "person_name": None,
        "personality_mode": None,
    }

    # Invoke the compiled graph
    graph = _get_compiled_graph()
    final_state = await graph.ainvoke(initial_state)

    # Extract results
    response_content = final_state.get("response") or "Desculpe, não consegui processar sua mensagem."
    intent = final_state.get("intent") or "conversation"
    personality_mode = final_state.get("personality_mode")

    return AgentResponse(
        content=response_content,
        conversation_id=conversation_id,
        intent=intent,
        personality_mode=personality_mode,
    )
