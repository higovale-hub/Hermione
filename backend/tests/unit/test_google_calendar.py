"""Tests for Google OAuth 2.0 encrypted storage, Calendar API v3 client,
conflict detection, 5 calendar agent tools, and /integrations/google endpoints."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any
from unittest.mock import AsyncMock, patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.integrations import router as integrations_router
from app.core.auth import get_current_user
from app.core.google_oauth import (
    build_google_authorize_url,
    decrypt_secret,
    encrypt_secret,
    get_google_integration_status,
    get_valid_google_access_token,
    save_google_tokens,
    verify_oauth_state,
)
from app.core.react_agent import run_react_loop
from app.core.tool_registry import ToolContext, default_tool_registry
from app.models.base import Base
from app.models.integration import UserIntegration
from app.models.user import User


class _ScriptedCalendarLLM:
    supports_tool_calling = True
    provider_name = "scripted_calendar_llm"

    def __init__(self, turns: list[AIMessage]) -> None:
        self.turns = list(turns)

    def bind_tools(self, tools: list[Any]) -> "_ScriptedCalendarLLM":
        return self

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        return self.turns.pop(0) if self.turns else AIMessage(content="Agenda verificada!")


@pytest_asyncio.fixture
async def integrations_db():
    """Isolated in-memory SQLite async DB with users and user_integrations tables."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[User.__table__, UserIntegration.__table__],
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    user = User(
        id=uuid.uuid4(),
        email="calendar@hermione.test",
        hashed_password="hashed",
        name="Higo",
        role="owner",
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()

    yield session_factory, user
    await engine.dispose()


class TestGoogleOAuthEncryptedStorage:
    """Tests for Fernet token encryption, OAuth state JWT, and automatic token refresh."""

    def test_fernet_encrypt_decrypt_roundtrip_hides_plaintext(self):
        secret = "ya29.super-secret-google-token-123"
        cipher = encrypt_secret(secret)
        assert cipher is not None
        assert secret not in cipher
        assert decrypt_secret(cipher) == secret

    def test_build_authorize_url_and_verify_state(self):
        with (
            patch("app.core.google_oauth.settings.google_client_id", "client-id-123"),
            patch("app.core.google_oauth.settings.google_client_secret", "client-secret-456"),
        ):
            url = build_google_authorize_url("user-abc")

        assert "accounts.google.com/o/oauth2/v2/auth" in url
        assert "access_type=offline" in url
        assert "calendar" in url

        state_param = url.split("state=")[1].split("&")[0]
        payload = verify_oauth_state(state_param)
        assert payload["sub"] == "user-abc"
        assert payload["type"] == "google_oauth_state"

    @pytest.mark.asyncio
    async def test_tokens_stored_encrypted_and_auto_refreshed_when_expired(self, integrations_db):
        session_factory, user = integrations_db

        with patch("app.core.google_oauth._get_session_factory", return_value=session_factory):
            await save_google_tokens(
                str(user.id),
                access_token="expired-access-token",
                refresh_token="valid-refresh-token",
                expires_in=-120,  # Already expired
                account_email="higo@gmail.com",
            )

            # Verify ciphertext is stored in DB (not plaintext!)
            async with session_factory() as session:
                row = (
                    await session.execute(
                        select(UserIntegration).where(UserIntegration.user_id == user.id)
                    )
                ).scalar_one()
                assert row.access_token_encrypted != "expired-access-token"
                assert row.refresh_token_encrypted != "valid-refresh-token"
                assert row.account_email == "higo@gmail.com"

            # Trigger automatic refresh
            with patch(
                "app.core.google_oauth._refresh_google_access_token",
                new_callable=AsyncMock,
                return_value={"access_token": "fresh-access-token-999", "expires_in": 3600},
            ) as mock_refresh:
                token = await get_valid_google_access_token(str(user.id))

            assert token == "fresh-access-token-999"
            mock_refresh.assert_awaited_once_with("valid-refresh-token")

            status_info = await get_google_integration_status(str(user.id))
            assert status_info["connected"] is True
            assert status_info["account_email"] == "higo@gmail.com"


class TestGoogleCalendarToolsAndConflicts:
    """Tests for all 5 calendar tools, free slot calculation, and conflict detection."""

    def test_all_5_calendar_tools_registered(self):
        names = {t.name for t in default_tool_registry.list_tools(categories=["calendar"])}
        assert names == {
            "listar_eventos",
            "verificar_horarios_livres",
            "criar_evento",
            "atualizar_evento",
            "cancelar_evento",
        }

    @pytest.mark.asyncio
    async def test_listar_eventos_and_verificar_horarios_livres_in_sao_paulo_tz(self):
        ctx = ToolContext(user_id="user-1", conversation_id="conv-1")
        fake_events_payload = {
            "items": [
                {
                    "id": "ev-1",
                    "summary": "Reunião de Sprint",
                    "start": {"dateTime": "2026-12-24T10:00:00-03:00"},
                    "end": {"dateTime": "2026-12-24T11:30:00-03:00"},
                    "status": "confirmed",
                },
                {
                    "id": "ev-2",
                    "summary": "Almoço com cliente",
                    "start": {"dateTime": "2026-12-24T14:30:00-03:00"},
                    "end": {"dateTime": "2026-12-24T15:30:00-03:00"},
                    "status": "confirmed",
                },
            ]
        }

        with patch("app.core.google_calendar._calendar_request", new_callable=AsyncMock, return_value=fake_events_payload):
            list_ev = await default_tool_registry.execute(
                "listar_eventos",
                {"start_iso": "2026-12-24", "end_iso": "2026-12-24"},
                ctx,
            )
            free_ev = await default_tool_registry.execute(
                "verificar_horarios_livres",
                {"date_iso": "2026-12-24", "duration_minutes": 60, "work_start_hour": 8, "work_end_hour": 18},
                ctx,
            )

        assert list_ev.status == "success"
        list_data = json.loads(list_ev.result)
        assert list_data["count"] == 2
        assert list_data["timezone"] == "America/Sao_Paulo"

        assert free_ev.status == "success"
        free_data = json.loads(free_ev.result)
        slots = [(s["start_time"], s["end_time"]) for s in free_data["free_slots"]]
        assert slots == [("08:00", "10:00"), ("11:30", "14:30"), ("15:30", "18:00")]

    @pytest.mark.asyncio
    async def test_criar_evento_detects_conflict_and_blocks_unless_allowed(self):
        ctx = ToolContext(user_id="user-1", conversation_id="conv-1")
        existing_meeting = {
            "items": [
                {
                    "id": "ev-meeting",
                    "summary": "Reunião com Diretoria",
                    "start": {"dateTime": "2026-12-24T14:30:00-03:00"},
                    "end": {"dateTime": "2026-12-24T15:30:00-03:00"},
                    "status": "confirmed",
                }
            ]
        }
        created_event_resp = {
            "id": "ev-dentista",
            "summary": "Dentista",
            "start": {"dateTime": "2026-12-24T15:00:00-03:00"},
            "end": {"dateTime": "2026-12-24T16:00:00-03:00"},
            "status": "confirmed",
        }

        async def _fake_calendar_req(user_id, method, path, params=None, json_body=None):
            if method == "GET":
                return existing_meeting
            if method == "POST":
                return created_event_resp
            return {}

        with patch("app.core.google_calendar._calendar_request", side_effect=_fake_calendar_req):
            # 1. Default allow_conflicts=False blocks creation and reports the conflict
            blocked = await default_tool_registry.execute(
                "criar_evento",
                {
                    "summary": "Dentista",
                    "start_iso": "2026-12-24T15:00:00-03:00",
                    "duration_minutes": 60,
                },
                ctx,
            )
            assert blocked.status == "success"
            blocked_data = json.loads(blocked.result)
            assert blocked_data["created"] is False
            assert blocked_data["has_conflicts"] is True
            assert blocked_data["conflicts"][0]["summary"] == "Reunião com Diretoria"

            # 2. Explicit allow_conflicts=True proceeds to create
            forced = await default_tool_registry.execute(
                "criar_evento",
                {
                    "summary": "Dentista",
                    "start_iso": "2026-12-24T15:00:00-03:00",
                    "duration_minutes": 60,
                    "allow_conflicts": True,
                },
                ctx,
            )
            forced_data = json.loads(forced.result)
            assert forced_data["created"] is True
            assert forced_data["event"]["id"] == "ev-dentista"

    @pytest.mark.asyncio
    async def test_atualizar_and_cancelar_evento_tools(self):
        ctx = ToolContext(user_id="user-1", conversation_id="conv-1")

        async def _fake_req(user_id, method, path, params=None, json_body=None):
            if method == "GET":
                return {"items": []}
            if method == "PATCH":
                return {
                    "id": "ev-dentista",
                    "summary": "Dentista (Remarcado)",
                    "start": {"dateTime": "2026-12-24T16:00:00-03:00"},
                    "end": {"dateTime": "2026-12-24T17:00:00-03:00"},
                }
            if method == "DELETE":
                return {}
            return {}

        with patch("app.core.google_calendar._calendar_request", side_effect=_fake_req):
            upd = await default_tool_registry.execute(
                "atualizar_evento",
                {
                    "event_id": "ev-dentista",
                    "summary": "Dentista (Remarcado)",
                    "start_iso": "2026-12-24T16:00:00-03:00",
                },
                ctx,
            )
            assert json.loads(upd.result)["updated"] is True
            assert json.loads(upd.result)["event"]["summary"] == "Dentista (Remarcado)"

            canc = await default_tool_registry.execute(
                "cancelar_evento",
                {"event_id": "ev-dentista"},
                ctx,
            )
            assert json.loads(canc.result)["cancelled"] is True

    @pytest.mark.asyncio
    async def test_react_acceptance_scenario_dentist_conflict_then_free_slot(self):
        """Acceptance criterion: 'Marca dentista quinta às 15h e vê se bate com alguma reunião'."""
        ctx = ToolContext(user_id="user-1", conversation_id="conv-accept")
        empty_calendar = {"items": []}
        created_dentist = {
            "id": "ev-dentist-ok",
            "summary": "Dentista",
            "start": {"dateTime": "2026-12-24T15:00:00-03:00"},
            "end": {"dateTime": "2026-12-24T16:00:00-03:00"},
            "status": "confirmed",
        }

        async def _fake_req(user_id, method, path, params=None, json_body=None):
            return empty_calendar if method == "GET" else created_dentist

        llm = _ScriptedCalendarLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "s1", "name": "get_current_datetime", "args": {}},
                        {
                            "id": "s2",
                            "name": "listar_eventos",
                            "args": {"start_iso": "2026-12-24", "end_iso": "2026-12-24"},
                        },
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "s3",
                            "name": "criar_evento",
                            "args": {
                                "summary": "Dentista",
                                "start_iso": "2026-12-24T15:00:00-03:00",
                                "duration_minutes": 60,
                            },
                        }
                    ],
                ),
                AIMessage(
                    content="Verifiquei sua agenda de quinta (24/12): não havia nenhuma reunião às 15h, então já agendei seu Dentista das 15:00 às 16:00!"
                ),
            ]
        )

        with patch("app.core.google_calendar._calendar_request", side_effect=_fake_req):
            result = await run_react_loop(
                [
                    SystemMessage(content="Você é a Hermione."),
                    HumanMessage(content="Marca dentista quinta às 15h e vê se bate com alguma reunião"),
                ],
                context=ctx,
                registry=default_tool_registry,
                llm=llm,
            )

        assert [e.name for e in result.tool_events] == [
            "get_current_datetime",
            "listar_eventos",
            "criar_evento",
        ]
        assert all(e.status == "success" for e in result.tool_events)
        assert "Dentista" in result.content


