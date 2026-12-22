"""Agent Core - Orquestrador de conversação com LangGraph."""

from collections.abc import AsyncIterator
import asyncio
import json
import logging
import uuid
from typing import Any, TypedDict

import redis.asyncio as aioredis
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from langgraph.graph import StateGraph, END
from pydantic import BaseModel, Field

from app.config import settings
from app.core.llm_provider import (
    extract_llm_text,
    get_deep_analysis_llm,
    get_llm,
    get_intent_llm,
    get_conversation_llm,
    get_mode_detection_llm,
    invoke_with_fallback,
    is_mock_mode,
    select_conversation_role,
    stream_with_fallback,
    LLMRole,
)
from app.core.react_agent import run_react_loop, supports_tool_calling
from app.core.tool_registry import ToolContext, ToolExecutionEvent, default_tool_registry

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


class AgentState(TypedDict, total=False):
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
    tool_calls: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]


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

    # URLs, self-training/knowledge requests, nutrition/trained-domain questions, and personal-assistant
    # requests must ALWAYS run through the conversational ReAct agent so Hermione checks her
    # Cloud-Trained Knowledge FIRST and only calls `web_search` (Gemini) if insufficient!
    from app.core.nutrition_kb import is_nutrition_query

    msg_lower_check = user_text.lower()

    # Fast-path for short greetings / acknowledgements (avoids an extra LLM call)
    cleaned_greeting = msg_lower_check.strip(" !?.,")
    if cleaned_greeting in {
        "oi", "ola", "olá", "e ai", "e aí", "bom dia", "boa tarde", "boa noite",
        "tudo bem", "oi hermione", "olá hermione", "obrigado", "obrigada", "valeu", "ok",
    }:
        state["intent"] = "conversation"
        return state
    if (
        "http://" in msg_lower_check
        or "https://" in msg_lower_check
        or is_nutrition_query(user_text)
        or any(
            kw in msg_lower_check
            for kw in (
                "que você treinou",
                "que voce treinou",
                "no seu treinamento",
                "consuma essa",
                "consuma esse",
                "aprenda sobre",
                "aprenda esse",
                "aprenda essa",
                "estude essa",
                "estude esse",
                "base de conhecimento",
                "base de dados",
                "compor sua base",
                "alimentar sua base",
                "salvar na base",
                "leia esse link",
                "acesse esse link",
                "minha agenda",
                "na agenda",
                "meus compromissos",
                "compromisso",
                "horário livre",
                "horario livre",
                "minhas tarefas",
                "criar tarefa",
                "nova tarefa",
                "lembrete",
                "me lembre",
                "lembre-me",
                "minhas notas",
                "lista de compras",
                "meus e-mails",
                "meus emails",
                "meu gmail",
                "e-mails não lidos",
                "emails não lidos",
                "briefing",
                "o que tenho hoje",
                "o que tenho amanhã",
                "o que tenho amanha",
                "o que tenho essa semana",
            )
        )
    ):
        state["intent"] = "conversation"
        return state

    # Fast-path for short greetings / acknowledgements (avoids an extra LLM call)
    cleaned_greeting = msg_lower_check.strip(" !?.,")
    if cleaned_greeting in {
        "oi", "ola", "olá", "e ai", "e aí", "bom dia", "boa tarde", "boa noite",
        "tudo bem", "oi hermione", "olá hermione", "obrigado", "obrigada", "valeu", "ok",
    }:
        state["intent"] = "conversation"
        return state

    # Mock mode: keyword-based intent classification
    # Priority: explicit automation → IoT (Requirement 1.6) → dev_task (Requirement 1.7) → search → conversation
    if is_mock_mode():
        msg_lower = user_text.lower()
        automation_keywords = [
            "rotina", "automação", "automacao", "agendamento",
            "todo dia às", "todos os dias às",
        ]
        iot_keywords = ["liga", "desliga", "acende", "apaga", "brilho", "dispositivo", "luz", "lâmpada", "ventilador"]
        search_keywords = [
            "pesquise", "pesquisar", "buscar na internet", "busca na web",
            "procure sobre", "previsão do tempo", "cotação do",
        ]
        if any(kw in msg_lower for kw in automation_keywords):
            state["intent"] = "automation"
        elif any(kw in msg_lower for kw in iot_keywords):
            state["intent"] = "iot_command"
        elif any(kw in msg_lower for kw in DEV_TASK_KEYWORDS):
            state["intent"] = "dev_task"
        elif any(kw in msg_lower for kw in search_keywords):
            state["intent"] = "search"
        else:
            state["intent"] = "conversation"
        return state

    # Fast-path for short greetings / acknowledgements (avoids an extra LLM call)
    cleaned_greeting = msg_lower_check.strip(" !?.,")
    if cleaned_greeting in {
        "oi", "ola", "olá", "e ai", "e aí", "bom dia", "boa tarde", "boa noite",
        "tudo bem", "oi hermione", "olá hermione", "obrigado", "obrigada", "valeu", "ok",
    }:
        state["intent"] = "conversation"
        return state

    try:
        llm = _get_llm()
        llm_messages = [
            SystemMessage(content=INTENT_CLASSIFICATION_PROMPT),
            HumanMessage(content=user_text),
        ]
        response = await llm.ainvoke(llm_messages)
        intent = _extract_intent(extract_llm_text(response))
    except Exception:
        # On any LLM error, default to conversation
        intent = "conversation"

    state["intent"] = intent
    return state


