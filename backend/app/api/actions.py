"""Human-in-the-Loop Approvals & Action Audit REST API (/api/v1/actions/*)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.core.approval_service import (
    list_action_audit_logs,
    list_pending_approvals,
    resolve_approval,
)
from app.core.auth import get_current_user
from app.models.user import User

router = APIRouter()


@router.get("/approvals")
async def get_pending_approvals(current_user: User = Depends(get_current_user)):
    """Lista ações externas pausadas aguardando confirmação do usuário."""
    items = await list_pending_approvals(current_user.id)
    return {"approvals": items, "total": len(items)}


@router.post("/approvals/{approval_id}/approve")
async def approve_action(
    approval_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
):
    """Confirma e retoma a execução de uma ação externa pausada."""
    try:
        return await resolve_approval(current_user.id, approval_id, approve=True)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/approvals/{approval_id}/reject")
async def reject_action(
    approval_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
):
    """Cancela uma ação externa pausada sem executá-la."""
    try:
        return await resolve_approval(current_user.id, approval_id, approve=False)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.get("/audit")
async def get_action_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
):
    """Retorna o histórico de auditoria de todas as ações/ferramentas executadas pela Hermione."""
    logs = await list_action_audit_logs(current_user.id, limit=limit)
    return {"logs": logs, "total": len(logs)}
