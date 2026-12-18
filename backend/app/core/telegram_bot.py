"""Telegram Bot Channel — Account linking, multimodal routing (text/voice/photo/doc),
and proactive notifications for Hermione.

Reuses the `user_integrations` table (`provider="telegram"`) created in migration 005.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hmac
import logging
import secrets
from typing import Any
import uuid

import httpx
from sqlalchemy import select

from app.config import settings
from app.models.database import async_session
from app.models.integration import UserIntegration

logger = logging.getLogger(__name__)

TELEGRAM_API_BASE = "https://api.telegram.org"
TELEGRAM_MAX_MESSAGE_LEN = 4000
LINK_CODE_TTL_MINUTES = 10


class TelegramChannelError(Exception):
    """Raised when Telegram channel configuration or API communication fails."""


def _get_session_factory():
    """Indirection helper for easy test injection with in-memory SQLite."""
    return async_session


def is_telegram_configured() -> bool:
    """Return True if a Telegram Bot token is configured."""
    return bool((getattr(settings, "telegram_bot_token", "") or "").strip())


def verify_webhook_secret(header_secret: str | None) -> bool:
    """Validate Telegram's `X-Telegram-Bot-Api-Secret-Token` header safely."""
    expected = (getattr(settings, "telegram_webhook_secret", "") or "").strip()
    if not expected:
        return True
    if not header_secret:
        return False
    return hmac.compare_digest(header_secret.strip(), expected)


def _split_long_text(text: str, limit: int = TELEGRAM_MAX_MESSAGE_LEN) -> list[str]:
    """Split long replies into chunks accepted by Telegram (<= 4096 chars)."""
    cleaned = (text or "").strip()
    if not cleaned:
        return []
    if len(cleaned) <= limit:
        return [cleaned]
    chunks: list[str] = []
    remaining = cleaned
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    return [c for c in chunks if c]


async def send_telegram_message(chat_id: int | str, text: str) -> bool:
    """Send one or more text messages to a Telegram chat via Bot API."""
    token = (getattr(settings, "telegram_bot_token", "") or "").strip()
    if not token:
        logger.warning("Telegram bot token not configured; skipping send_telegram_message")
        return False

    chunks = _split_long_text(text)
    if not chunks:
        return False

    url = f"{TELEGRAM_API_BASE}/bot{token}/sendMessage"
    async with httpx.AsyncClient(timeout=15.0) as client:
        for chunk in chunks:
            resp = await client.post(
                url,
                json={"chat_id": chat_id, "text": chunk},
            )
            if resp.status_code >= 400:
                logger.warning("Telegram sendMessage failed (%s): %s", resp.status_code, resp.text[:300])
                return False
    return True


async def _download_telegram_file(file_id: str) -> tuple[bytes, str]:
    """Resolve `file_id` via getFile and download the binary file from Telegram."""
    token = (getattr(settings, "telegram_bot_token", "") or "").strip()
    if not token:
        raise TelegramChannelError("TELEGRAM_BOT_TOKEN não configurado.")

    async with httpx.AsyncClient(timeout=30.0) as client:
        meta_resp = await client.get(
            f"{TELEGRAM_API_BASE}/bot{token}/getFile",
            params={"file_id": file_id},
        )
        if meta_resp.status_code != 200:
            raise TelegramChannelError("Não foi possível consultar o arquivo no Telegram.")
        meta = meta_resp.json()
        file_path = (meta.get("result") or {}).get("file_path")
        if not file_path:
            raise TelegramChannelError("Telegram não retornou file_path para o anexo.")

        dl_resp = await client.get(f"{TELEGRAM_API_BASE}/file/bot{token}/{file_path}")
        if dl_resp.status_code != 200:
            raise TelegramChannelError("Falha ao baixar o arquivo do Telegram.")
        filename = file_path.rsplit("/", 1)[-1] or "arquivo"
        return dl_resp.content, filename


