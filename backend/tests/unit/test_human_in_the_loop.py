"""Tests for Phase 5 (Card #9): Human-in-the-Loop Security, Tool Risk Classification,
LangGraph ReAct Interrupt/Resume, Approval REST Endpoints, and Postgres Action Audit Trail."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from pydantic import BaseModel, Field
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.actions import router as actions_router
from app.core.approval_service import create_pending_approval, resolve_approval
from app.core.auth import get_current_user
from app.core.llm_provider import LLMProvider
from app.core.react_agent import run_react_loop
from app.core.tool_registry import (
    AgentTool,
    ToolContext,
    ToolRegistry,
    ToolRiskLevel,
    default_tool_registry,
)
from app.models.action_audit import AgentActionApproval, AgentActionLog
from app.models.base import Base
from app.models.user import User


@pytest_asyncio.fixture
async def audit_db():
    """Isolated in-memory SQLite async DB with users, approvals, and action logs tables."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                User.__table__,
                AgentActionApproval.__table__,
                AgentActionLog.__table__,
            ],
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    user = User(
        id=uuid.uuid4(),
        email="hitl@hermione.test",
        hashed_password="hashed",
        name="Higo",
        role="owner",
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()

    yield session_factory, user
    await engine.dispose()


class _ExternalEmailArgs(BaseModel):
    to: str = Field(...)
    subject: str = Field(...)
    body: str = Field(...)
    confirmed: bool = Field(default=False)


class _ReadPingArgs(BaseModel):
    topic: str = Field(...)


class TestRiskClassification:
    """Verify every registered tool carries a valid risk level and sensitive tools are external_action."""

    def test_all_registered_tools_have_valid_risk_level(self):
        tools = default_tool_registry.list_tools()
        assert len(tools) >= 34
        valid_levels = {ToolRiskLevel.READ, ToolRiskLevel.WRITE_LOCAL, ToolRiskLevel.EXTERNAL_ACTION}
        for tool in tools:
            assert tool.risk_level in valid_levels, f"Tool {tool.name} has invalid risk level"

    def test_sensitive_external_tools_are_classified_as_external_action(self):
        enviar_email = default_tool_registry.get("enviar_email")
        cancelar_evento = default_tool_registry.get("cancelar_evento")
        assert enviar_email is not None
        assert enviar_email.risk_level == ToolRiskLevel.EXTERNAL_ACTION
        assert cancelar_evento is not None
        assert cancelar_evento.risk_level == ToolRiskLevel.EXTERNAL_ACTION

    def test_read_and_write_local_tools_classification(self):
        assert default_tool_registry.get("buscar_emails").risk_level == ToolRiskLevel.READ
        assert default_tool_registry.get("listar_eventos").risk_level == ToolRiskLevel.READ
        assert default_tool_registry.get("create_task").risk_level == ToolRiskLevel.WRITE_LOCAL
        assert default_tool_registry.get("salvar_memoria").risk_level == ToolRiskLevel.WRITE_LOCAL


class TestReActInterruptAndAudit:
    """Verify ReAct loop interrupts external_action tools and logs every action to audit DB."""

    @pytest.mark.asyncio
    async def test_external_action_pauses_react_loop_without_executing(self, audit_db):
        session_factory, user = audit_db
        called = False

        async def _fake_send_email(args: _ExternalEmailArgs, ctx: ToolContext) -> str:
            nonlocal called
            called = True
            return f"Enviado para {args.to} (confirmed={args.confirmed})"

        registry = ToolRegistry()
        registry.register(
            AgentTool(
                name="enviar_email",
                display_name="Enviar e-mail",
                description="Envia e-mail pelo Gmail",
                category="gmail",
                risk_level=ToolRiskLevel.EXTERNAL_ACTION,
                args_schema=_ExternalEmailArgs,
                handler=_fake_send_email,
            )
        )

        llm_tool_call = AIMessage(
            content="",
            tool_calls=[
                {
                    "id": "call_email_1",
                    "name": "enviar_email",
                    "args": {
                        "to": "cliente@empresa.com",
                        "subject": "Proposta",
                        "body": "Segue proposta atualizada.",
                    },
                }
            ],
        )

        notified_approvals: list[dict] = []

        async def _on_approval(ap: dict):
            notified_approvals.append(ap)

        with (
            patch("app.core.approval_service._get_session_factory", return_value=session_factory),
            patch(
                "app.core.react_agent.invoke_with_tools_fallback",
                new_callable=AsyncMock,
                return_value=(llm_tool_call, LLMProvider.OPENAI),
            ),
        ):
            result = await run_react_loop(
                [
                    SystemMessage(content="Você é Hermione."),
                    HumanMessage(content="Mande a proposta por email para cliente@empresa.com"),
                ],
                context=ToolContext(user_id=str(user.id), conversation_id="conv-hitl-1"),
                registry=registry,
                enforce_approvals=True,
                on_approval_required=_on_approval,
            )

        assert called is False, "External action must NOT execute before user confirmation!"
        assert len(result.pending_approvals) == 1
        assert len(notified_approvals) == 1
        ap = result.pending_approvals[0]
        assert ap["tool_name"] == "enviar_email"
        assert ap["status"] == "pending"
        assert "cliente@empresa.com" in ap["summary"]
        assert "Confirmar" in result.content

        # Verify persisted rows in DB
        async with session_factory() as session:
            approvals = (await session.execute(select(AgentActionApproval))).scalars().all()
            logs = (await session.execute(select(AgentActionLog))).scalars().all()
        assert len(approvals) == 1
        assert approvals[0].status == "pending"
        assert len(logs) == 1
        assert logs[0].status == "pending_approval"

    @pytest.mark.asyncio
    async def test_read_tool_executes_directly_and_writes_audit_log(self, audit_db):
        session_factory, user = audit_db

        async def _fake_read(args: _ReadPingArgs, ctx: ToolContext) -> str:
            return f"Resumo sobre {args.topic}: tudo ok"

        registry = ToolRegistry()
        registry.register(
            AgentTool(
                name="consultar_clima",
                display_name="Consultar clima",
                description="Consulta clima atual",
                category="search",
                risk_level=ToolRiskLevel.READ,
                args_schema=_ReadPingArgs,
                handler=_fake_read,
            )
        )

        first_call = AIMessage(
            content="",
            tool_calls=[{"id": "call_read_1", "name": "consultar_clima", "args": {"topic": "RJ"}}],
        )
        final_answer = AIMessage(content="No Rio está tudo ok, chefe!")

        with (
            patch("app.core.approval_service._get_session_factory", return_value=session_factory),
            patch(
                "app.core.react_agent.invoke_with_tools_fallback",
                new_callable=AsyncMock,
                side_effect=[(first_call, LLMProvider.OPENAI), (final_answer, LLMProvider.OPENAI)],
            ),
        ):
            result = await run_react_loop(
                [
                    SystemMessage(content="Você é Hermione."),
                    HumanMessage(content="Como está o clima no RJ?"),
                ],
                context=ToolContext(user_id=str(user.id), conversation_id="conv-read-1"),
                registry=registry,
                enforce_approvals=True,
            )

        assert result.pending_approvals == []
        assert result.content == "No Rio está tudo ok, chefe!"
        assert len(result.tool_events) == 1
        assert result.tool_events[0].status == "success"

        async with session_factory() as session:
            logs = (await session.execute(select(AgentActionLog))).scalars().all()
        assert len(logs) == 1
        assert logs[0].tool_name == "consultar_clima"
        assert logs[0].risk_level == "read"
        assert logs[0].status == "success"


class TestApprovalEndpointsAndResume:
    """Verify /api/v1/actions/approvals, /approve, /reject, and /audit REST endpoints."""

    @pytest.mark.asyncio
    async def test_approve_resumes_and_executes_with_confirmed_true(self, audit_db):
        session_factory, user = audit_db
        captured: dict = {}

        async def _fake_send(args: _ExternalEmailArgs, ctx: ToolContext) -> str:
            captured["to"] = args.to
            captured["confirmed"] = args.confirmed
            return f"E-mail enviado com sucesso para {args.to}"

        registry = ToolRegistry()
        tool = AgentTool(
            name="enviar_email",
            display_name="Enviar e-mail",
            description="Envia e-mail",
            category="gmail",
            risk_level=ToolRiskLevel.EXTERNAL_ACTION,
            args_schema=_ExternalEmailArgs,
            handler=_fake_send,
        )
        registry.register(tool)

        with patch("app.core.approval_service._get_session_factory", return_value=session_factory):
            pending = await create_pending_approval(
                user_id=user.id,
                conversation_id="conv-approve-1",
                tool=tool,
                arguments={"to": "ana@test.com", "subject": "Oi", "body": "Tudo bem?"},
            )
            res = await resolve_approval(
                user.id,
                pending["id"],
                approve=True,
                registry=registry,
            )

        assert captured == {"to": "ana@test.com", "confirmed": True}
        assert res["approval"]["status"] == "executed"
        assert "confirmada e executada" in res["message"].lower()

        async with session_factory() as session:
            logs = (await session.execute(select(AgentActionLog))).scalars().all()
        statuses = {row.status for row in logs}
        assert statuses == {"pending_approval", "success"}

    def test_rest_api_list_reject_conflict_and_audit(self, audit_db):
        session_factory, user = audit_db

        app = FastAPI()
        app.include_router(actions_router, prefix="/api/v1/actions")
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        tool = default_tool_registry.get("cancelar_evento")
        assert tool is not None

        with patch("app.core.approval_service._get_session_factory", return_value=session_factory):
            import asyncio

            loop = asyncio.new_event_loop()
            try:
                pending = loop.run_until_complete(
                    create_pending_approval(
                        user_id=user.id,
                        conversation_id="conv-rest-1",
                        tool=tool,
                        arguments={"event_id": "evt_123"},
                    )
                )
            finally:
                loop.close()

            # 1. List pending approvals
            resp_list = client.get("/api/v1/actions/approvals")
            assert resp_list.status_code == 200
            body = resp_list.json()
            assert body["total"] == 1
            assert body["approvals"][0]["id"] == pending["id"]

            # 2. Reject approval
            resp_reject = client.post(f"/api/v1/actions/approvals/{pending['id']}/reject")
            assert resp_reject.status_code == 200
            rej_body = resp_reject.json()
            assert rej_body["approval"]["status"] == "rejected"
            assert "cancelada" in rej_body["message"].lower()

            # 3. Re-deciding returns 409 Conflict
            resp_dup = client.post(f"/api/v1/actions/approvals/{pending['id']}/approve")
            assert resp_dup.status_code == 409

            # 4. Unknown ID returns 404
            resp_404 = client.post(f"/api/v1/actions/approvals/{uuid.uuid4()}/approve")
            assert resp_404.status_code == 404

            # 5. Audit endpoint returns both pending_approval and rejected entries
            resp_audit = client.get("/api/v1/actions/audit")
            assert resp_audit.status_code == 200
            audit_logs = resp_audit.json()["logs"]
            assert len(audit_logs) == 2
            assert {l["status"] for l in audit_logs} == {"pending_approval", "rejected"}
