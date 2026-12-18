"""Human-in-the-Loop Approval & Action Audit Service for Hermione."""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any
import uuid

from sqlalchemy import desc, select

from app.core.tool_registry import (
    AgentTool,
    ToolContext,
    ToolExecutionEvent,
    ToolRegistry,
    ToolRiskLevel,
    default_tool_registry,
)
from app.models.action_audit import AgentActionApproval, AgentActionLog
from app.models.database import async_session

logger = logging.getLogger(__name__)


def _get_session_factory():
    """Indirection helper so unit tests can inject an in-memory SQLite session factory."""
    return async_session


def _try_uuid(raw: str | uuid.UUID | None) -> uuid.UUID | None:
    if raw is None:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError):
        return None


def build_action_summary(tool_name: str, display_name: str, arguments: dict[str, Any]) -> str:
    """Create a clear Portuguese summary describing what an external action will do."""
    if tool_name == "enviar_email":
        to = arguments.get("to", "destinatário")
        subject = arguments.get("subject", "(sem assunto)")
        preview = str(arguments.get("body", ""))[:160]
        return f"Enviar e-mail para {to} — Assunto: \"{subject}\". Conteúdo: {preview}"
    if tool_name == "cancelar_evento":
        ev_id = arguments.get("event_id", "")
        return f"Cancelar o evento `{ev_id}` no Google Calendar."
    pairs = ", ".join(f"{k}={v!r}" for k, v in list(arguments.items())[:5])
    return f"Executar ação sensível '{display_name}'" + (f" ({pairs})" if pairs else "")


def serialize_approval(row: AgentActionApproval) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "conversation_id": row.conversation_id,
        "tool_name": row.tool_name,
        "display_name": row.display_name,
        "risk_level": row.risk_level,
        "arguments": dict(row.arguments or {}),
        "summary": row.summary,
        "status": row.status,
        "result": row.result,
        "decided_at": row.decided_at.isoformat() if row.decided_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def serialize_audit_log(row: AgentActionLog) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "conversation_id": row.conversation_id,
        "tool_name": row.tool_name,
        "display_name": row.display_name,
        "risk_level": row.risk_level,
        "arguments": dict(row.arguments or {}),
        "status": row.status,
        "result_preview": row.result_preview,
        "duration_ms": row.duration_ms,
        "approval_id": str(row.approval_id) if row.approval_id else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


async def record_action_audit(
    *,
    user_id: str | uuid.UUID,
    conversation_id: str,
    tool_name: str,
    display_name: str,
    risk_level: str,
    arguments: dict[str, Any],
    status: str,
    result_preview: str = "",
    duration_ms: int = 0,
    approval_id: str | uuid.UUID | None = None,
) -> dict[str, Any] | None:
    """Persist an audit log row in `agent_action_logs` (non-fatal if DB unavailable)."""
    user_uuid = _try_uuid(user_id)
    if user_uuid is None:
        return None
    try:
        session_factory = _get_session_factory()
        async with session_factory() as session:
            entry = AgentActionLog(
                user_id=user_uuid,
                conversation_id=str(conversation_id or "")[:120],
                tool_name=tool_name[:100],
                display_name=display_name[:150],
                risk_level=risk_level[:30],
                arguments=dict(arguments or {}),
                status=status[:24],
                result_preview=str(result_preview or "")[:1000],
                duration_ms=int(duration_ms or 0),
                approval_id=_try_uuid(approval_id),
            )
            session.add(entry)
            await session.commit()
            await session.refresh(entry)
            return serialize_audit_log(entry)
    except Exception as exc:
        logger.debug("Action audit log skipped: %s", exc)
        return None


