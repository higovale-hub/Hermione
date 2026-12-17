"""Tests for Personal Assistant (Tasks, Reminders, Notes/Lists): REST CRUD + Agent Tools + ReAct."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from typing import Any
from unittest.mock import patch
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.productivity import notes_router, reminders_router, tasks_router
from app.core.auth import get_current_user
from app.core.react_agent import run_react_loop
from app.core.tool_registry import ToolContext, default_tool_registry
from app.models.base import Base
from app.models.database import get_db
from app.models.productivity import PersonalNote, PersonalTask, Reminder
from app.models.user import User


class _ScriptedLLM:
    supports_tool_calling = True
    provider_name = "scripted_productivity_llm"

    def __init__(self, turns: list[AIMessage]) -> None:
        self.turns = list(turns)

    def bind_tools(self, tools: list[Any]) -> "_ScriptedLLM":
        return self

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        return self.turns.pop(0) if self.turns else AIMessage(content="Tudo anotado!")


@pytest_asyncio.fixture
async def prod_db():
    """Isolated in-memory SQLite async database with users, tasks, reminders, and notes tables."""
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                User.__table__,
                PersonalTask.__table__,
                Reminder.__table__,
                PersonalNote.__table__,
            ],
        )

    session_factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    user = User(
        id=uuid.uuid4(),
        email="agente@hermione.test",
        hashed_password="hashed",
        name="Higo",
        role="owner",
    )
    async with session_factory() as session:
        session.add(user)
        await session.commit()

    yield session_factory, user
    await engine.dispose()


class TestProductivityToolsAndReAct:
    """Tests for all 8 productivity agent tools and multi-tool ReAct chaining."""

    def test_all_8_productivity_tools_registered_in_default_registry(self):
        names = {t.name for t in default_tool_registry.list_tools(categories=["productivity"])}
        assert names == {
            "create_task",
            "list_tasks",
            "complete_task",
            "create_reminder",
            "list_reminders",
            "snooze_or_cancel_reminder",
            "save_note_or_list",
            "list_notes",
        }

    @pytest.mark.asyncio
    async def test_tasks_reminders_and_shopping_list_tools_crud(self, prod_db):
        session_factory, user = prod_db
        ctx = ToolContext(user_id=str(user.id), conversation_id="conv-prod-1")

        with patch("app.core.productivity_tools._get_session_factory", return_value=session_factory):
            # 1. Create + list + complete task
            t_create = await default_tool_registry.execute(
                "create_task",
                {"title": "Pagar conta de energia", "priority": "high"},
                ctx,
            )
            assert t_create.status == "success"
            created_task = json.loads(t_create.result)
            assert created_task["created"] is True

            t_list = await default_tool_registry.execute("list_tasks", {"status": "pending"}, ctx)
            assert json.loads(t_list.result)["count"] == 1

            t_done = await default_tool_registry.execute(
                "complete_task",
                {"title_query": "conta de energia"},
                ctx,
            )
            assert json.loads(t_done.result)["completed"] is True
            assert json.loads(t_done.result)["status"] == "done"

            # 2. Create + list + snooze reminder
            r_create = await default_tool_registry.execute(
                "create_reminder",
                {"title": "Tomar vitamina D", "in_minutes": 45, "recurrence": "daily"},
                ctx,
            )
            assert r_create.status == "success"
            rem_data = json.loads(r_create.result)
            assert rem_data["created"] is True

            r_list = await default_tool_registry.execute("list_reminders", {}, ctx)
            assert json.loads(r_list.result)["count"] == 1

            r_snooze = await default_tool_registry.execute(
                "snooze_or_cancel_reminder",
                {"action": "snooze", "title_query": "vitamina", "snooze_minutes": 20},
                ctx,
            )
            assert json.loads(r_snooze.result)["status"] == "snoozed"

            # 3. Create shopping list + append items without duplicating existing ones
            n1 = await default_tool_registry.execute(
                "save_note_or_list",
                {
                    "title": "Lista de Compras",
                    "category": "shopping_list",
                    "items": ["Leite", "Café"],
                },
                ctx,
            )
            assert json.loads(n1.result)["action"] == "created"

            n2 = await default_tool_registry.execute(
                "save_note_or_list",
                {
                    "title": "Lista de Compras",
                    "category": "shopping_list",
                    "items": ["Café", "Pão integral", "Ovos"],
                },
                ctx,
            )
            n2_data = json.loads(n2.result)
            assert n2_data["action"] == "updated"
            item_texts = [it["text"] for it in n2_data["items"]]
            assert item_texts == ["Leite", "Café", "Pão integral", "Ovos"]

            n_list = await default_tool_registry.execute(
                "list_notes",
                {"category": "shopping_list"},
                ctx,
            )
            assert json.loads(n_list.result)["count"] == 1

    @pytest.mark.asyncio
    async def test_react_chains_task_reminder_and_shopping_list_in_one_turn(self, prod_db):
        """User asks in a single message to add a task, a reminder, and shopping items."""
        session_factory, user = prod_db
        ctx = ToolContext(user_id=str(user.id), conversation_id="conv-prod-react")

        llm = _ScriptedLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {"id": "p1", "name": "create_task", "args": {"title": "Revisar relatório mensal", "priority": "high"}},
                        {"id": "p2", "name": "create_reminder", "args": {"title": "Reunião com equipe", "in_minutes": 60}},
                        {
                            "id": "p3",
                            "name": "save_note_or_list",
                            "args": {
                                "title": "Lista de Compras",
                                "category": "shopping_list",
                                "items": ["Banana", "Aveia"],
                            },
                        },
                    ],
                ),
                AIMessage(
                    content="Pronto! Criei sua tarefa de alta prioridade, agendei o lembrete em 1h e adicionei banana e aveia à lista de compras."
                ),
            ]
        )

        with patch("app.core.productivity_tools._get_session_factory", return_value=session_factory):
            res = await run_react_loop(
                [
                    SystemMessage(content="Você é a Hermione."),
                    HumanMessage(
                        content="Adiciona revisar relatório como tarefa urgente, me lembra em 1 hora da reunião e coloca banana e aveia na lista de compras."
                    ),
                ],
                context=ctx,
                registry=default_tool_registry,
                llm=llm,
            )

        assert res.iterations == 2
        assert [e.name for e in res.tool_events] == [
            "create_task",
            "create_reminder",
            "save_note_or_list",
        ]
        assert all(e.status == "success" for e in res.tool_events)


class TestProductivityRestAPI:
    """Tests for /tasks, /reminders, and /notes authenticated REST endpoints."""

    def test_rest_endpoints_full_crud(self, prod_db):
        session_factory, user = prod_db

        app = FastAPI()
        app.include_router(tasks_router, prefix="/tasks")
        app.include_router(reminders_router, prefix="/reminders")
        app.include_router(notes_router, prefix="/notes")

        async def _override_db():
            async with session_factory() as session:
                yield session

        app.dependency_overrides[get_db] = _override_db
        app.dependency_overrides[get_current_user] = lambda: user

        client = TestClient(app)

        # Tasks CRUD
        t_res = client.post("/tasks", json={"title": "Enviar proposta", "priority": "high"})
        assert t_res.status_code == 201
        task_id = t_res.json()["id"]

        assert len(client.get("/tasks").json()) == 1
        done_res = client.post(f"/tasks/{task_id}/complete")
        assert done_res.status_code == 200
        assert done_res.json()["status"] == "done"

        # Reminders CRUD
        remind_at = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
        r_res = client.post("/reminders", json={"title": "Ligar para dentista", "remind_at": remind_at})
        assert r_res.status_code == 201
        rem_id = r_res.json()["id"]

        snooze_res = client.post(f"/reminders/{rem_id}/snooze", json={"minutes": 30})
        assert snooze_res.status_code == 200
        assert snooze_res.json()["status"] == "snoozed"

        # Notes CRUD + append items
        n_res = client.post(
            "/notes",
            json={
                "title": "Mercado",
                "category": "shopping_list",
                "items": [{"text": "Arroz", "checked": False}],
            },
        )
        assert n_res.status_code == 201
        note_id = n_res.json()["id"]

        append_res = client.post(f"/notes/{note_id}/items", json={"items": ["Arroz", "Feijão"]})
        assert append_res.status_code == 200
        assert [it["text"] for it in append_res.json()["items"]] == ["Arroz", "Feijão"]

        # Deletions
        assert client.delete(f"/tasks/{task_id}").status_code == 204
        assert client.delete(f"/reminders/{rem_id}").status_code == 204
        assert client.delete(f"/notes/{note_id}").status_code == 204
