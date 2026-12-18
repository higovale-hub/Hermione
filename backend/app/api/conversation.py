"""Endpoints de conversação, histórico e busca."""

import json
import logging
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect, status
from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.agent import process_message, process_message_stream, AgentResponse
from app.core.attachments import AttachmentError, process_message_with_attachment
from app.core.auth import get_current_user, verify_token
from app.core.tool_registry import default_tool_registry
from app.models.conversation import Conversation
from app.models.database import get_db
from app.models.message import Message
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter()


class MessageRequest(BaseModel):
    """Requisição de envio de mensagem."""

    content: str
    conversation_id: str | None = None


class MessageResponse(BaseModel):
    """Resposta do agente."""

    content: str
    conversation_id: str
    intent: str | None = None
    personality_mode: str | None = None
    mood: str = "neutral"
    tool_calls: list[dict] = Field(default_factory=list)
    pending_approvals: list[dict] = Field(default_factory=list)


class AttachmentMessageResponse(MessageResponse):
    """Resposta do agente para mensagens com foto ou arquivo anexado."""

    attachment_name: str
    attachment_type: str
    attachment_summary: str


class ConversationSummaryResponse(BaseModel):
    """Resumo de uma conversa para listagem de histórico e busca."""

    id: str
    user_id: str
    title: str | None = None
    created_at: datetime
    updated_at: datetime
    last_message_preview: str | None = None
    last_personality_mode: str | None = None


class MessageHistoryItem(BaseModel):
    """Item de mensagem retornado no histórico de uma conversa."""

    id: str
    content: str
    role: str
    conversation_id: str
    intent: str | None = None
    personality_mode: str | None = None
    timestamp: datetime


async def _build_conversation_summaries(
    db: AsyncSession,
    conversations: list[Conversation],
) -> list[ConversationSummaryResponse]:
    """Attach latest message preview to each conversation summary."""
    summaries: list[ConversationSummaryResponse] = []
    for conv in conversations:
        last_msg_result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(desc(Message.timestamp))
            .limit(1)
        )
        last_msg = last_msg_result.scalar_one_or_none()
        preview = None
        last_mode = conv.last_personality_mode
        if last_msg is not None:
            preview = last_msg.content[:120]
            if not last_mode and last_msg.personality_mode:
                last_mode = last_msg.personality_mode

        summaries.append(
            ConversationSummaryResponse(
                id=str(conv.id),
                user_id=str(conv.user_id),
                title=conv.title or None,
                created_at=conv.created_at or datetime.now(timezone.utc),
                updated_at=conv.updated_at or datetime.now(timezone.utc),
                last_message_preview=preview,
                last_personality_mode=last_mode,
            )
        )
    return summaries


@router.post("/message", response_model=MessageResponse)
async def send_message(
    request: MessageRequest,
    current_user: User = Depends(get_current_user),
):
    """Envia uma mensagem de texto para o agente.

    Requer autenticação JWT. Processa a mensagem através do Agent Core
    (LangGraph) e retorna a resposta com conversation_id, intent e personality_mode.
    """
    user_id = str(current_user.id)

    agent_response: AgentResponse = await process_message(
        message=request.content,
        user_id=user_id,
        conversation_id=request.conversation_id,
    )

    return MessageResponse(
        content=agent_response.content,
        conversation_id=agent_response.conversation_id,
        intent=agent_response.intent,
        personality_mode=agent_response.personality_mode,
        mood=agent_response.mood,
        tool_calls=agent_response.tool_calls,
        pending_approvals=agent_response.pending_approvals,
    )


@router.get("/tools")
async def list_agent_tools(
    current_user: User = Depends(get_current_user),
):
    """Lista todas as ferramentas agênticas registradas no ToolRegistry da Hermione."""
    return {
        "tools": default_tool_registry.list_metadata(),
        "total": len(default_tool_registry.list_tools()),
    }


@router.post("/attachment", response_model=AttachmentMessageResponse)
async def send_attachment_message(
    file: UploadFile = File(...),
    content: str = Form(default=""),
    conversation_id: str | None = Form(default=None),
    current_user: User = Depends(get_current_user),
):
    """Envia foto da câmera ou arquivo (PDF, Excel, CSV, texto) para análise da Hermione."""
    raw_bytes = await file.read()
    try:
        result = await process_message_with_attachment(
            file_bytes=raw_bytes,
            filename=file.filename or "anexo",
            content_type=file.content_type,
            message=content,
            user_id=str(current_user.id),
            conversation_id=conversation_id or None,
        )
    except AttachmentError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    return AttachmentMessageResponse(**result)


