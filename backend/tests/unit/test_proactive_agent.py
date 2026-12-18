"""Tests for Proactive Agent (Phase 3 - Card #7):
- Due reminders automatic dispatch (one-shot & recurring)
- agent_prompt & morning_briefing routines in RoutineScheduler
- Multi-channel proactive delivery (FCM Push + Telegram)
- Morning Briefing API endpoints & agent tools
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from unittest.mock import AsyncMock, patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.routines import router as routines_router
from app.core.agent import AgentResponse
from app.core.auth import get_current_user
from app.core.fcm_service import PushDeliveryResult
from app.core.proactive import (
    deliver_proactive_alert,
    dispatch_due_reminders,
    generate_morning_briefing,
)
from app.core.routine_scheduler import RoutineScheduler
from app.core.search import SearchResult
from app.core.tool_registry import ToolContext, default_tool_registry
from app.models.base import Base
from app.models.database import get_db
from app.models.productivity import PersonalTask, Reminder
from app.models.routine import Routine
from app.models.user import User


@pytest_asyncio.fixture
async def proactive_db():
    """Isolated in-memory SQLite async DB with users, routines, tasks, and reminders."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                User.__table__,
                Routine.__table__,
                PersonalTask.__table__,
                Reminder.__table__,
            ],
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    user = User(
        id=uuid.uuid4(),
        email="proactive@hermione.test",
        hashed_password="hashed",
        name="Higo",
        role="owner",
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()

    yield session_factory, user
    await engine.dispose()


class TestDueRemindersDispatch:
    """Tests for automatic reminder firing (one-shot, recurring, and future)."""

    @pytest.mark.asyncio
    async def test_dispatches_due_reminders_and_advances_daily_recurrence(self, proactive_db):
        session_factory, user = proactive_db
        now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)

        async with session_factory() as session:
            rem_once = Reminder(
                user_id=user.id,
                title="Enviar contrato",
                notes="Anexar PDF assinado",
                remind_at=now - timedelta(minutes=2),
                status="scheduled",
                recurrence="none",
            )
            rem_daily = Reminder(
                user_id=user.id,
                title="Tomar creatina",
                remind_at=now - timedelta(minutes=1),
                status="scheduled",
                recurrence="daily",
            )
            rem_future = Reminder(
                user_id=user.id,
                title="Reunião de amanhã",
                remind_at=now + timedelta(hours=5),
                status="scheduled",
                recurrence="none",
            )
            session.add_all([rem_once, rem_daily, rem_future])
            await session.commit()

        delivered_titles: list[str] = []

        async def _fake_deliver(user_id, *, title, body, category="reminder", data=None):
            delivered_titles.append(title)
            return {"push_sent": 1, "telegram_sent": True, "delivered": True}

        with (
            patch("app.core.proactive._get_session_factory", return_value=session_factory),
            patch("app.core.proactive.deliver_proactive_alert", side_effect=_fake_deliver),
        ):
            count = await dispatch_due_reminders(now=now)

        assert count == 2
        assert any("Enviar contrato" in t for t in delivered_titles)
        assert any("Tomar creatina" in t for t in delivered_titles)
        assert not any("amanhã" in t for t in delivered_titles)

        async with session_factory() as session:
            rows = {
                r.title: r
                for r in (await session.execute(select(Reminder))).scalars().all()
            }
            assert rows["Enviar contrato"].status == "sent"
            assert rows["Tomar creatina"].status == "scheduled"
            # Daily reminder rescheduled +1 day
            next_dt = rows["Tomar creatina"].remind_at
            if next_dt.tzinfo is None:
                next_dt = next_dt.replace(tzinfo=timezone.utc)
            assert next_dt > now
            assert rows["Reunião de amanhã"].status == "scheduled"


class TestMorningBriefingAndDelivery:
    """Tests for Morning Briefing composition and multi-channel delivery (FCM + Telegram)."""

    @pytest.mark.asyncio
    async def test_deliver_proactive_alert_uses_both_fcm_and_telegram(self, proactive_db):
        _, user = proactive_db
        with (
            patch(
                "app.core.fcm_service.fcm_service.send_to_user",
                new_callable=AsyncMock,
                return_value=PushDeliveryResult(sent=2, failed=0),
            ) as mock_fcm,
            patch(
                "app.core.telegram_bot.send_proactive_telegram_notification",
                new_callable=AsyncMock,
                return_value=True,
            ) as mock_tg,
        ):
            res = await deliver_proactive_alert(
                user.id,
                title="Briefing Matinal",
                body="Bom dia! Você tem 2 reuniões.",
            )

        assert res["push_sent"] == 2
        assert res["telegram_sent"] is True
        assert res["delivered"] is True
        mock_fcm.assert_awaited_once()
        mock_tg.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_generate_morning_briefing_combines_agenda_tasks_weather_and_emails(self, proactive_db):
        session_factory, user = proactive_db
        async with session_factory() as session:
            session.add(
                PersonalTask(
                    user_id=user.id,
                    title="Fechar relatório financeiro",
                    priority="high",
                    status="pending",
                )
            )
            await session.commit()

        fake_cal = {
            "events": [
                {"summary": "Daily com equipe", "start_local": "18/12/2026 09:00"},
            ]
        }
        fake_gmail = {
            "emails": [
                {"subject": "Proposta aprovada", "from": "cliente@empresa.com"},
            ]
        }
        fake_weather = [
            SearchResult(title="Clima SP", snippet="Sol com nuvens, máxima de 27°C.", url="", source="tavily")
        ]

        with (
            patch("app.core.proactive._get_session_factory", return_value=session_factory),
            patch("app.core.google_calendar.list_calendar_events", new_callable=AsyncMock, return_value=fake_cal),
            patch("app.core.google_gmail.summarize_unread_emails", new_callable=AsyncMock, return_value=fake_gmail),
            patch("app.core.search.web_search", new_callable=AsyncMock, return_value=fake_weather),
            patch(
                "app.core.proactive.deliver_proactive_alert",
                new_callable=AsyncMock,
                return_value={"push_sent": 1, "telegram_sent": True, "delivered": True},
            ) as mock_deliver,
        ):
            briefing = await generate_morning_briefing(user.id, city="São Paulo", deliver=True)

        assert briefing["counts"]["calendar_events"] == 1
        assert briefing["counts"]["pending_tasks"] == 1
        assert briefing["counts"]["important_emails"] == 1
        assert "Daily com equipe" in briefing["summary"]
        assert "Fechar relatório financeiro" in briefing["summary"]
        assert "Proposta aprovada" in briefing["summary"]
        assert "27°C" in briefing["summary"]
        mock_deliver.assert_awaited_once()


