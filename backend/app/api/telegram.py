"""Telegram Bot Webhook & Account Linking REST API (/api/v1/integrations/telegram/*)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.core.auth import get_current_user
from app.core.telegram_bot import (
    disconnect_telegram_integration,
    generate_telegram_link_code,
    get_telegram_integration_status,
    handle_telegram_update,
    send_proactive_telegram_notification,
    verify_webhook_secret,
)
from app.models.user import User

router = APIRouter()


class TelegramTestMessageRequest(BaseModel):
    title: str = Field(default="Hermione", max_length=120)
    body: str = Field(
        default="Teste de notificação proativa pelo Telegram concluído com sucesso! 💜",
        max_length=2000,
    )


@router.get("/status")
async def telegram_status(current_user: User = Depends(get_current_user)):
    """Retorna o status da integração Telegram do usuário autenticado."""
    return await get_telegram_integration_status(str(current_user.id))


@router.post("/link-code")
async def telegram_generate_link_code(current_user: User = Depends(get_current_user)):
    """Gera código temporário (10 min) para vincular o chat Telegram à conta Hermione."""
    return await generate_telegram_link_code(str(current_user.id))


@router.post("/test")
async def telegram_send_test(
    payload: TelegramTestMessageRequest | None = None,
    current_user: User = Depends(get_current_user),
):
    """Envia uma mensagem proativa de teste para o Telegram vinculado do usuário."""
    req = payload or TelegramTestMessageRequest()
    sent = await send_proactive_telegram_notification(
        str(current_user.id),
        title=req.title,
        body=req.body,
    )
    if not sent:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Telegram não vinculado ou TELEGRAM_BOT_TOKEN não configurado.",
        )
    return {"sent": True}


@router.delete("/disconnect")
async def telegram_disconnect(current_user: User = Depends(get_current_user)):
    """Desvincula o Telegram da conta do usuário."""
    removed = await disconnect_telegram_integration(str(current_user.id))
    return {"provider": "telegram", "disconnected": removed}


@router.post("/webhook")
async def telegram_webhook(
    update: dict[str, Any],
    x_telegram_bot_api_secret_token: str | None = Header(default=None),
):
    """Webhook oficial do Telegram Bot API protegido por X-Telegram-Bot-Api-Secret-Token."""
    if not verify_webhook_secret(x_telegram_bot_api_secret_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid Telegram webhook secret token.",
        )
    result = await handle_telegram_update(update)
    return {"ok": True, **result}
