"""ReAct Agent Loop — LangGraph `Agent ⇄ Tools` orchestrator for Hermione.

Implements a true iterative tool-calling loop with LangGraph StateGraph:
  agent ─┬─(tool_calls & iterations < max)──▶ tools ──▶ agent
         └─(final text or max_iterations)───▶ END

Features:
- Native tool calling via `llm.bind_tools(...)` across OpenAI, Anthropic, Gemini, Ollama
- Multi-step & multi-tool chaining within a single user turn
- Iteration cap (`max_iterations`, default 6) with clean final synthesis pass
- Resilient error handling: malformed arguments or tool exceptions become ToolMessages
  so the LLM can self-correct instead of crashing the request
- Optional async hooks (`on_tool_call`, `on_tool_result`) for real-time WebSocket streaming
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import inspect
import logging
import uuid
from typing import Any, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, ToolMessage
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field

from app.core.llm_provider import (
    LLMRole,
    invoke_with_fallback,
    invoke_with_tools_fallback,
)
from app.core.tool_registry import (
    ToolContext,
    ToolExecutionEvent,
    ToolRegistry,
    ToolRiskLevel,
    default_tool_registry,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_ITERATIONS = 6

ToolCallHook = Callable[[dict[str, Any]], Any | Awaitable[Any]]
ToolResultHook = Callable[[ToolExecutionEvent], Any | Awaitable[Any]]
ApprovalHook = Callable[[dict[str, Any]], Any | Awaitable[Any]]


class ReActState(TypedDict):
    """State carried across iterations of the LangGraph ReAct loop."""

    messages: list[BaseMessage]
    tool_events: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
    iterations: int
    max_iterations: int
    final_response: str | None
    provider: str | None


class ReActResult(BaseModel):
    """Result returned by `run_react_loop`."""

    content: str
    tool_events: list[ToolExecutionEvent] = Field(default_factory=list)
    pending_approvals: list[dict[str, Any]] = Field(default_factory=list)
    iterations: int = 0
    provider: str | None = None


def extract_text_content(message: Any) -> str:
    """Extract plain text from a LangChain AIMessage across OpenAI, Anthropic, and Gemini."""
    content = getattr(message, "content", message)
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                if item.get("type") == "text" and item.get("text"):
                    parts.append(str(item["text"]))
                elif "text" in item and item.get("type") is None:
                    parts.append(str(item["text"]))
        return "".join(parts).strip()
    return str(content).strip()


def extract_tool_calls(message: Any) -> list[dict[str, Any]]:
    """Normalize tool calls from a LangChain AIMessage into `{id, name, args}` dicts."""
    raw_calls = getattr(message, "tool_calls", None) or []
    normalized: list[dict[str, Any]] = []
    for tc in raw_calls:
        if isinstance(tc, dict):
            name = tc.get("name")
            args = tc.get("args", {})
            tc_id = tc.get("id") or f"call_{uuid.uuid4().hex[:12]}"
        else:
            name = getattr(tc, "name", None)
            args = getattr(tc, "args", {})
            tc_id = getattr(tc, "id", None) or f"call_{uuid.uuid4().hex[:12]}"
        if name:
            normalized.append(
                {
                    "id": str(tc_id),
                    "name": str(name),
                    "args": args if isinstance(args, dict) else {},
                }
            )
    return normalized


def supports_tool_calling(llm: Any) -> bool:
    """Return True if `llm` genuinely supports `.bind_tools(...)`.

    Returns False for generic unittest Mock/AsyncMock objects unless explicitly
    opted in via `supports_tool_calling = True`, keeping legacy unit tests intact.
    """
    if llm is None:
        return False
    explicit = getattr(llm, "supports_tool_calling", None)
    if isinstance(explicit, bool):
        return explicit
    if isinstance(llm, BaseChatModel):
        return callable(getattr(llm, "bind_tools", None))
    return False


async def _maybe_await(result: Any) -> Any:
    if inspect.isawaitable(result):
        return await result
    return result


def build_react_graph(
    *,
    registry: ToolRegistry,
    context: ToolContext,
    llm: Any | None = None,
    role: LLMRole = LLMRole.AGENT,
    categories: list[str] | None = None,
    enforce_approvals: bool = True,
    on_tool_call: ToolCallHook | None = None,
    on_tool_result: ToolResultHook | None = None,
    on_approval_required: ApprovalHook | None = None,
):
    """Build and compile a LangGraph `Agent ⇄ Tools` ReAct StateGraph."""
    lc_tools = registry.to_langchain_tools(context, categories=categories)

    async def _invoke_model(
        messages: list[BaseMessage],
        *,
        with_tools: bool,
    ) -> tuple[Any, str | None]:
        if llm is not None:
            if with_tools and lc_tools and hasattr(llm, "bind_tools"):
                bound = llm.bind_tools(lc_tools)
                resp = await bound.ainvoke(messages)
            else:
                resp = await llm.ainvoke(messages)
            provider_name = getattr(llm, "provider_name", None) or type(llm).__name__
            return resp, str(provider_name)

        if with_tools and lc_tools:
            resp, provider = await invoke_with_tools_fallback(role, messages, lc_tools)
            return resp, provider.value

        resp, provider = await invoke_with_fallback(role, messages)
        return resp, provider.value

    async def agent_node(state: ReActState) -> ReActState:
        messages = list(state["messages"])
        iterations = state["iterations"]
        max_iterations = state["max_iterations"]

        # If we reached the iteration cap, force a final synthesis pass without tools
        allow_tools = bool(lc_tools) and iterations < max_iterations
        if not allow_tools and iterations >= max_iterations:
            messages = messages + [
                HumanMessage(
                    content=(
                        "Limite de etapas de ferramentas atingido. "
                        "Responda ao usuário agora sintetizando os resultados já obtidos."
                    )
                )
            ]

        response_msg, provider_name = await _invoke_model(messages, with_tools=allow_tools)
        next_iterations = iterations + 1

        # Normalize to AIMessage if a custom/test stub returned a simple object
        if isinstance(response_msg, BaseMessage):
            ai_msg = response_msg
        else:
            ai_msg = AIMessage(
                content=extract_text_content(response_msg),
                tool_calls=extract_tool_calls(response_msg),
            )

        messages.append(ai_msg)
        tool_calls = extract_tool_calls(ai_msg) if allow_tools else []
        final_text = None if tool_calls else extract_text_content(ai_msg)

        return {
            **state,
            "messages": messages,
            "iterations": next_iterations,
            "final_response": final_text,
            "provider": provider_name or state.get("provider"),
        }

    async def tools_node(state: ReActState) -> ReActState:
        from app.core.approval_service import create_pending_approval, record_action_audit

        messages = list(state["messages"])
        tool_events = list(state["tool_events"])
        pending_approvals = list(state.get("pending_approvals", []))
        last_msg = messages[-1]
        tool_calls = extract_tool_calls(last_msg)

        for tc in tool_calls:
            tool_obj = registry.get(tc["name"])
            call_payload = {
                "id": tc["id"],
                "name": tc["name"],
                "display_name": tool_obj.display_name if tool_obj else tc["name"],
                "arguments": tc["args"],
                "risk_level": tool_obj.risk_level.value if tool_obj else ToolRiskLevel.READ.value,
            }
            if on_tool_call is not None:
                try:
                    await _maybe_await(on_tool_call(call_payload))
                except Exception as hook_err:
                    logger.debug("on_tool_call hook error: %s", hook_err)

            # Human-in-the-Loop interrupt for EXTERNAL_ACTION tools
            if (
                enforce_approvals
                and tool_obj is not None
                and tool_obj.risk_level == ToolRiskLevel.EXTERNAL_ACTION
                and tc["args"].get("confirmed") is not True
            ):
                approval_payload = await create_pending_approval(
                    user_id=context.user_id,
                    conversation_id=context.conversation_id,
                    tool=tool_obj,
                    arguments=tc["args"],
                )
                pending_approvals.append(approval_payload)
                if on_approval_required is not None:
                    try:
                        await _maybe_await(on_approval_required(approval_payload))
                    except Exception as hook_err:
                        logger.debug("on_approval_required hook error: %s", hook_err)

                paused_msg = (
                    f"⏸️ Ação pausada aguardando aprovação do usuário: {approval_payload['summary']}"
                )
                messages.append(
                    ToolMessage(
                        content=paused_msg,
                        tool_call_id=tc["id"],
                        name=tc["name"],
                    )
                )
                continue

            event = await registry.execute(
                name=tc["name"],
                arguments=tc["args"],
                context=context,
                call_id=tc["id"],
            )
            tool_events.append(event.model_dump(mode="json"))

            # Record full audit trail in PostgreSQL (non-fatal if DB unavailable)
            await record_action_audit(
                user_id=context.user_id,
                conversation_id=context.conversation_id,
                tool_name=event.name,
                display_name=event.display_name,
                risk_level=event.risk_level.value,
                arguments=event.arguments,
                status=event.status,
                result_preview=event.result,
                duration_ms=event.duration_ms,
            )

            if on_tool_result is not None:
                try:
                    await _maybe_await(on_tool_result(event))
                except Exception as hook_err:
                    logger.debug("on_tool_result hook error: %s", hook_err)

            messages.append(
                ToolMessage(
                    content=event.result,
                    tool_call_id=tc["id"],
                    name=tc["name"],
                )
            )

        # If any external action was paused, interrupt loop cleanly and return confirmation prompt
        final_override = state.get("final_response")
        if pending_approvals:
            summaries = "\n".join(f"• {a['summary']}" for a in pending_approvals)
            final_override = (
                "🔒 Antes de executar esta ação externa, preciso da sua confirmação:\n\n"
                f"{summaries}\n\n"
                "Use os botões **Confirmar** ou **Cancelar** abaixo."
            )

        return {
            **state,
            "messages": messages,
            "tool_events": tool_events,
            "pending_approvals": pending_approvals,
            "final_response": final_override,
        }

    def should_continue(state: ReActState) -> str:
        if state.get("final_response") is not None:
            return "finish"
        if state.get("pending_approvals"):
            return "finish"
        messages = state.get("messages", [])
        if not messages:
            return "finish"
        last_msg = messages[-1]
        if extract_tool_calls(last_msg) and state["iterations"] <= state["max_iterations"]:
            return "tools"
        return "finish"

    def after_tools(state: ReActState) -> str:
        if state.get("pending_approvals"):
            return "finish"
        return "agent"

    graph = StateGraph(ReActState)
    graph.add_node("agent", agent_node)
    graph.add_node("tools", tools_node)
    graph.set_entry_point("agent")
    graph.add_conditional_edges(
        "agent",
        should_continue,
        {
            "tools": "tools",
            "finish": END,
        },
    )
    graph.add_conditional_edges(
        "tools",
        after_tools,
        {
            "agent": "agent",
            "finish": END,
        },
    )
    return graph.compile()


async def run_react_loop(
    messages: list[BaseMessage],
    *,
    context: ToolContext,
    registry: ToolRegistry | None = None,
    llm: Any | None = None,
    role: LLMRole = LLMRole.AGENT,
    max_iterations: int = DEFAULT_MAX_ITERATIONS,
    categories: list[str] | None = None,
    enforce_approvals: bool = True,
    on_tool_call: ToolCallHook | None = None,
    on_tool_result: ToolResultHook | None = None,
    on_approval_required: ApprovalHook | None = None,
) -> ReActResult:
    """Execute the LangGraph ReAct loop (`Agent ⇄ Tools`) and return structured results."""
    active_registry = registry if registry is not None else default_tool_registry
    compiled = build_react_graph(
        registry=active_registry,
        context=context,
        llm=llm,
        role=role,
        categories=categories,
        enforce_approvals=enforce_approvals,
        on_tool_call=on_tool_call,
        on_tool_result=on_tool_result,
        on_approval_required=on_approval_required,
    )

    initial_state: ReActState = {
        "messages": list(messages),
        "tool_events": [],
        "pending_approvals": [],
        "iterations": 0,
        "max_iterations": max(1, max_iterations),
        "final_response": None,
        "provider": None,
    }

    final_state = await compiled.ainvoke(initial_state)
    content = final_state.get("final_response")
    if not content and final_state.get("messages"):
        content = extract_text_content(final_state["messages"][-1])

    events = [ToolExecutionEvent.model_validate(e) for e in final_state.get("tool_events", [])]
    return ReActResult(
        content=content or "Desculpe, não consegui gerar uma resposta agora.",
        tool_events=events,
        pending_approvals=list(final_state.get("pending_approvals", [])),
        iterations=final_state.get("iterations", 0),
        provider=final_state.get("provider"),
    )