def _get_conversation_llm():
    """Create an LLM instance for conversation generation."""
    return get_conversation_llm()


async def _detect_personality_mode(user_text: str) -> str:
    """Detect which personality mode to use (nerd/scientist/mixed), with zero-LLM fast-path."""
    from app.core.nutrition_kb import is_nutrition_query
    from app.core.personality import MODE_SELECTOR_PROMPT

    lower = (user_text or "").strip().lower()
    if not lower:
        return "nerd"

    # Zero-latency deterministic fast-paths for unambiguous domains
    if is_nutrition_query(user_text) or "```" in user_text:
        return "scientist"
    if any(kw in lower for kw in ("flamengo", "mengão", "mengao")) or lower.strip(" !?.,") in {
        "oi", "ola", "olá", "bom dia", "boa tarde", "boa noite", "tudo bem", "obrigado", "obrigada", "valeu",
    }:
        return "nerd"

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
        mode = extract_llm_text(response).strip().lower().replace(".", "")
        if mode in ("nerd", "scientist", "mixed"):
            return mode
    except Exception as e:
        logger.debug("Mode detection failed, defaulting to nerd: %s", e)

    return "nerd"


def _build_agent_tools_prompt() -> str:
    """Build live date-aware agentic instructions for the ReAct tool-calling loop."""
    from app.core.search import _format_current_date_br

    current_dt = _format_current_date_br()
    return (
        f"\n\n[MODO AGENTE COM FERRAMENTAS — DATA ATUAL: {current_dt}]:\n"
        "Você é uma IA agente conectada ao mundo real com ferramentas ativas:\n"
        "- Internet em tempo real: `web_search` (Google News + DuckDuckGo Web + Bing News + Wikipedia) e `aprender_url` (lê qualquer página/wiki).\n"
        "- Base de Conhecimento RAG: `aprender_url`, `aprender_conteudo`, `consultar_conhecimento`, `listar_conhecimentos`, `esquecer_conhecimento`.\n"
        "- Agenda & Produtividade: `list_tasks`, `create_task`, `complete_task`, `list_reminders`, `create_reminder`, `snooze_or_cancel_reminder`, `save_note_or_list`, `list_notes` (Agenda interna sempre ativa) e `listar_eventos`, `verificar_horarios_livres`, `criar_evento`, `atualizar_evento`, `cancelar_evento` (Google Calendar).\n"
        "- E-mails (Gmail): `buscar_emails`, `ler_email`, `resumir_nao_lidos`, `criar_rascunho_email`, `enviar_email`.\n"
        "- Memória pessoal & Briefing: `salvar_memoria`, `buscar_memoria`, `esquecer_memoria`, `gerar_briefing_agora`, `configurar_briefing_matinal`.\n"
        "- IoT, Nutrição & Sistema: `list_iot_devices`, `read_iot_sensors`, `control_iot_device`, `create_iot_routine`, `search_food_nutrition`, `find_food_substitutions`, `evaluate_meal_nutrition`, `calculate_clinical_anthropometrics`, `get_current_datetime`, `calculate_math`.\n\n"
        "REGRAS OBRIGATÓRIAS DE EXECUÇÃO:\n"
        "1. PRIORIDADE DE CONHECIMENTO (TREINADO -> GEMINI WEB): Sempre que o assunto estiver no bloco [CONHECIMENTO TREINADO NA NUVEM — FONTE PREFERENCIAL] (ou via `consultar_conhecimento` / tabelas TACO-TBCA), use esse conhecimento como FONTE PRINCIPAL. Caso o conhecimento treinado não tenha o assunto ou seja INSUFICIENTE/INCOMPLETO para responder com precisão, chame `web_search` imediatamente para buscar na internet (sintetizado com Gemini).\n"
        "2. NUNCA diga que seu treinamento terminou em outubro de 2023 ou que você não tem acesso à internet/dados em tempo real! Para notícias, resultados de jogos, cotações, clima ou qualquer dado atual ausente da base treinada, chame `web_search` imediatamente.\n"
        "3. Quando o usuário enviar uma URL/link ou pedir para consumir/estudar/aprender uma página ou wiki, chame `aprender_url` (max_pages=3 para wikis).\n"
        "4. Quando o usuário pedir para buscar artigos na internet para compor/treinar sua base de dados/conhecimento, chame `web_search` primeiro e depois chame `aprender_url` em 1 ou 2 URLs relevantes retornadas (ou `aprender_conteudo` com síntese estruturada) para salvar de verdade na Base de Conhecimento!\n"
        "5. Quando o usuário perguntar sobre 'minha agenda', 'compromissos', 'o que tenho hoje/essa semana' ou pedir para agendar algo, SEMPRE consulte `list_tasks` e `list_reminders` (Agenda interna da Hermione) ALÉM de `listar_eventos` (Google Calendar). Se o Google Calendar ainda não estiver conectado, apresente normalmente as tarefas e lembretes internos da Hermione, ofereça agendar via `create_reminder`/`create_task` e avise brevemente que o Google Calendar pode ser conectado em Configurações → Integrações.\n"
        "6. Quando o usuário compartilhar preferências ou rotinas pessoais, salve com `salvar_memoria`."
    )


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

    from app.core.knowledge_service import retrieve_knowledge_context_for_prompt
    from app.core.memory_service import compute_embedding, retrieve_memory_context_for_prompt
    from app.core.nutrition_kb import retrieve_nutrition_context

    async def _load_person_prompt(selected_mode: str) -> str:
        if not person_id:
            return build_default_prompt_with_mode(selected_mode)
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
                    return build_dynamic_prompt(person, facts, mode=selected_mode)
        except Exception as e:
            logger.warning("Failed to load person data for dynamic prompt: %s", e)
        return build_default_prompt_with_mode(selected_mode)

    # Run mode detection and single query embedding in parallel
    mode, query_emb = await asyncio.gather(
        _detect_personality_mode(user_text),
        compute_embedding(user_text),
    )
    state["personality_mode"] = mode

    # Run person prompt load + Personal RAG + Cloud Knowledge RAG in parallel (reusing 1 embedding)
    user_id = state.get("user_id")
    system_prompt, memory_ctx, knowledge_ctx = await asyncio.gather(
        _load_person_prompt(mode),
        retrieve_memory_context_for_prompt(user_id, user_text, query_embedding=query_emb),
        retrieve_knowledge_context_for_prompt(user_id, user_text, query_embedding=query_emb),
    )

    # Inject curated nutrition references when the query involves clinical/sports nutrition
    nutrition_ctx = retrieve_nutrition_context(user_text)
    if nutrition_ctx:
        system_prompt = system_prompt + nutrition_ctx
    if memory_ctx:
        system_prompt = system_prompt + memory_ctx
    if knowledge_ctx:
        system_prompt = system_prompt + knowledge_ctx

    # When ReAct tools are available, remind Hermione she can chain multiple tools
    if default_tool_registry.list_tools():
        system_prompt = system_prompt + _build_agent_tools_prompt()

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
        conv_role = select_conversation_role(user_text, mode=mode)
        if conv_role == LLMRole.DEEP_ANALYSIS:
            llm = get_deep_analysis_llm() or _get_conversation_llm()
        else:
            llm = _get_conversation_llm()
        if llm is None:
            raise RuntimeError("No conversation LLM configured")

        active_model_name = getattr(llm, "model_name", None) or getattr(llm, "model", None)
        if active_model_name:
            state["context"] = state.get("context", {})
            state["context"]["llm_model"] = str(active_model_name)

        if supports_tool_calling(llm) and default_tool_registry.list_tools():
            tool_ctx = ToolContext(
                user_id=state.get("user_id", ""),
                conversation_id=state.get("conversation_id", ""),
                person_id=state.get("person_id"),
                person_name=state.get("person_name"),
            )
            try:
                react_result = await run_react_loop(
                    llm_messages,
                    context=tool_ctx,
                    registry=default_tool_registry,
                    llm=llm,
                )
                state["response"] = react_result.content
                serialized_events = [e.model_dump(mode="json") for e in react_result.tool_events]
                state["tool_calls"] = serialized_events
                state["pending_approvals"] = list(react_result.pending_approvals)
                state["context"] = state.get("context", {})
                state["context"]["tool_calls"] = serialized_events
                state["context"]["pending_approvals"] = list(react_result.pending_approvals)
                if react_result.provider:
                    state["context"]["llm_provider"] = react_result.provider
                return state
            except Exception as react_err:
                logger.warning(
                    "ReAct tool loop failed, falling back to direct LLM invocation: %s",
                    react_err,
                )

        try:
            response = await llm.ainvoke(llm_messages)
            state["response"] = extract_llm_text(response)
        except Exception as primary_err:
            logger.warning(
                "Primary LLM failed for role=%s, attempting automatic provider fallback: %s",
                conv_role.value,
                primary_err,
            )
            response, fallback_provider = await invoke_with_fallback(conv_role, llm_messages)
            state["context"] = state.get("context", {})
            state["context"]["llm_provider"] = fallback_provider.value
            state["response"] = extract_llm_text(response)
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
        command = _parse_iot_command(extract_llm_text(response))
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
    mood: str = "neutral"
    tool_calls: list[dict[str, Any]] = Field(default_factory=list)
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)


