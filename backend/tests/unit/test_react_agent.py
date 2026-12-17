"""Unit and integration tests for ToolRegistry, LangGraph ReAct loop, and HTTP/WS tool events."""

from __future__ import annotations

import json
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from pydantic import BaseModel, Field
import pytest

from app.api.conversation import router as conversation_router
from app.core.agent import AgentResponse, handle_conversation_node, process_message_stream
from app.core.auth import TokenPayload, get_current_user
from app.core.react_agent import run_react_loop, supports_tool_calling
from app.core.tool_registry import (
    AgentTool,
    ToolContext,
    ToolExecutionEvent,
    ToolRegistry,
    ToolRiskLevel,
    build_default_tool_registry,
)


class _FakeToolCallingLLM:
    """Deterministic fake LLM that supports `.bind_tools(...)` and replays scripted turns."""

    supports_tool_calling = True
    provider_name = "fake_react_llm"

    def __init__(self, scripted_responses: list[AIMessage], *, fail_bind: bool = False) -> None:
        self.scripted = list(scripted_responses)
        self.fail_bind = fail_bind
        self.calls: list[dict[str, Any]] = []
        self.bound_tools: list[Any] = []

    def bind_tools(self, tools: list[Any]) -> "_FakeToolCallingLLM":
        if self.fail_bind:
            raise RuntimeError("bind_tools not supported by model")
        self.bound_tools = list(tools)
        return self

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        self.calls.append({"messages": list(messages), "tool_count": len(self.bound_tools)})
        if not self.scripted:
            return AIMessage(content="Resposta padrão final.")
        return self.scripted.pop(0)


class TestToolRegistry:
    """Tests for ToolRegistry, Pydantic validation, and built-in tools."""

    @pytest.mark.asyncio
    async def test_default_registry_has_core_tools_and_metadata(self):
        registry = build_default_tool_registry()
        names = [t.name for t in registry.list_tools()]
        assert "get_current_datetime" in names
        assert "calculate_math" in names

        metadata = registry.list_metadata()
        assert len(metadata) >= 2
        calc_meta = next(m for m in metadata if m["name"] == "calculate_math")
        assert calc_meta["risk_level"] == "read"
        assert "expression" in calc_meta["parameters"]["properties"]

    @pytest.mark.asyncio
    async def test_execute_builtin_datetime_and_math_tools(self):
        registry = build_default_tool_registry()
        ctx = ToolContext(user_id="u1", conversation_id="c1")

        dt_event = await registry.execute("get_current_datetime", {}, ctx)
        assert dt_event.status == "success"
        dt_data = json.loads(dt_event.result)
        assert dt_data["timezone"] == "America/Sao_Paulo"
        assert len(dt_data["date"]) == 10

        math_event = await registry.execute("calculate_math", {"expression": "(120 * 0.15) + 2"}, ctx)
        assert math_event.status == "success"
        assert json.loads(math_event.result)["result"] == 20

    @pytest.mark.asyncio
    async def test_math_tool_blocks_unsafe_expressions(self):
        registry = build_default_tool_registry()
        ctx = ToolContext(user_id="u1", conversation_id="c1")

        bad_event = await registry.execute("calculate_math", {"expression": "__import__('os').system('ls')"}, ctx)
        assert bad_event.status == "error"

    @pytest.mark.asyncio
    async def test_registry_handles_validation_error_missing_tool_and_handler_exception(self):
        class StrictArgs(BaseModel):
            count: int = Field(..., ge=1)

        async def _boom(args: StrictArgs, ctx: ToolContext) -> str:
            raise RuntimeError("falha simulada")

        registry = ToolRegistry()
        registry.register(
            AgentTool(
                name="strict_tool",
                display_name="Ferramenta Estrita",
                description="Testa validação e erros",
                args_schema=StrictArgs,
                handler=_boom,
                risk_level=ToolRiskLevel.WRITE_LOCAL,
                category="test",
            )
        )
        ctx = ToolContext(user_id="u1", conversation_id="c1")

        # 1. Pydantic validation error
        invalid = await registry.execute("strict_tool", {"count": 0}, ctx)
        assert invalid.status == "error"
        assert "validação" in invalid.result.lower()

        # 2. Handler exception caught cleanly
        crashed = await registry.execute("strict_tool", {"count": 2}, ctx)
        assert crashed.status == "error"
        assert "falha simulada" in crashed.result

        # 3. Unknown tool
        missing = await registry.execute("unknown_tool", {}, ctx)
        assert missing.status == "error"
        assert "não encontrada" in missing.result


