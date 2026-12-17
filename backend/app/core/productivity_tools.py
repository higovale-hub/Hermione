"""Personal Assistant Agent Tools — Tasks, Reminders, and Notes/Lists for Hermione.

Registers 8 composable tools in the `productivity` category:
- `create_task`, `list_tasks`, `complete_task`
- `create_reminder`, `list_reminders`, `snooze_or_cancel_reminder`
- `save_note_or_list`, `list_notes`
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
import logging
from typing import Any, Literal
import uuid
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import desc, or_, select

from app.core.tool_registry import AgentTool, ToolContext, ToolRegistry, ToolRiskLevel
from app.models.database import async_session
from app.models.productivity import PersonalNote, PersonalTask, Reminder

logger = logging.getLogger(__name__)


def _get_session_factory():
    """Indirection helper so tests can easily inject an in-memory SQLite session."""
    return async_session


def _parse_user_uuid(user_id: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(user_id))
    except (ValueError, TypeError) as exc:
        raise ValueError("Usuário não autenticado com UUID válido para acessar dados pessoais.") from exc


def _resolve_tz(tz_name: str | None) -> tzinfo:
    name = (tz_name or "America/Sao_Paulo").strip()
    try:
        return ZoneInfo(name)
    except Exception:
        if name.upper() in ("UTC", "ETC/UTC"):
            return timezone.utc
        return timezone(timedelta(hours=-3), name="BRT")


def _parse_iso_datetime(raw: str | None, tz_name: str | None = None) -> datetime | None:
    if not raw or not raw.strip():
        return None
    cleaned = raw.strip().replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_resolve_tz(tz_name))
    return dt.astimezone(timezone.utc)


# ============================================================================
# 1. Tasks Tools
# ============================================================================


class CreateTaskArgs(BaseModel):
    """Parâmetros para criar uma nova tarefa (To-Do)."""

    title: str = Field(..., min_length=1, max_length=200, description="Título curto e claro da tarefa.")
    description: str | None = Field(default=None, max_length=2000, description="Detalhes opcionais da tarefa.")
    priority: Literal["low", "medium", "high"] = Field(
        default="medium",
        description="Prioridade: 'low', 'medium' ou 'high'.",
    )
    due_at_iso: str | None = Field(
        default=None,
        description="Prazo opcional em ISO 8601 (ex.: '2026-12-18T18:00:00-03:00' ou '2026-12-18').",
    )


async def _handle_create_task(args: CreateTaskArgs, context: ToolContext) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)
    due_dt = _parse_iso_datetime(args.due_at_iso, context.timezone)

    session_factory = _get_session_factory()
    async with session_factory() as session:
        task = PersonalTask(
            user_id=user_uuid,
            title=args.title.strip(),
            description=args.description.strip() if args.description else None,
            priority=args.priority,
            due_at=due_dt,
            status="pending",
        )
        session.add(task)
        await session.commit()
        await session.refresh(task)

    return {
        "created": True,
        "id": str(task.id),
        "title": task.title,
        "priority": task.priority,
        "status": task.status,
        "due_at": task.due_at.isoformat() if task.due_at else None,
    }


class ListTasksArgs(BaseModel):
    """Parâmetros para listar tarefas do usuário."""

    status: Literal["pending", "done", "cancelled", "all"] = Field(
        default="pending",
        description="Filtro de status: 'pending' (padrão), 'done', 'cancelled' ou 'all'.",
    )
    priority: Literal["low", "medium", "high"] | None = Field(
        default=None,
        description="Filtrar por prioridade específica (opcional).",
    )
    limit: int = Field(default=20, ge=1, le=50)


async def _handle_list_tasks(args: ListTasksArgs, context: ToolContext) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)
    session_factory = _get_session_factory()

    async with session_factory() as session:
        stmt = select(PersonalTask).where(PersonalTask.user_id == user_uuid)
        if args.status != "all":
            stmt = stmt.where(PersonalTask.status == args.status)
        if args.priority:
            stmt = stmt.where(PersonalTask.priority == args.priority)
        stmt = stmt.order_by(desc(PersonalTask.created_at)).limit(args.limit)
        rows = list((await session.execute(stmt)).scalars().all())

    return {
        "count": len(rows),
        "tasks": [
            {
                "id": str(t.id),
                "title": t.title,
                "description": t.description,
                "status": t.status,
                "priority": t.priority,
                "due_at": t.due_at.isoformat() if t.due_at else None,
            }
            for t in rows
        ],
    }


class CompleteTaskArgs(BaseModel):
    """Parâmetros para concluir uma tarefa por ID ou trecho do título."""

    task_id: str | None = Field(default=None, description="UUID exato da tarefa, se conhecido.")
    title_query: str | None = Field(
        default=None,
        description="Trecho do título da tarefa pendente a marcar como concluída (ex.: 'pagar boleto').",
    )


async def _handle_complete_task(args: CompleteTaskArgs, context: ToolContext) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)
    if not args.task_id and not args.title_query:
        raise ValueError("Informe 'task_id' ou 'title_query' para identificar a tarefa.")

    session_factory = _get_session_factory()
    async with session_factory() as session:
        task: PersonalTask | None = None
        if args.task_id:
            task = (
                await session.execute(
                    select(PersonalTask).where(
                        PersonalTask.id == uuid.UUID(args.task_id),
                        PersonalTask.user_id == user_uuid,
                    )
                )
            ).scalar_one_or_none()
        elif args.title_query:
            pattern = f"%{args.title_query.strip()}%"
            task = (
                await session.execute(
                    select(PersonalTask)
                    .where(
                        PersonalTask.user_id == user_uuid,
                        PersonalTask.status == "pending",
                        PersonalTask.title.ilike(pattern),
                    )
                    .order_by(desc(PersonalTask.created_at))
                    .limit(1)
                )
            ).scalar_one_or_none()

        if task is None:
            return {"completed": False, "message": "Não encontrei uma tarefa pendente correspondente."}

        task.status = "done"
        task.completed_at = datetime.now(timezone.utc)
        await session.commit()
        await session.refresh(task)

    return {
        "completed": True,
        "id": str(task.id),
        "title": task.title,
        "status": task.status,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }


# ============================================================================
# 2. Reminders Tools
# ============================================================================


class CreateReminderArgs(BaseModel):
    """Parâmetros para criar um lembrete agendado."""

    title: str = Field(..., min_length=1, max_length=200, description="O que deve ser lembrado.")
    remind_at_iso: str | None = Field(
        default=None,
        description="Data e hora do lembrete em ISO 8601 (ex.: '2026-12-18T09:00:00-03:00').",
    )
    in_minutes: int | None = Field(
        default=None,
        ge=1,
        le=43200,
        description="Alternativa relativa: disparar daqui a N minutos (ex.: 30 para 'daqui a 30 minutos').",
    )
    notes: str | None = Field(default=None, max_length=2000, description="Observações adicionais.")
    recurrence: Literal["none", "daily", "weekly", "monthly"] = Field(
        default="none",
        description="Recorrência: 'none', 'daily', 'weekly' ou 'monthly'.",
    )


async def _handle_create_reminder(args: CreateReminderArgs, context: ToolContext) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)

    if args.remind_at_iso:
        remind_dt = _parse_iso_datetime(args.remind_at_iso, context.timezone)
    elif args.in_minutes is not None:
        remind_dt = datetime.now(timezone.utc) + timedelta(minutes=args.in_minutes)
    else:
        raise ValueError("Informe 'remind_at_iso' ou 'in_minutes' para agendar o lembrete.")

    session_factory = _get_session_factory()
    async with session_factory() as session:
        rem = Reminder(
            user_id=user_uuid,
            title=args.title.strip(),
            notes=args.notes.strip() if args.notes else None,
            remind_at=remind_dt,
            recurrence=args.recurrence,
            status="scheduled",
        )
        session.add(rem)
        await session.commit()
        await session.refresh(rem)

    local_dt = rem.remind_at.astimezone(_resolve_tz(context.timezone))
    return {
        "created": True,
        "id": str(rem.id),
        "title": rem.title,
        "remind_at": rem.remind_at.isoformat(),
        "remind_at_local": local_dt.strftime("%d/%m/%Y %H:%M"),
        "recurrence": rem.recurrence,
        "status": rem.status,
    }


class ListRemindersArgs(BaseModel):
    """Parâmetros para listar lembretes agendados."""

    status: Literal["scheduled", "snoozed", "sent", "cancelled", "all"] = Field(
        default="scheduled",
        description="Filtro de status dos lembretes.",
    )
    limit: int = Field(default=20, ge=1, le=50)


async def _handle_list_reminders(args: ListRemindersArgs, context: ToolContext) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)
    tz = _resolve_tz(context.timezone)
    session_factory = _get_session_factory()

    async with session_factory() as session:
        stmt = select(Reminder).where(Reminder.user_id == user_uuid)
        if args.status == "scheduled":
            stmt = stmt.where(Reminder.status.in_(["scheduled", "snoozed"]))
        elif args.status != "all":
            stmt = stmt.where(Reminder.status == args.status)
        stmt = stmt.order_by(Reminder.remind_at.asc()).limit(args.limit)
        rows = list((await session.execute(stmt)).scalars().all())

    return {
        "count": len(rows),
        "reminders": [
            {
                "id": str(r.id),
                "title": r.title,
                "notes": r.notes,
                "remind_at": r.remind_at.isoformat(),
                "remind_at_local": r.remind_at.astimezone(tz).strftime("%d/%m/%Y %H:%M"),
                "status": r.status,
                "recurrence": r.recurrence,
            }
            for r in rows
        ],
    }


class SnoozeOrCancelReminderArgs(BaseModel):
    """Parâmetros para adiar ou cancelar um lembrete."""

    action: Literal["snooze", "cancel"] = Field(..., description="'snooze' para adiar ou 'cancel' para cancelar.")
    reminder_id: str | None = Field(default=None, description="UUID do lembrete, se conhecido.")
    title_query: str | None = Field(default=None, description="Trecho do título do lembrete.")
    snooze_minutes: int = Field(default=15, ge=1, le=10080, description="Minutos para adiar (quando action='snooze').")


async def _handle_snooze_or_cancel_reminder(
    args: SnoozeOrCancelReminderArgs,
    context: ToolContext,
) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)
    if not args.reminder_id and not args.title_query:
        raise ValueError("Informe 'reminder_id' ou 'title_query'.")

    session_factory = _get_session_factory()
    async with session_factory() as session:
        rem: Reminder | None = None
        if args.reminder_id:
            rem = (
                await session.execute(
                    select(Reminder).where(
                        Reminder.id == uuid.UUID(args.reminder_id),
                        Reminder.user_id == user_uuid,
                    )
                )
            ).scalar_one_or_none()
        elif args.title_query:
            pattern = f"%{args.title_query.strip()}%"
            rem = (
                await session.execute(
                    select(Reminder)
                    .where(
                        Reminder.user_id == user_uuid,
                        Reminder.status.in_(["scheduled", "snoozed"]),
                        Reminder.title.ilike(pattern),
                    )
                    .order_by(Reminder.remind_at.asc())
                    .limit(1)
                )
            ).scalar_one_or_none()

        if rem is None:
            return {"updated": False, "message": "Não encontrei um lembrete ativo correspondente."}

        if args.action == "cancel":
            rem.status = "cancelled"
        else:
            now = datetime.now(timezone.utc)
            base_dt = rem.remind_at if rem.remind_at and rem.remind_at.tzinfo else now
            rem.remind_at = max(base_dt, now) + timedelta(minutes=args.snooze_minutes)
            rem.status = "snoozed"

        await session.commit()
        await session.refresh(rem)

    local_dt = rem.remind_at.astimezone(_resolve_tz(context.timezone))
    return {
        "updated": True,
        "id": str(rem.id),
        "title": rem.title,
        "status": rem.status,
        "remind_at_local": local_dt.strftime("%d/%m/%Y %H:%M"),
    }


# ============================================================================
# 3. Notes & Shopping Lists Tools
# ============================================================================


class SaveNoteOrListArgs(BaseModel):
    """Parâmetros para criar ou adicionar itens a uma nota ou lista (ex.: lista de compras)."""

    title: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Título da nota ou lista (ex.: 'Lista de Compras', 'Ideias de Projeto').",
    )
    content: str = Field(default="", max_length=8000, description="Texto livre da nota.")
    category: Literal["note", "shopping_list", "idea", "reference"] = Field(
        default="note",
        description="Categoria: 'note', 'shopping_list', 'idea' ou 'reference'.",
    )
    items: list[str] = Field(
        default_factory=list,
        description="Itens de checklist/lista (ex.: ['Leite', 'Café', 'Pão integral']).",
    )
    append_if_exists: bool = Field(
        default=True,
        description="Se true e já existir uma nota/lista com o mesmo título, acrescenta os novos itens em vez de duplicar.",
    )


async def _handle_save_note_or_list(args: SaveNoteOrListArgs, context: ToolContext) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)
    title_clean = args.title.strip()
    session_factory = _get_session_factory()

    async with session_factory() as session:
        existing: PersonalNote | None = None
        if args.append_if_exists:
            existing = (
                await session.execute(
                    select(PersonalNote)
                    .where(
                        PersonalNote.user_id == user_uuid,
                        PersonalNote.title.ilike(title_clean),
                    )
                    .order_by(desc(PersonalNote.updated_at))
                    .limit(1)
                )
            ).scalar_one_or_none()

        if existing is not None:
            current_items = list(existing.items or [])
            seen = {
                str(it.get("text", "")).strip().lower()
                for it in current_items
                if isinstance(it, dict)
            }
            for raw in args.items:
                cleaned = raw.strip()
                if cleaned and cleaned.lower() not in seen:
                    current_items.append({"text": cleaned, "checked": False})
                    seen.add(cleaned.lower())
            existing.items = current_items
            if args.content.strip():
                existing.content = (
                    f"{existing.content}\n{args.content.strip()}".strip()
                    if existing.content
                    else args.content.strip()
                )
            await session.commit()
            await session.refresh(existing)
            note = existing
            action_done = "updated"
        else:
            structured_items = [
                {"text": raw.strip(), "checked": False}
                for raw in args.items
                if raw.strip()
            ]
            note = PersonalNote(
                user_id=user_uuid,
                title=title_clean,
                content=args.content.strip(),
                category=args.category,
                items=structured_items,
                pinned=False,
            )
            session.add(note)
            await session.commit()
            await session.refresh(note)
            action_done = "created"

    return {
        "action": action_done,
        "id": str(note.id),
        "title": note.title,
        "category": note.category,
        "content": note.content,
        "items": note.items,
    }


class ListNotesArgs(BaseModel):
    """Parâmetros para consultar notas e listas do usuário."""

    category: Literal["note", "shopping_list", "idea", "reference"] | None = Field(
        default=None,
        description="Filtrar por categoria (ex.: 'shopping_list').",
    )
    query: str | None = Field(default=None, description="Termo de busca no título ou conteúdo.")
    limit: int = Field(default=20, ge=1, le=50)


async def _handle_list_notes(args: ListNotesArgs, context: ToolContext) -> dict[str, Any]:
    user_uuid = _parse_user_uuid(context.user_id)
    session_factory = _get_session_factory()

    async with session_factory() as session:
        stmt = select(PersonalNote).where(PersonalNote.user_id == user_uuid)
        if args.category:
            stmt = stmt.where(PersonalNote.category == args.category)
        if args.query and args.query.strip():
            pattern = f"%{args.query.strip()}%"
            stmt = stmt.where(
                or_(
                    PersonalNote.title.ilike(pattern),
                    PersonalNote.content.ilike(pattern),
                )
            )
        stmt = stmt.order_by(desc(PersonalNote.pinned), desc(PersonalNote.updated_at)).limit(args.limit)
        rows = list((await session.execute(stmt)).scalars().all())

    return {
        "count": len(rows),
        "notes": [
            {
                "id": str(n.id),
                "title": n.title,
                "category": n.category,
                "content": n.content,
                "items": n.items,
                "pinned": n.pinned,
            }
            for n in rows
        ],
    }


# ============================================================================
# Registration
# ============================================================================


def register_productivity_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register all personal assistant tools (tasks, reminders, notes/lists)."""
    tools = [
        AgentTool(
            name="create_task",
            display_name="Criar tarefa",
            description=(
                "Cria uma nova tarefa (To-Do) na lista pessoal do usuário, com título, "
                "prioridade (low/medium/high) e prazo opcional."
            ),
            args_schema=CreateTaskArgs,
            handler=_handle_create_task,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="productivity",
        ),
        AgentTool(
            name="list_tasks",
            display_name="Listar tarefas",
            description=(
                "Lista as tarefas pessoais do usuário (pendentes, concluídas ou todas) "
                "para ajudar na organização do dia."
            ),
            args_schema=ListTasksArgs,
            handler=_handle_list_tasks,
            risk_level=ToolRiskLevel.READ,
            category="productivity",
        ),
        AgentTool(
            name="complete_task",
            display_name="Concluir tarefa",
            description=(
                "Marca uma tarefa pendente como concluída usando o ID ou trecho do título "
                "(ex.: quando o usuário diz 'já paguei a conta de luz')."
            ),
            args_schema=CompleteTaskArgs,
            handler=_handle_complete_task,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="productivity",
        ),
        AgentTool(
            name="create_reminder",
            display_name="Criar lembrete",
            description=(
                "Agenda um lembrete pessoal com data/hora exata (ISO 8601) ou daqui a N minutos "
                "(in_minutes), com recorrência opcional (none/daily/weekly/monthly)."
            ),
            args_schema=CreateReminderArgs,
            handler=_handle_create_reminder,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="productivity",
        ),
        AgentTool(
            name="list_reminders",
            display_name="Listar lembretes",
            description="Lista os próximos lembretes agendados ou adiados do usuário.",
            args_schema=ListRemindersArgs,
            handler=_handle_list_reminders,
            risk_level=ToolRiskLevel.READ,
            category="productivity",
        ),
        AgentTool(
            name="snooze_or_cancel_reminder",
            display_name="Adiar ou cancelar lembrete",
            description="Adia um lembrete por N minutos ou cancela um lembrete agendado.",
            args_schema=SnoozeOrCancelReminderArgs,
            handler=_handle_snooze_or_cancel_reminder,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="productivity",
        ),
        AgentTool(
            name="save_note_or_list",
            display_name="Salvar nota ou lista",
            description=(
                "Cria ou atualiza uma nota rápida ou lista de compras/checklist do usuário. "
                "Se a lista já existir com o mesmo título, acrescenta os novos itens automaticamente."
            ),
            args_schema=SaveNoteOrListArgs,
            handler=_handle_save_note_or_list,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="productivity",
        ),
        AgentTool(
            name="list_notes",
            display_name="Consultar notas e listas",
            description="Busca ou lista notas rápidas, ideias e listas de compras salvas pelo usuário.",
            args_schema=ListNotesArgs,
            handler=_handle_list_notes,
            risk_level=ToolRiskLevel.READ,
            category="productivity",
        ),
    ]
    for tool in tools:
        registry.register(tool)
    return registry