async def create_pending_approval(
    *,
    user_id: str | uuid.UUID,
    conversation_id: str,
    tool: AgentTool,
    arguments: dict[str, Any],
) -> dict[str, Any]:
    """Pause an `external_action` tool call by creating a persistent pending approval checkpoint."""
    user_uuid = _try_uuid(user_id)
    summary = build_action_summary(tool.name, tool.display_name, arguments)

    if user_uuid is None:
        return {
            "id": str(uuid.uuid4()),
            "conversation_id": conversation_id,
            "tool_name": tool.name,
            "display_name": tool.display_name,
            "risk_level": tool.risk_level.value,
            "arguments": dict(arguments or {}),
            "summary": summary,
            "status": "pending",
            "result": None,
            "decided_at": None,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

    session_factory = _get_session_factory()
    async with session_factory() as session:
        approval = AgentActionApproval(
            user_id=user_uuid,
            conversation_id=str(conversation_id or "")[:120],
            tool_name=tool.name,
            display_name=tool.display_name,
            risk_level=tool.risk_level.value,
            arguments=dict(arguments or {}),
            summary=summary,
            status="pending",
        )
        session.add(approval)
        await session.commit()
        await session.refresh(approval)
        serialized = serialize_approval(approval)

    await record_action_audit(
        user_id=user_uuid,
        conversation_id=conversation_id,
        tool_name=tool.name,
        display_name=tool.display_name,
        risk_level=tool.risk_level.value,
        arguments=arguments,
        status="pending_approval",
        result_preview=summary,
        approval_id=serialized["id"],
    )
    return serialized


async def resolve_approval(
    user_id: str | uuid.UUID,
    approval_id: str | uuid.UUID,
    *,
    approve: bool,
    registry: ToolRegistry | None = None,
) -> dict[str, Any]:
    """Approve (resume & execute) or reject a paused external action checkpoint."""
    user_uuid = uuid.UUID(str(user_id))
    app_uuid = uuid.UUID(str(approval_id))
    active_registry = registry if registry is not None else default_tool_registry

    session_factory = _get_session_factory()
    async with session_factory() as session:
        approval = (
            await session.execute(
                select(AgentActionApproval).where(
                    AgentActionApproval.id == app_uuid,
                    AgentActionApproval.user_id == user_uuid,
                )
            )
        ).scalar_one_or_none()

        if approval is None:
            raise LookupError("Aprovação não encontrada.")
        if approval.status != "pending":
            raise ValueError(f"Esta ação já foi processada (status atual: {approval.status}).")

        now = datetime.now(timezone.utc)
        approval.decided_at = now

        if not approve:
            approval.status = "rejected"
            approval.result = "Ação cancelada pelo usuário."
            await session.commit()
            await session.refresh(approval)
            serialized = serialize_approval(approval)
            await record_action_audit(
                user_id=user_uuid,
                conversation_id=approval.conversation_id,
                tool_name=approval.tool_name,
                display_name=approval.display_name,
                risk_level=approval.risk_level,
                arguments=dict(approval.arguments or {}),
                status="rejected",
                result_preview="Cancelada pelo usuário.",
                approval_id=approval.id,
            )
            return {
                "approval": serialized,
                "message": "Ação cancelada! Nada foi executado.",
            }

        # Approved: resume execution with explicit `confirmed=True` if supported by tool schema
        exec_args = dict(approval.arguments or {})
        tool_obj = active_registry.get(approval.tool_name)
        if tool_obj is not None and "confirmed" in tool_obj.args_schema.model_fields:
            exec_args["confirmed"] = True

        ctx = ToolContext(
            user_id=str(user_uuid),
            conversation_id=approval.conversation_id,
        )
        event: ToolExecutionEvent = await active_registry.execute(
            approval.tool_name,
            exec_args,
            ctx,
        )

        approval.status = "executed" if event.status == "success" else "failed"
        approval.result = event.result
        await session.commit()
        await session.refresh(approval)
        serialized = serialize_approval(approval)

    await record_action_audit(
        user_id=user_uuid,
        conversation_id=approval.conversation_id,
        tool_name=approval.tool_name,
        display_name=approval.display_name,
        risk_level=approval.risk_level,
        arguments=exec_args,
        status=event.status,
        result_preview=event.result,
        duration_ms=event.duration_ms,
        approval_id=approval.id,
    )
    return {
        "approval": serialized,
        "execution": event.model_dump(mode="json"),
        "message": (
            f"✅ Ação '{approval.display_name}' confirmada e executada!"
            if event.status == "success"
            else f"⚠️ Ação confirmada, mas retornou erro: {event.result}"
        ),
    }


async def list_pending_approvals(user_id: str | uuid.UUID) -> list[dict[str, Any]]:
    user_uuid = uuid.UUID(str(user_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(AgentActionApproval)
                    .where(
                        AgentActionApproval.user_id == user_uuid,
                        AgentActionApproval.status == "pending",
                    )
                    .order_by(desc(AgentActionApproval.created_at))
                )
            )
            .scalars()
            .all()
        )
    return [serialize_approval(r) for r in rows]


async def list_action_audit_logs(
    user_id: str | uuid.UUID,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    user_uuid = uuid.UUID(str(user_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(AgentActionLog)
                    .where(AgentActionLog.user_id == user_uuid)
                    .order_by(desc(AgentActionLog.created_at))
                    .limit(limit)
                )
            )
            .scalars()
            .all()
        )
    return [serialize_audit_log(r) for r in rows]