class TestReActLangGraphLoop:
    """Tests for iterative multi-tool chaining, iteration caps, and hooks."""

    @pytest.mark.asyncio
    async def test_sequential_multi_tool_chaining_in_single_request(self):
        """Agent calls get_current_datetime -> then calculate_math -> then synthesizes final answer."""
        registry = build_default_tool_registry()
        ctx = ToolContext(user_id="user-42", conversation_id="conv-1")

        fake_llm = _FakeToolCallingLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "call_step_1", "name": "get_current_datetime", "args": {}}
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "call_step_2",
                            "name": "calculate_math",
                            "args": {"expression": "2500 / 5"},
                        }
                    ],
                ),
                AIMessage(content="Consultei a data atual e o valor por parcela fica em R$ 500."),
            ]
        )

        called_hooks: list[str] = []
        result_hooks: list[str] = []

        result = await run_react_loop(
            [
                SystemMessage(content="Você é a Hermione."),
                HumanMessage(content="Que dia é hoje e quanto dá 2500 dividido por 5?"),
            ],
            context=ctx,
            registry=registry,
            llm=fake_llm,
            on_tool_call=lambda info: called_hooks.append(info["name"]),
            on_tool_result=lambda ev: result_hooks.append(f"{ev.name}:{ev.status}"),
        )

        assert result.iterations == 3
        assert len(result.tool_events) == 2
        assert [e.name for e in result.tool_events] == ["get_current_datetime", "calculate_math"]
        assert all(e.status == "success" for e in result.tool_events)
        assert "500" in result.content
        assert called_hooks == ["get_current_datetime", "calculate_math"]
        assert result_hooks == ["get_current_datetime:success", "calculate_math:success"]

        # Verify ToolMessages were fed back to the LLM on subsequent turns
        final_turn_msgs = fake_llm.calls[-1]["messages"]
        tool_msgs = [m for m in final_turn_msgs if isinstance(m, ToolMessage)]
        assert len(tool_msgs) == 2
        assert tool_msgs[0].tool_call_id == "call_step_1"
        assert tool_msgs[1].tool_call_id == "call_step_2"

    @pytest.mark.asyncio
    async def test_multiple_parallel_tool_calls_in_same_turn(self):
        """Agent issues 2 tool calls in a single AIMessage and receives both ToolMessages."""
        registry = build_default_tool_registry()
        ctx = ToolContext(user_id="user-1", conversation_id="conv-2")

        fake_llm = _FakeToolCallingLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "c1", "name": "calculate_math", "args": {"expression": "10 + 5"}},
                        {"id": "c2", "name": "calculate_math", "args": {"expression": "20 * 3"}},
                    ],
                ),
                AIMessage(content="Os resultados são 15 e 60."),
            ]
        )

        result = await run_react_loop(
            [HumanMessage(content="Calcula 10+5 e 20*3")],
            context=ctx,
            registry=registry,
            llm=fake_llm,
        )

        assert result.iterations == 2
        assert len(result.tool_events) == 2
        assert json.loads(result.tool_events[0].result)["result"] == 15
        assert json.loads(result.tool_events[1].result)["result"] == 60
        assert "15" in result.content and "60" in result.content

    @pytest.mark.asyncio
    async def test_iteration_limit_prevents_infinite_loop_and_synthesizes(self):
        """When max_iterations is reached, loop stops requesting tools and synthesizes final answer."""
        registry = build_default_tool_registry()
        ctx = ToolContext(user_id="user-1", conversation_id="conv-3")

        fake_llm = _FakeToolCallingLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "t1", "name": "calculate_math", "args": {"expression": "1+1"}}],
                ),
                AIMessage(
                    content="",
                    tool_calls=[{"id": "t2", "name": "calculate_math", "args": {"expression": "2+2"}}],
                ),
                AIMessage(content="Síntese final após atingir o limite de etapas."),
            ]
        )

        result = await run_react_loop(
            [HumanMessage(content="Fica calculando")],
            context=ctx,
            registry=registry,
            llm=fake_llm,
            max_iterations=2,
        )

        # 2 tool iterations + 1 final synthesis call without tools
        assert result.iterations == 3
        assert len(result.tool_events) == 2
        assert "Síntese final" in result.content

    @pytest.mark.asyncio
    async def test_supports_tool_calling_rejects_generic_async_mock(self):
        assert supports_tool_calling(AsyncMock()) is False
        assert supports_tool_calling(MagicMock()) is False
        assert supports_tool_calling(_FakeToolCallingLLM([])) is True