def infer_response_mood(
    content: str,
    *,
    tool_calls: list[dict[str, Any]] | None = None,
    pending_approvals: list[dict[str, Any]] | None = None,
) -> str:
    """Infer an optional emotional `mood` tag (neutral|happy|sad|angry|thinking)
    for Hermione's avatar and Windows desktop mascot (RF-12)."""
    if pending_approvals:
        return "thinking"

    calls = tool_calls or []
    error_count = sum(1 for c in calls if c.get("status") in ("error", "failed"))
    if error_count >= 2:
        return "angry"
    if error_count == 1:
        return "sad"

    lower = (content or "").lower()
    if any(
        kw in lower
        for kw in (
            "falha crítica",
            "erro crítico",
            "bloqueado por segurança",
            "sem conexão com o broker",
        )
    ):
        return "angry"
    if any(
        kw in lower
        for kw in (
            "desculpe, não consegui",
            "não consegui",
            "estou com dificuldades",
            "está offline",
            "não encontrei o dispositivo",
            "falhou",
            "cancelada",
        )
    ):
        return "sad"
    if any(
        kw in lower
        for kw in (
            "pronto!",
            "criado com sucesso",
            "salvo",
            "agendado",
            "concluído",
            "confirmada",
            "parabéns",
            "sucesso",
            "✅",
            "🎉",
        )
    ):
        return "happy"
    return "neutral"


