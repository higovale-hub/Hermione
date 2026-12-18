"""Proactive Agent Tools — Schedule Morning Briefings and intelligent agent_prompt routines via chat."""

from __future__ import annotations

import re
from typing import Any, Literal
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select

from app.core.proactive import generate_morning_briefing
from app.core.tool_registry import AgentTool, ToolContext, ToolRegistry, ToolRiskLevel
from app.models.database import async_session
from app.models.routine import Routine


def _get_session_factory():
    return async_session


class ConfigureMorningBriefingArgs(BaseModel):
    """Parâmetros para configurar a rotina automática de Briefing Matinal."""

    time_hhmm: str = Field(
        default="07:30",
        description="Horário diário no formato 24h 'HH:MM' (padrão: '07:30').",
    )
    city: str = Field(
        default="São Paulo",
        min_length=2,
        max_length=80,
        description="Cidade para consulta de previsão do tempo.",
    )
    days: list[Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]] = Field(
        default_factory=list,
        description="Dias da semana (vazio = todos os dias).",
    )


async def _handle_configure_morning_briefing(
    args: ConfigureMorningBriefingArgs,
    context: ToolContext,
) -> dict[str, Any]:
    t = args.time_hhmm.strip()
    if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", t):
        raise ValueError("Informe 'time_hhmm' válido no formato HH:MM (ex.: '07:30').")

    user_uuid = uuid.UUID(str(context.user_id))
    trigger = {"type": "time", "time": t, "days": list(args.days)}
    actions = [{"type": "morning_briefing", "city": args.city.strip()}]

    session_factory = _get_session_factory()
    async with session_factory() as session:
        existing = (
            await session.execute(
                select(Routine).where(
                    Routine.user_id == user_uuid,
                    Routine.name == "Briefing Matinal",
                )
            )
        ).scalar_one_or_none()

        if existing is not None:
            existing.trigger = trigger
            existing.actions = actions
            existing.is_active = True
            routine = existing
            op = "updated"
        else:
            routine = Routine(
                user_id=user_uuid,
                name="Briefing Matinal",
                trigger=trigger,
                actions=actions,
                is_active=True,
            )
            session.add(routine)
            op = "created"

        await session.commit()
        await session.refresh(routine)

    return {
        "action": op,
        "id": str(routine.id),
        "name": routine.name,
        "time": t,
        "city": args.city.strip(),
        "days": list(args.days),
        "is_active": True,
    }


class GenerateBriefingNowArgs(BaseModel):
    """Parâmetros para gerar o Briefing Matinal imediatamente."""

    city: str = Field(default="São Paulo", min_length=2, max_length=80)
    deliver_notifications: bool = Field(
        default=False,
        description="Se true, também envia o resumo por Push/Telegram.",
    )


async def _handle_generate_briefing_now(
    args: GenerateBriefingNowArgs,
    context: ToolContext,
) -> dict[str, Any]:
    return await generate_morning_briefing(
        context.user_id,
        city=args.city.strip(),
        tz_name=context.timezone or "America/Sao_Paulo",
        deliver=args.deliver_notifications,
    )


def register_proactive_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register proactive briefing & scheduling tools into `registry`."""
    registry.register(
        AgentTool(
            name="configurar_briefing_matinal",
            display_name="Configurar Briefing Matinal",
            description=(
                "Agenda ou atualiza a rotina automática diária de Briefing Matinal "
                "(agenda, tarefas, lembretes, clima e e-mails importantes) entregue via Push/Telegram."
            ),
            args_schema=ConfigureMorningBriefingArgs,
            handler=_handle_configure_morning_briefing,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="proactive",
        )
    )
    registry.register(
        AgentTool(
            name="gerar_briefing_agora",
            display_name="Gerar resumo do dia agora",
            description=(
                "Gera imediatamente o resumo completo do dia do usuário "
                "(agenda Google Calendar, tarefas pendentes, lembretes, e-mails importantes e clima)."
            ),
            args_schema=GenerateBriefingNowArgs,
            handler=_handle_generate_briefing_now,
            risk_level=ToolRiskLevel.READ,
            category="proactive",
        )
    )
    return registry
