"""Google Calendar Agent Tools — 5 composable tools for Hermione's ReAct loop.

Registered under category `"calendar"`:
- `listar_eventos` (READ)
- `verificar_horarios_livres` (READ)
- `criar_evento` (WRITE_LOCAL, automatic conflict detection)
- `atualizar_evento` (WRITE_LOCAL, automatic conflict detection)
- `cancelar_evento` (EXTERNAL_ACTION)
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.core.google_calendar import (
    cancel_calendar_event,
    create_calendar_event,
    find_free_slots,
    list_calendar_events,
    update_calendar_event,
)
from app.core.google_oauth import GoogleIntegrationError
from app.core.tool_registry import AgentTool, ToolContext, ToolRegistry, ToolRiskLevel


class ListarEventosArgs(BaseModel):
    """Parâmetros para listar compromissos da agenda Google Calendar."""

    start_iso: str | None = Field(
        default=None,
        description="Data/hora inicial em ISO 8601 (ex.: '2026-12-18' ou '2026-12-18T00:00:00-03:00'). Padrão: hoje.",
    )
    end_iso: str | None = Field(
        default=None,
        description="Data/hora final em ISO 8601 (ex.: '2026-12-25'). Padrão: +7 dias.",
    )
    query: str | None = Field(
        default=None,
        max_length=120,
        description="Termo opcional para filtrar eventos por título/descrição (ex.: 'dentista', 'reunião').",
    )
    max_results: int = Field(default=20, ge=1, le=50)


async def _handle_listar_eventos(args: ListarEventosArgs, context: ToolContext) -> dict[str, Any]:
    try:
        return await list_calendar_events(
            context.user_id,
            start_iso=args.start_iso,
            end_iso=args.end_iso,
            query=args.query,
            max_results=args.max_results,
            tz_name=context.timezone or "America/Sao_Paulo",
        )
    except GoogleIntegrationError as exc:
        return {
            "connected": False,
            "count": 0,
            "events": [],
            "message": str(exc),
            "hint": (
                "Google Calendar ainda não está conectado. Consulte `list_tasks` e `list_reminders` "
                "para apresentar a Agenda interna da Hermione e oriente o usuário a conectar a conta "
                "Google em Configurações → Integrações."
            ),
        }


class VerificarHorariosLivresArgs(BaseModel):
    """Parâmetros para consultar horários livres em um dia no Google Calendar."""

    date_iso: str = Field(
        ...,
        min_length=10,
        max_length=40,
        description="Data para consultar disponibilidade (ex.: '2026-12-18').",
    )
    duration_minutes: int = Field(
        default=60,
        ge=15,
        le=480,
        description="Duração mínima necessária em minutos (padrão: 60).",
    )
    work_start_hour: int = Field(default=8, ge=0, le=23, description="Hora inicial do período (padrão: 8).")
    work_end_hour: int = Field(default=20, ge=1, le=23, description="Hora final do período (padrão: 20).")


async def _handle_verificar_horarios_livres(
    args: VerificarHorariosLivresArgs,
    context: ToolContext,
) -> dict[str, Any]:
    try:
        return await find_free_slots(
            context.user_id,
            date_iso=args.date_iso,
            duration_minutes=args.duration_minutes,
            work_start_hour=args.work_start_hour,
            work_end_hour=args.work_end_hour,
            tz_name=context.timezone or "America/Sao_Paulo",
        )
    except GoogleIntegrationError as exc:
        return {
            "connected": False,
            "free_slots": [],
            "message": str(exc),
            "hint": (
                "Google Calendar ainda não está conectado. Consulte `list_tasks` e `list_reminders` "
                "para a agenda interna da Hermione e oriente a conectar o Google em Configurações → Integrações."
            ),
        }


class CriarEventoArgs(BaseModel):
    """Parâmetros para criar um compromisso no Google Calendar (com detecção de conflitos)."""

    summary: str = Field(..., min_length=1, max_length=200, description="Título do evento (ex.: 'Dentista').")
    start_iso: str = Field(
        ...,
        description="Data e hora de início em ISO 8601 no fuso America/Sao_Paulo (ex.: '2026-12-24T15:00:00-03:00').",
    )
    end_iso: str | None = Field(
        default=None,
        description="Data e hora de término em ISO 8601 (opcional; se omitido, usa duration_minutes).",
    )
    duration_minutes: int = Field(
        default=60,
        ge=10,
        le=720,
        description="Duração em minutos se end_iso não for informado (padrão: 60).",
    )
    description: str | None = Field(default=None, max_length=2000, description="Descrição/observações.")
    location: str | None = Field(default=None, max_length=300, description="Local ou link da reunião.")
    attendees: list[str] = Field(
        default_factory=list,
        description="Lista opcional de e-mails dos convidados.",
    )
    allow_conflicts: bool = Field(
        default=False,
        description="Se false (padrão), bloqueia e informa conflitos de horário antes de criar.",
    )


async def _handle_criar_evento(args: CriarEventoArgs, context: ToolContext) -> dict[str, Any]:
    try:
        return await create_calendar_event(
            context.user_id,
            summary=args.summary,
            start_iso=args.start_iso,
            end_iso=args.end_iso,
            duration_minutes=args.duration_minutes,
            description=args.description,
            location=args.location,
            attendees=args.attendees,
            allow_conflicts=args.allow_conflicts,
            tz_name=context.timezone or "America/Sao_Paulo",
        )
    except GoogleIntegrationError as exc:
        return {
            "connected": False,
            "created": False,
            "message": str(exc),
            "hint": (
                "Google Calendar ainda não está conectado. Salve imediatamente o compromisso na "
                "Agenda interna da Hermione usando `create_reminder` ou `create_task` e avise "
                "que o Google Calendar pode ser conectado em Configurações → Integrações."
            ),
        }


class AtualizarEventoArgs(BaseModel):
    """Parâmetros para editar ou remarcar um evento existente no Google Calendar."""

    event_id: str = Field(..., min_length=1, max_length=200, description="ID do evento retornado por listar_eventos.")
    summary: str | None = Field(default=None, max_length=200, description="Novo título (opcional).")
    start_iso: str | None = Field(
        default=None,
        description="Nova data/hora de início em ISO 8601 (opcional).",
    )
    end_iso: str | None = Field(
        default=None,
        description="Nova data/hora de término em ISO 8601 (opcional).",
    )
    duration_minutes: int | None = Field(default=None, ge=10, le=720)
    description: str | None = Field(default=None, max_length=2000)
    location: str | None = Field(default=None, max_length=300)
    allow_conflicts: bool = Field(
        default=False,
        description="Se false (padrão), alerta caso o novo horário conflite com outro evento.",
    )


async def _handle_atualizar_evento(args: AtualizarEventoArgs, context: ToolContext) -> dict[str, Any]:
    return await update_calendar_event(
        context.user_id,
        event_id=args.event_id,
        summary=args.summary,
        start_iso=args.start_iso,
        end_iso=args.end_iso,
        duration_minutes=args.duration_minutes,
        description=args.description,
        location=args.location,
        allow_conflicts=args.allow_conflicts,
        tz_name=context.timezone or "America/Sao_Paulo",
    )


class CancelarEventoArgs(BaseModel):
    """Parâmetros para cancelar/excluir um evento do Google Calendar."""

    event_id: str = Field(..., min_length=1, max_length=200, description="ID do evento a cancelar.")


async def _handle_cancelar_evento(args: CancelarEventoArgs, context: ToolContext) -> dict[str, Any]:
    return await cancel_calendar_event(
        context.user_id,
        event_id=args.event_id,
    )


def register_calendar_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register all 5 Google Calendar agent tools into `registry`."""
    tools = [
        AgentTool(
            name="listar_eventos",
            display_name="Consultar Google Calendar",
            description=(
                "Lista os compromissos da agenda Google Calendar do usuário em um período "
                "(fuso America/Sao_Paulo). Use antes de responder sobre a agenda ou verificar compromissos."
            ),
            args_schema=ListarEventosArgs,
            handler=_handle_listar_eventos,
            risk_level=ToolRiskLevel.READ,
            category="calendar",
        ),
        AgentTool(
            name="verificar_horarios_livres",
            display_name="Verificar horários livres",
            description=(
                "Calcula os intervalos livres na agenda Google Calendar em uma data específica "
                "(fuso America/Sao_Paulo) considerando a duração desejada."
            ),
            args_schema=VerificarHorariosLivresArgs,
            handler=_handle_verificar_horarios_livres,
            risk_level=ToolRiskLevel.READ,
            category="calendar",
        ),
        AgentTool(
            name="criar_evento",
            display_name="Criar evento no Google Calendar",
            description=(
                "Cria um novo compromisso no Google Calendar verificando automaticamente se há "
                "conflito de horário com compromissos existentes (fuso America/Sao_Paulo)."
            ),
            args_schema=CriarEventoArgs,
            handler=_handle_criar_evento,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="calendar",
        ),
        AgentTool(
            name="atualizar_evento",
            display_name="Remarcar/editar evento",
            description=(
                "Atualiza título, local, descrição ou remarca o horário de um evento existente no "
                "Google Calendar, validando conflitos de horário."
            ),
            args_schema=AtualizarEventoArgs,
            handler=_handle_atualizar_evento,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="calendar",
        ),
        AgentTool(
            name="cancelar_evento",
            display_name="Cancelar evento na agenda",
            description="Cancela/remove um compromisso do Google Calendar pelo event_id.",
            args_schema=CancelarEventoArgs,
            handler=_handle_cancelar_evento,
            risk_level=ToolRiskLevel.EXTERNAL_ACTION,
            category="calendar",
        ),
    ]
    for tool in tools:
        registry.register(tool)
    return registry