# --- Routing function ---

def route_by_intent(state: AgentState) -> str:
    """Route to the appropriate handler node based on classified intent.

    Routes iot_command, dev_task, search, and automation to their dedicated
    nodes, and defaults unknown/conversation intents to the conversation node.
    """
    intent = state.get("intent", "conversation")
    if intent in ("iot_command", "dev_task", "search", "automation"):
        return intent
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
      identify_person → classify → (route_by_intent) →
        conversation | iot_command | dev_task | search | automation → store → END
    """
    from app.core.automation import handle_automation_node
    from app.core.context import store_context_node
    from app.core.dev_task import handle_dev_task_node
    from app.core.identity import identify_person_node
    from app.core.search import handle_search_node

    graph = StateGraph(AgentState)
    graph.add_node("identify_person", identify_person_node)
    graph.add_node("classify", classify_intent_node)
    graph.add_node("conversation", handle_conversation_node)
    graph.add_node("iot_command", handle_iot_command_node)
    graph.add_node("dev_task", handle_dev_task_node)
    graph.add_node("search", handle_search_node)
    graph.add_node("automation", handle_automation_node)
    graph.add_node("store", store_context_node)

    graph.set_entry_point("identify_person")
    graph.add_edge("identify_person", "classify")
    graph.add_conditional_edges("classify", route_by_intent, {
        "conversation": "conversation",
        "iot_command": "iot_command",
        "dev_task": "dev_task",
        "search": "search",
        "automation": "automation",
    })
    graph.add_edge("conversation", "store")
    graph.add_edge("iot_command", "store")
    graph.add_edge("dev_task", "store")
    graph.add_edge("search", "store")
    graph.add_edge("automation", "store")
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
        "tool_calls": [],
        "pending_approvals": [],
    }

    # Invoke the compiled graph
    graph = _get_compiled_graph()
    final_state = await graph.ainvoke(initial_state)

    # Extract results
    response_content = final_state.get("response") or "Desculpe, não consegui processar sua mensagem."
    intent = final_state.get("intent") or "conversation"
    personality_mode = final_state.get("personality_mode")
    tool_calls = final_state.get("tool_calls") or final_state.get("context", {}).get("tool_calls") or []
    pending_approvals = (
        final_state.get("pending_approvals")
        or final_state.get("context", {}).get("pending_approvals")
        or []
    )

    inferred_mood = infer_response_mood(
        response_content,
        tool_calls=tool_calls,
        pending_approvals=pending_approvals,
    )

    return AgentResponse(
        content=response_content,
        conversation_id=conversation_id,
        intent=intent,
        personality_mode=personality_mode,
        mood=inferred_mood,
        tool_calls=tool_calls,
        pending_approvals=pending_approvals,
    )


async def _build_conversation_prompt_messages(
    state: AgentState,
    user_text: str,
    mode: str,
) -> list[Any]:
    """Build System + history + Human messages for conversational streaming."""
    from sqlalchemy import select
    from app.core.personality import build_default_prompt_with_mode, build_dynamic_prompt
    from app.models.database import async_session as db_session
    from app.models.learned_fact import LearnedFact
    from app.models.person import Person

    from app.core.knowledge_service import retrieve_knowledge_context_for_prompt
    from app.core.memory_service import compute_embedding, retrieve_memory_context_for_prompt
    from app.core.nutrition_kb import retrieve_nutrition_context

    person_id = state.get("person_id")
    user_id = state.get("user_id")

    async def _load_person_prompt() -> str:
        if not person_id:
            return build_default_prompt_with_mode(mode)
        try:
            async with db_session() as session:
                result = await session.execute(select(Person).where(Person.id == person_id))
                person = result.scalar_one_or_none()
                if person:
                    facts_res = await session.execute(
                        select(LearnedFact).where(LearnedFact.person_id == person_id)
                    )
                    facts = list(facts_res.scalars().all())
                    return build_dynamic_prompt(person, facts, mode=mode)
        except Exception:
            pass
        return build_default_prompt_with_mode(mode)

    query_emb = await compute_embedding(user_text)
    system_prompt, memory_ctx, knowledge_ctx = await asyncio.gather(
        _load_person_prompt(),
        retrieve_memory_context_for_prompt(user_id, user_text, query_embedding=query_emb),
        retrieve_knowledge_context_for_prompt(user_id, user_text, query_embedding=query_emb),
    )

    nutrition_ctx = retrieve_nutrition_context(user_text)
    if nutrition_ctx:
        system_prompt = system_prompt + nutrition_ctx
    if memory_ctx:
        system_prompt = system_prompt + memory_ctx
    if knowledge_ctx:
        system_prompt = system_prompt + knowledge_ctx

    if default_tool_registry.list_tools():
        system_prompt = system_prompt + _build_agent_tools_prompt()

    llm_messages: list[Any] = [SystemMessage(content=system_prompt)]
    for msg in state.get("context", {}).get("messages", []):
        if isinstance(msg, dict):
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "assistant":
                llm_messages.append(AIMessage(content=content))
            elif role == "user":
                llm_messages.append(HumanMessage(content=content))
    llm_messages.append(HumanMessage(content=user_text))
    return llm_messages


async def process_message_stream(
    message: str,
    user_id: str,
    conversation_id: str | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Process a user message and yield incremental streaming events for WebSockets.

    Event shapes:
    - {"type": "start", "conversation_id": ..., "intent": ..., "personality_mode": ...}
    - {"type": "chunk", "delta": "...", "conversation_id": ..., "intent": ..., "personality_mode": ...}
    - {"type": "done", "content": "...", "conversation_id": ..., "intent": ..., "personality_mode": ...}
    """
    from app.core.context import store_context_node
    from app.core.identity import identify_person_node
    from app.core.learning import detect_forget_command, handle_forget_command
    from app.core.search import build_search_messages, web_search

    if conversation_id is None:
        conversation_id = str(uuid.uuid4())

    context = await _load_recent_context(user_id, conversation_id)
    state: AgentState = {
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

    # Fast mock mode or non-streaming intents run through the compiled graph
    if is_mock_mode():
        resp = await process_message(message=message, user_id=user_id, conversation_id=conversation_id)
        yield {
            "type": "start",
            "conversation_id": resp.conversation_id,
            "intent": resp.intent,
            "personality_mode": resp.personality_mode,
        }
        yield {
            "type": "done",
            "content": resp.content,
            "conversation_id": resp.conversation_id,
            "intent": resp.intent,
            "personality_mode": resp.personality_mode,
        }
        return

    state = await identify_person_node(state)
    state = await classify_intent_node(state)
    intent = state.get("intent") or "conversation"

    # Non-streaming action intents run via the compiled graph handler directly
    if intent not in ("conversation", "search"):
        resp = await process_message(message=message, user_id=user_id, conversation_id=conversation_id)
        yield {
            "type": "start",
            "conversation_id": resp.conversation_id,
            "intent": resp.intent,
            "personality_mode": resp.personality_mode,
        }
        yield {
            "type": "done",
            "content": resp.content,
            "conversation_id": resp.conversation_id,
            "intent": resp.intent,
            "personality_mode": resp.personality_mode,
        }
        return

    # Forget command fast-path
    if intent == "conversation" and state.get("person_id"):
        is_forget, _ = detect_forget_command(message)
        if is_forget:
            reply = await handle_forget_command(state["person_id"], message)
            state["response"] = reply
            state["personality_mode"] = "nerd"
            await store_context_node(state)
            yield {
                "type": "done",
                "content": reply,
                "conversation_id": conversation_id,
                "intent": intent,
                "personality_mode": "nerd",
            }
            return

    tool_calls_payload: list[dict[str, Any]] = []

    if intent == "search":
        import time as _time
        from app.core.search import _clean_search_query

        mode = "mixed" if "flamengo" in message.lower() else "scientist"
        state["personality_mode"] = mode

        yield {
            "type": "start",
            "conversation_id": conversation_id,
            "intent": intent,
            "personality_mode": mode,
        }

        cleaned_q = _clean_search_query(message)
        search_call_id = f"search_{int(_time.time() * 1000)}"
        yield {
            "type": "tool_call",
            "tool": {
                "id": search_call_id,
                "name": "web_search",
                "display_name": "Pesquisar na internet",
                "arguments": {"query": cleaned_q},
                "risk_level": "read",
            },
            "conversation_id": conversation_id,
            "intent": intent,
            "personality_mode": mode,
        }

        t0 = _time.perf_counter()
        results = await web_search(message)
        dur_ms = int((_time.perf_counter() - t0) * 1000)
        state["context"]["last_search_results"] = [r.model_dump() for r in results]
        search_tool_event = {
            "id": search_call_id,
            "name": "web_search",
            "display_name": "Pesquisar na internet",
            "arguments": {"query": cleaned_q},
            "status": "success" if results else "error",
            "result": f"{len(results)} resultado(s) encontrado(s) na web.",
            "duration_ms": dur_ms,
            "risk_level": "read",
        }
        tool_calls_payload = [search_tool_event]
        state["tool_calls"] = tool_calls_payload
        state["context"]["tool_calls"] = tool_calls_payload

        yield {
            "type": "tool_result",
            "tool": search_tool_event,
            "conversation_id": conversation_id,
            "intent": intent,
            "personality_mode": mode,
        }

        from app.core.knowledge_service import retrieve_knowledge_context_for_prompt

        trained_ctx = await retrieve_knowledge_context_for_prompt(user_id, message)
        llm_messages = build_search_messages(message, results, trained_knowledge=trained_ctx)
        role = LLMRole.SEARCH
    else:
        mode = await _detect_personality_mode(message)
        state["personality_mode"] = mode
        llm_messages = await _build_conversation_prompt_messages(state, message, mode)
        role = select_conversation_role(message, mode=mode)

        yield {
            "type": "start",
            "conversation_id": conversation_id,
            "intent": intent,
            "personality_mode": mode,
        }

    # Use ReAct tool-calling loop with real-time tool_call/tool_result WS events
    # for conversational turns whenever tools are registered and supported by the LLM.
    if intent == "conversation" and default_tool_registry.list_tools():
        conv_llm = (
            get_deep_analysis_llm() or _get_conversation_llm()
            if role == LLMRole.DEEP_ANALYSIS
            else _get_conversation_llm()
        )
        if supports_tool_calling(conv_llm):
            event_queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

            async def _on_tool_call(call_info: dict[str, Any]) -> None:
                await event_queue.put(
                    {
                        "type": "tool_call",
                        "tool": call_info,
                        "conversation_id": conversation_id,
                        "intent": intent,
                        "personality_mode": mode,
                    }
                )

            async def _on_tool_result(event: ToolExecutionEvent) -> None:
                await event_queue.put(
                    {
                        "type": "tool_result",
                        "tool": event.model_dump(mode="json"),
                        "conversation_id": conversation_id,
                        "intent": intent,
                        "personality_mode": mode,
                    }
                )

            async def _on_approval_required(approval_info: dict[str, Any]) -> None:
                await event_queue.put(
                    {
                        "type": "approval_required",
                        "approval": approval_info,
                        "conversation_id": conversation_id,
                        "intent": intent,
                        "personality_mode": mode,
                    }
                )

            tool_ctx = ToolContext(
                user_id=user_id,
                conversation_id=conversation_id,
                person_id=state.get("person_id"),
                person_name=state.get("person_name"),
            )

            async def _run_react() -> Any:
                try:
                    return await run_react_loop(
                        llm_messages,
                        context=tool_ctx,
                        registry=default_tool_registry,
                        llm=conv_llm,
                        on_tool_call=_on_tool_call,
                        on_tool_result=_on_tool_result,
                        on_approval_required=_on_approval_required,
                    )
                finally:
                    await event_queue.put(None)

            react_task = asyncio.create_task(_run_react())
            while True:
                ws_event = await event_queue.get()
                if ws_event is None:
                    break
                yield ws_event

            try:
                react_result = await react_task
                full_response = react_result.content
                tool_calls_payload = [
                    e.model_dump(mode="json") for e in react_result.tool_events
                ]
                approvals_payload = list(react_result.pending_approvals)
                if react_result.provider:
                    state["context"]["llm_provider"] = react_result.provider
                state["tool_calls"] = tool_calls_payload
                state["pending_approvals"] = approvals_payload
                state["context"]["tool_calls"] = tool_calls_payload
                state["context"]["pending_approvals"] = approvals_payload
                state["response"] = full_response
                await store_context_node(state)

                yield {
                    "type": "chunk",
                    "delta": full_response,
                    "conversation_id": conversation_id,
                    "intent": intent,
                    "personality_mode": mode,
                }
                yield {
                    "type": "done",
                    "content": full_response,
                    "conversation_id": conversation_id,
                    "intent": intent,
                    "personality_mode": mode,
                    "mood": infer_response_mood(
                        full_response,
                        tool_calls=tool_calls_payload,
                        pending_approvals=approvals_payload,
                    ),
                    "tool_calls": tool_calls_payload,
                    "pending_approvals": approvals_payload,
                }
                return
            except Exception as react_err:
                logger.warning(
                    "Streaming ReAct loop failed, falling back to direct stream: %s",
                    react_err,
                )

    chunks: list[str] = []
    try:
        async for delta, provider in stream_with_fallback(role, llm_messages):
            chunks.append(delta)
            state["context"]["llm_provider"] = provider.value
            yield {
                "type": "chunk",
                "delta": delta,
                "conversation_id": conversation_id,
                "intent": intent,
                "personality_mode": mode,
            }
        full_response = "".join(chunks).strip()
        if not full_response:
            full_response = "Desculpe, não consegui gerar uma resposta agora."
    except Exception as e:
        logger.warning("Streaming failed for conversation %s: %s", conversation_id, e)
        full_response = (
            "".join(chunks).strip()
            or "Desculpe, estou com dificuldades para processar sua mensagem agora. Pode tentar novamente em alguns instantes?"
        )

    state["response"] = full_response
    await store_context_node(state)

    yield {
        "type": "done",
        "content": full_response,
        "conversation_id": conversation_id,
        "intent": intent,
        "personality_mode": mode,
        "mood": infer_response_mood(full_response, tool_calls=tool_calls_payload),
        "tool_calls": tool_calls_payload,
    }