# ============================================================================
# Account Linking & Status
# ============================================================================


async def generate_telegram_link_code(user_id: str) -> dict[str, Any]:
    """Generate a temporary 10-minute linking code stored on the user's Telegram integration row."""
    user_uuid = uuid.UUID(str(user_id))
    code = f"HRM-{secrets.token_hex(3).upper()}"
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=LINK_CODE_TTL_MINUTES)

    session_factory = _get_session_factory()
    async with session_factory() as session:
        existing = (
            await session.execute(
                select(UserIntegration).where(
                    UserIntegration.user_id == user_uuid,
                    UserIntegration.provider == "telegram",
                )
            )
        ).scalar_one_or_none()

        if existing is not None:
            extra = dict(existing.extra_data or {})
            extra["pending_link_code"] = code
            extra["pending_link_expires_at"] = expires_at.isoformat()
            existing.extra_data = extra
        else:
            session.add(
                UserIntegration(
                    user_id=user_uuid,
                    provider="telegram",
                    scopes=["telegram:chat"],
                    extra_data={
                        "pending_link_code": code,
                        "pending_link_expires_at": expires_at.isoformat(),
                    },
                    is_active=False,
                )
            )
        await session.commit()

    bot_username = (getattr(settings, "telegram_bot_username", "") or "").strip().lstrip("@")
    deep_link = f"https://t.me/{bot_username}?start={code}" if bot_username else None
    return {
        "code": code,
        "expires_at": expires_at.isoformat(),
        "deep_link": deep_link,
        "instructions": f"Envie `/start {code}` para o bot da Hermione no Telegram para vincular sua conta.",
    }


async def _complete_telegram_link(
    code: str,
    chat_id: int | str,
    telegram_username: str | None = None,
) -> tuple[bool, str]:
    """Match a pending linking code and bind `chat_id` to the Hermione user account."""
    normalized = code.strip().upper()
    now = datetime.now(timezone.utc)
    session_factory = _get_session_factory()

    async with session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(UserIntegration).where(UserIntegration.provider == "telegram")
                )
            )
            .scalars()
            .all()
        )

        matched: UserIntegration | None = None
        for row in rows:
            extra = row.extra_data or {}
            if str(extra.get("pending_link_code", "")).upper() == normalized:
                matched = row
                break

        if matched is None:
            return False, "Código de vínculo inválido. Gere um novo código no app da Hermione."

        extra = dict(matched.extra_data or {})
        exp_raw = extra.get("pending_link_expires_at")
        if exp_raw:
            exp_dt = datetime.fromisoformat(str(exp_raw).replace("Z", "+00:00"))
            if exp_dt.tzinfo is None:
                exp_dt = exp_dt.replace(tzinfo=timezone.utc)
            if exp_dt < now:
                return False, "Esse código expirou. Gere um novo código no app da Hermione."

        extra.pop("pending_link_code", None)
        extra.pop("pending_link_expires_at", None)
        extra["chat_id"] = str(chat_id)
        if telegram_username:
            extra["telegram_username"] = telegram_username
        extra["linked_at"] = now.isoformat()
        extra.setdefault("conversation_id", str(uuid.uuid4()))

        matched.extra_data = extra
        matched.account_email = f"@{telegram_username}" if telegram_username else str(chat_id)
        matched.is_active = True
        await session.commit()

    return (
        True,
        "✅ Conta vinculada com sucesso à Hermione! Agora você pode me enviar mensagens de texto, "
        "áudio, fotos ou documentos (PDF/planilhas) por aqui — e também receberá seus lembretes "
        "e resumos diretamente no Telegram.",
    )