class TestSchedulerAgentPromptAndEndpoints:
    """Tests for agent_prompt routines in RoutineScheduler and Morning Briefing API/tools."""

    @pytest.mark.asyncio
    async def test_scheduler_runs_agent_prompt_routine_and_dispatches_reminders(self, proactive_db):
        session_factory, user = proactive_db
        # Friday 2026-12-18 07:30
        fire_time = datetime(2026, 12, 18, 7, 30, tzinfo=timezone.utc)

        async with session_factory() as session:
            session.add(
                Routine(
                    user_id=user.id,
                    name="Resumo Financeiro",
                    trigger={"type": "time", "time": "07:30", "days": ["fri"]},
                    actions=[
                        {
                            "type": "agent_prompt",
                            "prompt": "Liste minhas tarefas urgentes e dê uma dica de foco.",
                        }
                    ],
                    is_active=True,
                )
            )
            await session.commit()

        scheduler = RoutineScheduler(mqtt_manager=None)
        fake_agent_resp = AgentResponse(
            content="Você tem 1 tarefa urgente: Fechar relatório!",
            conversation_id="routine:1",
            intent="conversation",
        )

        with (
            patch("app.core.routine_scheduler.async_session", session_factory),
            patch("app.core.proactive._get_session_factory", return_value=session_factory),
            patch("app.core.agent.process_message", new_callable=AsyncMock, return_value=fake_agent_resp) as mock_agent,
            patch(
                "app.core.proactive.deliver_proactive_alert",
                new_callable=AsyncMock,
                return_value={"push_sent": 1, "telegram_sent": True, "delivered": True},
            ) as mock_deliver,
        ):
            triggered = await scheduler.evaluate_once(now=fire_time)

        assert triggered == 1
        mock_agent.assert_awaited_once()
        mock_deliver.assert_awaited_once()
        assert "Fechar relatório" in mock_deliver.call_args.kwargs["body"]

    @pytest.mark.asyncio
    async def test_proactive_tools_registered_and_configure_morning_briefing(self, proactive_db):
        session_factory, user = proactive_db
        names = {t.name for t in default_tool_registry.list_tools(categories=["proactive"])}
        assert names == {"configurar_briefing_matinal", "gerar_briefing_agora"}

        ctx = ToolContext(user_id=str(user.id), conversation_id="conv-p1")
        with patch("app.core.proactive_tools._get_session_factory", return_value=session_factory):
            ev = await default_tool_registry.execute(
                "configurar_briefing_matinal",
                {"time_hhmm": "07:30", "city": "Rio de Janeiro", "days": ["mon", "tue", "wed", "thu", "fri"]},
                ctx,
            )

        assert ev.status == "success"
        data = json.loads(ev.result)
        assert data["action"] == "created"
        assert data["time"] == "07:30"
        assert data["city"] == "Rio de Janeiro"

    def test_routines_morning_briefing_rest_endpoints(self, proactive_db):
        session_factory, user = proactive_db
        app = FastAPI()
        app.include_router(routines_router, prefix="/routines")

        async def _override_db():
            async with session_factory() as session:
                yield session
                await session.commit()

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = lambda: user
        client = TestClient(app)

        res = client.post(
            "/routines/morning-briefing",
            json={"time": "07:15", "city": "Belo Horizonte", "days": ["mon", "wed", "fri"]},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["name"] == "Briefing Matinal"
        assert body["trigger"]["time"] == "07:15"
        assert body["actions"][0]["type"] == "morning_briefing"

        with patch(
            "app.core.proactive.generate_morning_briefing",
            new_callable=AsyncMock,
            return_value={"date": "2026-12-18", "city": "Belo Horizonte", "summary": "☀️ Bom dia!", "counts": {}},
        ):
            run_res = client.post("/routines/morning-briefing/run-now", json={"city": "Belo Horizonte", "deliver": False})
        assert run_res.status_code == 200
        assert "Bom dia" in run_res.json()["summary"]