@router.get("/history", response_model=list[ConversationSummaryResponse])
async def list_conversation_history(
    page: int = Query(default=1, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lista as conversas do usuário autenticado paginadas (mais recentes primeiro)."""
    offset = (page - 1) * limit
    result = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(desc(Conversation.updated_at))
        .offset(offset)
        .limit(limit)
    )
    conversations = list(result.scalars().all())
    return await _build_conversation_summaries(db, conversations)


@router.get("/search", response_model=list[ConversationSummaryResponse])
async def search_conversations(
    q: str = Query(..., min_length=2, max_length=200),
    limit: int = Query(default=50, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Busca conversas do usuário por termo no título ou no conteúdo das mensagens."""
    pattern = f"%{q.strip()}%"
    matching_conv_ids_subq = (
        select(Message.conversation_id)
        .where(Message.content.ilike(pattern))
        .distinct()
    )
    result = await db.execute(
        select(Conversation)
        .where(
            Conversation.user_id == current_user.id,
            or_(
                Conversation.title.ilike(pattern),
                Conversation.id.in_(matching_conv_ids_subq),
            ),
        )
        .order_by(desc(Conversation.updated_at))
        .limit(limit)
    )
    conversations = list(result.scalars().all())
    return await _build_conversation_summaries(db, conversations)


@router.get("/{conversation_id}/messages", response_model=list[MessageHistoryItem])
async def get_conversation_messages(
    conversation_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    before: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Retorna mensagens de uma conversa específica em ordem cronológica."""
    conv_result = await db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == current_user.id,
        )
    )
    if conv_result.scalar_one_or_none() is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    stmt = select(Message).where(Message.conversation_id == conversation_id)
    if before:
        try:
            before_dt = datetime.fromisoformat(before.replace("Z", "+00:00"))
            stmt = stmt.where(Message.timestamp < before_dt)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Invalid 'before' cursor timestamp",
            )

    stmt = stmt.order_by(desc(Message.timestamp)).limit(limit)
    msg_result = await db.execute(stmt)
    messages = list(reversed(msg_result.scalars().all()))

    return [
        MessageHistoryItem(
            id=str(m.id),
            content=m.content,
            role=m.role,
            conversation_id=str(m.conversation_id),
            intent=m.intent,
            personality_mode=m.personality_mode,
            timestamp=m.timestamp or datetime.now(timezone.utc),
        )
        for m in messages
    ]


@router.websocket("/ws")
async def websocket_conversation(websocket: WebSocket):
    """WebSocket para conversação em tempo real.

    Verifica JWT do query parameter 'token' na conexão.
    Se nenhum token é fornecido via query param, a primeira mensagem
    recebida é tratada como o token JWT.

    Loop: recebe texto → processa com agent → envia resposta JSON.
    Mensagens vazias ou somente whitespace são ignoradas.
    """
    # Extract token from query parameter
    token = websocket.query_params.get("token")

    # If token is in query param, verify before accepting
    if token:
        try:
            token_payload = verify_token(token)
            user_id = token_payload.user_id
        except Exception:
            await websocket.close(code=1008, reason="Invalid token")
            return
        await websocket.accept()
    else:
        # Accept first, then expect first message to be the token
        await websocket.accept()
        try:
            token = await websocket.receive_text()
        except WebSocketDisconnect:
            return

        try:
            token_payload = verify_token(token)
            user_id = token_payload.user_id
        except Exception:
            await websocket.close(code=1008, reason="Invalid token")
            return

    conversation_id: str | None = None
    default_stream = websocket.query_params.get("stream", "").lower() in ("1", "true", "yes")

    try:
        while True:
            raw_data = await websocket.receive_text()

            # Ignore empty or whitespace-only messages
            if not raw_data.strip():
                continue

            # Support both plain text frames and structured JSON frames
            message_text = raw_data
            use_stream = default_stream
            if raw_data.lstrip().startswith("{"):
                try:
                    parsed = json.loads(raw_data)
                    if isinstance(parsed, dict) and "content" in parsed:
                        message_text = str(parsed.get("content", ""))
                        if not message_text.strip():
                            continue
                        if "stream" in parsed:
                            use_stream = bool(parsed["stream"])
                        if parsed.get("conversation_id"):
                            conversation_id = str(parsed["conversation_id"])
                except (json.JSONDecodeError, ValueError):
                    pass

            if use_stream:
                async for event in process_message_stream(
                    message=message_text,
                    user_id=user_id,
                    conversation_id=conversation_id,
                ):
                    if event.get("conversation_id"):
                        conversation_id = event["conversation_id"]
                    await websocket.send_text(json.dumps(event, ensure_ascii=False))
                continue

            # Legacy single-frame mode (backward compatible)
            agent_response: AgentResponse = await process_message(
                message=message_text,
                user_id=user_id,
                conversation_id=conversation_id,
            )

            # Maintain conversation_id for session continuity
            conversation_id = agent_response.conversation_id

            # Send response as JSON
            response_payload = {
                "content": agent_response.content,
                "conversation_id": agent_response.conversation_id,
                "intent": agent_response.intent,
                "personality_mode": agent_response.personality_mode,
                "mood": agent_response.mood,
                "tool_calls": agent_response.tool_calls,
                "pending_approvals": agent_response.pending_approvals,
            }
            await websocket.send_text(json.dumps(response_payload, ensure_ascii=False))

    except WebSocketDisconnect:
        logger.info("WebSocket disconnected for user %s", user_id)
    except Exception as e:
        logger.error("WebSocket error for user %s: %s", user_id, e)
        try:
            await websocket.close(code=1011, reason="Internal error")
        except Exception:
            pass