async def _find_user_by_chat_id(chat_id: int | str) -> tuple[str, str] | None:
    """Return `(user_id, conversation_id)` for a linked Telegram `chat_id`, or None."""
    target = str(chat_id)
    session_factory = _get_session_factory()
    async with session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(UserIntegration).where(
                        UserIntegration.provider == "telegram",
                        UserIntegration.is_active == True,  # noqa: E712
                    )
                )
            )
            .scalars()
            .all()
        )
        for row in rows:
            extra = row.extra_data or {}
            if str(extra.get("chat_id", "")) == target:
                conv_id = str(extra.get("conversation_id") or uuid.uuid4())
                if not extra.get("conversation_id"):
                    row.extra_data = {**extra, "conversation_id": conv_id}
                    await session.commit()
                return str(row.user_id), conv_id
    return None


async def get_telegram_integration_status(user_id: str) -> dict[str, Any]:
    """Return Telegram connection status for the authenticated Hermione user."""
    user_uuid = uuid.UUID(str(user_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        row = (
            await session.execute(
                select(UserIntegration).where(
                    UserIntegration.user_id == user_uuid,
                    UserIntegration.provider == "telegram",
                )
            )
        ).scalar_one_or_none()

    extra = (row.extra_data or {}) if row else {}
    connected = bool(row is not None and row.is_active and extra.get("chat_id"))
    return {
        "provider": "telegram",
        "bot_configured": is_telegram_configured(),
        "connected": connected,
        "chat_id": extra.get("chat_id") if connected else None,
        "telegram_username": extra.get("telegram_username") if connected else None,
        "linked_at": extra.get("linked_at") if connected else None,
    }


async def disconnect_telegram_integration(user_id: str) -> bool:
    """Unlink Telegram from the user's Hermione account."""
    user_uuid = uuid.UUID(str(user_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        row = (
            await session.execute(
                select(UserIntegration).where(
                    UserIntegration.user_id == user_uuid,
                    UserIntegration.provider == "telegram",
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return False
        await session.delete(row)
        await session.commit()
        return True


async def send_proactive_telegram_notification(
    user_id: str,
    *,
    title: str,
    body: str,
) -> bool:
    """Deliver a proactive notification (reminder, morning briefing, alert) to the user's Telegram."""
    status_info = await get_telegram_integration_status(user_id)
    chat_id = status_info.get("chat_id")
    if not status_info.get("connected") or not chat_id:
        return False
    formatted = f"🔔 {title.strip()}\n\n{body.strip()}" if title.strip() else body.strip()
    return await send_telegram_message(chat_id, formatted)


# ============================================================================
# Webhook Update Processor (Text, Voice/Audio, Photo, Document)
# ============================================================================


async def _transcribe_audio_bytes(audio_bytes: bytes, filename: str) -> str:
    """Transcribe Telegram voice/audio bytes using Hermione's VoiceEngine."""
    from app.core.voice import VoiceEngine

    engine = VoiceEngine()
    return await engine.transcribe(audio_bytes, filename=filename)


async def handle_telegram_update(update: dict[str, Any]) -> dict[str, Any]:
    """Process an incoming Telegram Bot API update and reply in the same chat."""
    from app.core.agent import process_message
    from app.core.attachments import process_message_with_attachment

    msg = update.get("message") or update.get("edited_message")
    if not isinstance(msg, dict):
        return {"handled": False, "reason": "no_message"}

    chat = msg.get("chat") or {}
    chat_id = chat.get("id")
    if chat_id is None:
        return {"handled": False, "reason": "no_chat_id"}

    from_user = msg.get("from") or {}
    tg_username = from_user.get("username")
    text = (msg.get("text") or "").strip()
    caption = (msg.get("caption") or "").strip()

    # 1. Handle /start <code> or /vincular <code> linking commands
    if text.startswith("/start") or text.startswith("/vincular"):
        parts = text.split(maxsplit=1)
        if len(parts) == 2 and parts[1].strip():
            ok, reply = await _complete_telegram_link(parts[1].strip(), chat_id, tg_username)
            await send_telegram_message(chat_id, reply)
            return {"handled": True, "action": "link", "linked": ok}
        await send_telegram_message(
            chat_id,
            "Olá! Eu sou a Hermione 💜\nPara vincular sua conta, gere um código no app da Hermione "
            "e envie `/start SEU-CODIGO` por aqui.",
        )
        return {"handled": True, "action": "start_help"}

    # 2. Resolve linked Hermione user
    linked = await _find_user_by_chat_id(chat_id)
    if linked is None:
        await send_telegram_message(
            chat_id,
            "Sua conta ainda não está vinculada à Hermione. "
            "Gere um código de vínculo no app (POST /api/v1/integrations/telegram/link-code) "
            "e envie `/start CODIGO` aqui.",
        )
        return {"handled": True, "action": "unlinked"}

    user_id, conversation_id = linked

    # 3. Voice / Audio message -> transcribe -> agent
    voice_obj = msg.get("voice") or msg.get("audio")
    if isinstance(voice_obj, dict) and voice_obj.get("file_id"):
        try:
            audio_bytes, filename = await _download_telegram_file(voice_obj["file_id"])
            transcript = await _transcribe_audio_bytes(audio_bytes, filename)
            if not transcript or not transcript.strip():
                await send_telegram_message(
                    chat_id,
                    "Não consegui entender o áudio. Pode tentar falar novamente ou mandar por texto?",
                )
                return {"handled": True, "action": "voice_empty"}

            agent_resp = await process_message(
                message=transcript.strip(),
                user_id=user_id,
                conversation_id=conversation_id,
            )
            reply_text = f"🎙️ \"{transcript.strip()}\"\n\n{agent_resp.content}"
            await send_telegram_message(chat_id, reply_text)
            return {
                "handled": True,
                "action": "voice",
                "transcript": transcript.strip(),
                "reply": agent_resp.content,
            }
        except Exception as exc:
            logger.warning("Telegram voice handling failed: %s", exc)
            await send_telegram_message(chat_id, "Tive um problema ao processar seu áudio agora. Tente novamente!")
            return {"handled": True, "action": "voice_error", "error": str(exc)}

    # 4. Photo or Document -> download -> process_message_with_attachment
    photo_list = msg.get("photo")
    doc_obj = msg.get("document")
    if (isinstance(photo_list, list) and photo_list) or (isinstance(doc_obj, dict) and doc_obj.get("file_id")):
        try:
            if isinstance(photo_list, list) and photo_list:
                best_photo = photo_list[-1]
                file_bytes, filename = await _download_telegram_file(best_photo["file_id"])
                content_type = "image/jpeg"
                if "." not in filename:
                    filename = f"{filename}.jpg"
            else:
                file_bytes, dl_name = await _download_telegram_file(doc_obj["file_id"])
                filename = doc_obj.get("file_name") or dl_name
                content_type = doc_obj.get("mime_type")

            att_result = await process_message_with_attachment(
                file_bytes=file_bytes,
                filename=filename,
                content_type=content_type,
                message=caption,
                user_id=user_id,
                conversation_id=conversation_id,
            )
            reply_content = att_result.get("content", "Arquivo analisado!")
            await send_telegram_message(chat_id, reply_content)
            return {
                "handled": True,
                "action": "attachment",
                "filename": filename,
                "reply": reply_content,
            }
        except Exception as exc:
            logger.warning("Telegram attachment handling failed: %s", exc)
            await send_telegram_message(
                chat_id,
                "Não consegui ler esse anexo. Aceito fotos, PDFs, planilhas Excel/CSV e arquivos de texto!",
            )
            return {"handled": True, "action": "attachment_error", "error": str(exc)}

    # 5. Plain text message -> agent ReAct loop
    if text:
        agent_resp = await process_message(
            message=text,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        await send_telegram_message(chat_id, agent_resp.content)
        return {
            "handled": True,
            "action": "text",
            "reply": agent_resp.content,
            "tool_calls": agent_resp.tool_calls,
        }

    return {"handled": False, "reason": "unsupported_message_type"}