class TestAgentAndApiToolExposure:
    """Tests for ReAct integration inside agent.py, HTTP API, and WebSocket streaming."""

    @pytest.mark.asyncio
    async def test_handle_conversation_node_runs_react_and_stores_tool_calls(self):
        fake_llm = _FakeToolCallingLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "calc_1", "name": "calculate_math", "args": {"expression": "80 / 2"}}
                    ],
                ),
                AIMessage(content="80 dividido por 2 dá 40!"),
            ]
        )

        state = {
            "messages": [{"role": "user", "content": "Quanto é 80 dividido por 2?"}],
            "intent": "conversation",
            "context": {},
            "user_id": "u-1",
            "conversation_id": "c-1",
            "response": None,
            "person_id": None,
            "person_name": None,
            "personality_mode": None,
            "tool_calls": [],
        }

        with (
            patch("app.core.agent.is_mock_mode", return_value=False),
            patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock, return_value="scientist"),
            patch("app.core.agent._get_conversation_llm", return_value=fake_llm),
        ):
            out = await handle_conversation_node(state)

        assert out["response"] == "80 dividido por 2 dá 40!"
        assert len(out["tool_calls"]) == 1
        assert out["tool_calls"][0]["name"] == "calculate_math"
        assert out["tool_calls"][0]["status"] == "success"

    @pytest.mark.asyncio
    async def test_handle_conversation_node_falls_back_when_bind_tools_fails(self):
        fallback_llm = _FakeToolCallingLLM(
            [AIMessage(content="Resposta via fallback direto sem tools.")],
            fail_bind=True,
        )

        state = {
            "messages": [{"role": "user", "content": "Oi Hermione"}],
            "intent": "conversation",
            "context": {},
            "user_id": "u-1",
            "conversation_id": "c-1",
            "response": None,
            "person_id": None,
            "person_name": None,
            "personality_mode": None,
            "tool_calls": [],
        }

        with (
            patch("app.core.agent.is_mock_mode", return_value=False),
            patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock, return_value="nerd"),
            patch("app.core.agent._get_conversation_llm", return_value=fallback_llm),
        ):
            out = await handle_conversation_node(state)

        assert out["response"] == "Resposta via fallback direto sem tools."

    @pytest.mark.asyncio
    async def test_process_message_stream_emits_tool_call_and_tool_result_events(self):
        fake_llm = _FakeToolCallingLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "ws_c1", "name": "calculate_math", "args": {"expression": "7 * 6"}}
                    ],
                ),
                AIMessage(content="7 vezes 6 é 42 — a resposta para a vida, o universo e tudo mais!"),
            ]
        )

        with (
            patch("app.core.agent.is_mock_mode", return_value=False),
            patch("app.core.agent._load_recent_context", new_callable=AsyncMock, return_value={"messages": []}),
            patch("app.core.identity.identify_person_node", new_callable=AsyncMock, side_effect=lambda s: s),
            patch("app.core.agent.classify_intent_node", new_callable=AsyncMock, side_effect=lambda s: {**s, "intent": "conversation"}),
            patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock, return_value="nerd"),
            patch("app.core.agent._get_conversation_llm", return_value=fake_llm),
            patch("app.core.context.store_context_node", new_callable=AsyncMock, side_effect=lambda s: s),
        ):
            events = [
                ev
                async for ev in process_message_stream(
                    message="Quanto é 7 vezes 6?",
                    user_id="user-ws",
                    conversation_id="conv-ws",
                )
            ]

        event_types = [e["type"] for e in events]
        assert event_types == ["start", "tool_call", "tool_result", "chunk", "done"]
        assert events[1]["tool"]["name"] == "calculate_math"
        assert events[2]["tool"]["status"] == "success"
        assert json.loads(events[2]["tool"]["result"])["result"] == 42
        assert len(events[-1]["tool_calls"]) == 1
        assert "42" in events[-1]["content"]

    def test_http_message_and_tools_endpoints_expose_tool_metadata(self):
        test_app = FastAPI()
        test_app.include_router(conversation_router, prefix="/conversation")

        fake_user = MagicMock(id="11111111-1111-1111-1111-111111111111")
        test_app.dependency_overrides[get_current_user] = lambda: fake_user

        sample_tool_event = ToolExecutionEvent(
            id="call_http_1",
            name="calculate_math",
            display_name="Calculadora",
            arguments={"expression": "10+10"},
            status="success",
            result='{"expression": "10+10", "result": 20}',
            duration_ms=2,
        ).model_dump(mode="json")

        fake_resp = AgentResponse(
            content="O resultado é 20.",
            conversation_id="conv-http-1",
            intent="conversation",
            personality_mode="scientist",
            tool_calls=[sample_tool_event],
        )

        client = TestClient(test_app)

        # 1. GET /conversation/tools
        tools_res = client.get("/conversation/tools")
        assert tools_res.status_code == 200
        tools_body = tools_res.json()
        assert tools_body["total"] >= 2
        assert any(t["name"] == "calculate_math" for t in tools_body["tools"])

        # 2. POST /conversation/message returns tool_calls
        with patch("app.api.conversation.process_message", new_callable=AsyncMock, return_value=fake_resp):
            msg_res = client.post("/conversation/message", json={"content": "Quanto é 10+10?"})
        assert msg_res.status_code == 200
        body = msg_res.json()
        assert body["content"] == "O resultado é 20."
        assert len(body["tool_calls"]) == 1
        assert body["tool_calls"][0]["name"] == "calculate_math"

    def test_websocket_legacy_and_stream_expose_tool_events(self):
        test_app = FastAPI()
        test_app.include_router(conversation_router, prefix="/conversation")

        fake_payload = TokenPayload(
            user_id="user-ws-tools",
            email="ws@test.com",
            exp="2099-01-01T00:00:00+00:00",
        )

        async def fake_stream(message, user_id, conversation_id):
            yield {"type": "start", "conversation_id": "c-ws", "intent": "conversation", "personality_mode": "nerd"}
            yield {"type": "tool_call", "tool": {"id": "t1", "name": "calculate_math", "arguments": {"expression": "2+2"}}, "conversation_id": "c-ws"}
            yield {"type": "tool_result", "tool": {"id": "t1", "name": "calculate_math", "status": "success", "result": "4"}, "conversation_id": "c-ws"}
            yield {"type": "chunk", "delta": "Dá 4!", "conversation_id": "c-ws"}
            yield {"type": "done", "content": "Dá 4!", "conversation_id": "c-ws", "tool_calls": [{"id": "t1", "name": "calculate_math", "status": "success"}]}

        with (
            patch("app.api.conversation.verify_token", return_value=fake_payload),
            patch("app.api.conversation.process_message_stream", side_effect=fake_stream),
        ):
            client = TestClient(test_app)
            with client.websocket_connect("/conversation/ws?token=valid&stream=true") as ws:
                ws.send_text("2+2")
                received = [json.loads(ws.receive_text()) for _ in range(5)]

        assert [r["type"] for r in received] == ["start", "tool_call", "tool_result", "chunk", "done"]
        assert received[1]["tool"]["name"] == "calculate_math"
        assert received[2]["tool"]["status"] == "success"
        assert len(received[4]["tool_calls"]) == 1