class TestGoogleIntegrationsRestAPI:
    """Tests for /integrations/google/status, /connect, /callback, and /disconnect."""

    def test_oauth_rest_flow_status_connect_callback_disconnect(self, integrations_db):
        session_factory, user = integrations_db

        app = FastAPI()
        app.include_router(integrations_router, prefix="/integrations")
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        with (
            patch("app.core.google_oauth._get_session_factory", return_value=session_factory),
            patch("app.core.google_oauth.settings.google_client_id", "cid-test"),
            patch("app.core.google_oauth.settings.google_client_secret", "csec-test"),
        ):
            # 1. Initially disconnected
            st0 = client.get("/integrations/google/status")
            assert st0.status_code == 200
            assert st0.json()["connected"] is False
            assert st0.json()["oauth_configured"] is True

            # 2. Request connect URL
            conn_res = client.get("/integrations/google/connect")
            assert conn_res.status_code == 200
            auth_url = conn_res.json()["authorize_url"]
            state_val = auth_url.split("state=")[1].split("&")[0]

            # 3. Simulate Google OAuth callback
            with patch(
                "app.api.integrations.exchange_code_for_tokens",
                new_callable=AsyncMock,
                return_value={
                    "access_token": "acc-tok-123",
                    "refresh_token": "ref-tok-456",
                    "expires_in": 3600,
                    "scope": "https://www.googleapis.com/auth/calendar email",
                    "account_email": "higo@gmail.com",
                },
            ):
                cb_res = client.get(f"/integrations/google/callback?code=authcode-xyz&state={state_val}")
            assert cb_res.status_code == 200
            assert "Google Calendar conectado" in cb_res.text

            # 4. Now connected
            st1 = client.get("/integrations/google/status")
            assert st1.json()["connected"] is True
            assert st1.json()["account_email"] == "higo@gmail.com"

            # 5. Disconnect
            disc = client.delete("/integrations/google/disconnect")
            assert disc.status_code == 200
            assert disc.json()["disconnected"] is True

            st2 = client.get("/integrations/google/status")
            assert st2.json()["connected"] is False
