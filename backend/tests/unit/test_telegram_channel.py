"""Tests for Telegram Bot Channel: webhook security, account linking, text/voice/photo/doc routing,
and proactive notifications."""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.telegram import router as telegram_router
from app.core.agent import AgentResponse
from app.core.auth import get_current_user
from app.core.telegram_bot import send_proactive_telegram_notification
from app.models.base import Base
from app.models.integration import UserIntegration
from app.models.user import User


@pytest_asyncio.fixture
async def tg_db():
    """Isolated in-memory SQLite async DB with users and user_integrations."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[User.__table__, UserIntegration.__table__],
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    user = User(
        id=uuid.uuid4(),
        email="tg@hermione.test",
        hashed_password="hashed",
        name="Higo",
        role="owner",
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()

    yield session_factory, user
    await engine.dispose()


class TestTelegramChannelEndToEnd:
    """Full tests for webhook auth, account link, multimodal routing, and proactive delivery."""

    def test_webhook_rejects_invalid_secret_token(self, tg_db):
        session_factory, user = tg_db
        app = FastAPI()
        app.include_router(telegram_router, prefix="/integrations/telegram")
        client = TestClient(app)

        with patch("app.core.telegram_bot.settings.telegram_webhook_secret", "super-secret-xyz"):
            res = client.post(
                "/integrations/telegram/webhook",
                json={"message": {"chat": {"id": 999}, "text": "oi"}},
                headers={"X-Telegram-Bot-Api-Secret-Token": "wrong-secret"},
            )
        assert res.status_code == 403

    def test_link_flow_text_voice_photo_document_and_proactive_notifications(self, tg_db):
        session_factory, user = tg_db

        app = FastAPI()
        app.include_router(telegram_router, prefix="/integrations/telegram")
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        sent_messages: list[tuple[str, str]] = []

        async def _fake_send(chat_id, text):
            sent_messages.append((str(chat_id), text))
            return True

        with (
            patch("app.core.telegram_bot._get_session_factory", return_value=session_factory),
            patch("app.core.telegram_bot.settings.telegram_bot_token", "12345:fake-bot-token"),
            patch("app.core.telegram_bot.settings.telegram_webhook_secret", "sec-123"),
            patch("app.core.telegram_bot.settings.telegram_bot_username", "HermioneAI_bot"),
            patch("app.core.telegram_bot.send_telegram_message", side_effect=_fake_send),
        ):
            # 1. Initially disconnected
            st0 = client.get("/integrations/telegram/status")
            assert st0.status_code == 200
            assert st0.json()["connected"] is False
            assert st0.json()["bot_configured"] is True

            # 2. Generate linking code
            code_res = client.post("/integrations/telegram/link-code")
            assert code_res.status_code == 200
            code = code_res.json()["code"]
            assert code.startswith("HRM-")
            assert f"start={code}" in code_res.json()["deep_link"]

            # 3. Complete linking via /start <code> webhook
            link_res = client.post(
                "/integrations/telegram/webhook",
                headers={"X-Telegram-Bot-Api-Secret-Token": "sec-123"},
                json={
                    "message": {
                        "chat": {"id": 551199999},
                        "from": {"username": "higovale"},
                        "text": f"/start {code}",
                    }
                },
            )
            assert link_res.status_code == 200
            assert link_res.json()["linked"] is True
            assert "vinculada com sucesso" in sent_messages[-1][1].lower()

            # Status is now connected
            st1 = client.get("/integrations/telegram/status")
            assert st1.json()["connected"] is True
            assert st1.json()["chat_id"] == "551199999"
            assert st1.json()["telegram_username"] == "higovale"

            # 4. Text message routed to process_message
            fake_agent_resp = AgentResponse(
                content="Tarefa criada e agenda conferida!",
                conversation_id="conv-tg-1",
                intent="conversation",
                personality_mode="nerd",
                tool_calls=[{"name": "create_task", "status": "success"}],
            )
            with patch("app.core.agent.process_message", new_callable=AsyncMock, return_value=fake_agent_resp) as mock_proc:
                txt_res = client.post(
                    "/integrations/telegram/webhook",
                    headers={"X-Telegram-Bot-Api-Secret-Token": "sec-123"},
                    json={"message": {"chat": {"id": 551199999}, "text": "Cria tarefa pagar internet"}},
                )
            assert txt_res.status_code == 200
            assert txt_res.json()["action"] == "text"
            assert sent_messages[-1][1] == "Tarefa criada e agenda conferida!"
            mock_proc.assert_awaited_once()
            assert mock_proc.call_args.kwargs["user_id"] == str(user.id)

            # 5. Voice message -> download -> transcribe -> process_message
            with (
                patch(
                    "app.core.telegram_bot._download_telegram_file",
                    new_callable=AsyncMock,
                    return_value=(b"fake-ogg-bytes", "voice_01.ogg"),
                ),
                patch(
                    "app.core.telegram_bot._transcribe_audio_bytes",
                    new_callable=AsyncMock,
                    return_value="Me lembra em 20 minutos do café",
                ),
                patch(
                    "app.core.agent.process_message",
                    new_callable=AsyncMock,
                    return_value=AgentResponse(
                        content="Lembrete agendado para daqui a 20 minutos!",
                        conversation_id="conv-tg-1",
                        intent="conversation",
                    ),
                ),
            ):
                voice_res = client.post(
                    "/integrations/telegram/webhook",
                    headers={"X-Telegram-Bot-Api-Secret-Token": "sec-123"},
                    json={"message": {"chat": {"id": 551199999}, "voice": {"file_id": "voice-id-1"}}},
                )
            assert voice_res.status_code == 200
            assert voice_res.json()["action"] == "voice"
            assert "Me lembra em 20 minutos do café" in sent_messages[-1][1]

            # 6. Photo / Document -> download -> process_message_with_attachment
            with (
                patch(
                    "app.core.telegram_bot._download_telegram_file",
                    new_callable=AsyncMock,
                    return_value=(b"%PDF-1.4 fake", "exame.pdf"),
                ),
                patch(
                    "app.core.attachments.process_message_with_attachment",
                    new_callable=AsyncMock,
                    return_value={"content": "Analisei seu PDF exame.pdf: glicemia 88 mg/dL."},
                ) as mock_att,
            ):
                doc_res = client.post(
                    "/integrations/telegram/webhook",
                    headers={"X-Telegram-Bot-Api-Secret-Token": "sec-123"},
                    json={
                        "message": {
                            "chat": {"id": 551199999},
                            "caption": "Analisa esse exame",
                            "document": {
                                "file_id": "doc-id-1",
                                "file_name": "exame.pdf",
                                "mime_type": "application/pdf",
                            },
                        }
                    },
                )
            assert doc_res.status_code == 200
            assert doc_res.json()["action"] == "attachment"
            assert "glicemia 88" in sent_messages[-1][1]
            mock_att.assert_awaited_once()

            # 7. Proactive notification test endpoint
            test_res = client.post(
                "/integrations/telegram/test",
                json={"title": "Briefing Matinal", "body": "Você tem 2 reuniões hoje."},
            )
            assert test_res.status_code == 200
            assert test_res.json()["sent"] is True
            assert "Briefing Matinal" in sent_messages[-1][1]

            # 8. Disconnect
            disc_res = client.delete("/integrations/telegram/disconnect")
            assert disc_res.status_code == 200
            assert disc_res.json()["disconnected"] is True
            assert client.get("/integrations/telegram/status").json()["connected"] is False

    @pytest.mark.asyncio
    async def test_proactive_helper_returns_false_when_user_not_linked(self, tg_db):
        session_factory, user = tg_db
        with patch("app.core.telegram_bot._get_session_factory", return_value=session_factory):
            ok = await send_proactive_telegram_notification(
                str(user.id),
                title="Lembrete",
                body="Beber água",
            )
        assert ok is False
