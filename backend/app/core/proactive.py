"""Proactive Agent Engine — Due reminders dispatcher, agent_prompt routines,
Morning Briefing builder, and multi-channel delivery (FCM Push + Telegram).
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
import logging
from typing import Any
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models.database import async_session
from app.models.productivity import PersonalTask, Reminder

logger = logging.getLogger(__name__)


def _get_session_factory():
    """Indirection helper for easy test injection with in-memory SQLite."""
    return async_session


def _resolve_tz(tz_name: str = "America/Sao_Paulo") -> tzinfo:
    try:
        return ZoneInfo(tz_name)
    except Exception:
        if tz_name.upper() in ("UTC", "ETC/UTC"):
            return timezone.utc
        return timezone(timedelta(hours=-3), name="BRT")


# ============================================================================
# 1. Multi-channel Proactive Delivery (FCM Push + Telegram)
# ============================================================================


async def deliver_proactive_alert(
    user_id: str | uuid.UUID,
    *,
    title: str,
    body: str,
    category: str = "reminder",
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Deliver a proactive message via FCM Push Notification and/or Telegram."""
    user_id_str = str(user_id)
    push_sent = 0
    telegram_sent = False

    # Channel 1: FCM Push Notification
    try:
        from app.core.fcm_service import fcm_service

        user_uuid = uuid.UUID(user_id_str)
        res = await fcm_service.send_to_user(
            user_id=user_uuid,
            category=category,
            title=title[:50],
            body=body[:200],
            data={k: str(v) for k, v in (data or {}).items()},
        )
        push_sent = res.sent
    except Exception as exc:
        logger.debug("FCM proactive delivery skipped for %s: %s", user_id_str, exc)

    # Channel 2: Telegram Bot
    try:
        from app.core.telegram_bot import send_proactive_telegram_notification

        telegram_sent = await send_proactive_telegram_notification(
            user_id_str,
            title=title,
            body=body,
        )
    except Exception as exc:
        logger.debug("Telegram proactive delivery skipped for %s: %s", user_id_str, exc)

    return {
        "user_id": user_id_str,
        "push_sent": push_sent,
        "telegram_sent": telegram_sent,
        "delivered": bool(push_sent > 0 or telegram_sent),
    }


# ============================================================================
# 2. Due Reminders Dispatcher
# ============================================================================


def _next_recurrence_time(current_remind_at: datetime, recurrence: str) -> datetime | None:
    if recurrence == "daily":
        return current_remind_at + timedelta(days=1)
    if recurrence == "weekly":
        return current_remind_at + timedelta(weeks=1)
    if recurrence == "monthly":
        return current_remind_at + timedelta(days=30)
    return None


async def dispatch_due_reminders(now: datetime | None = None) -> int:
    """Find scheduled/snoozed reminders due at or before `now` and deliver proactive alerts."""
    current_utc = now or datetime.now(timezone.utc)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=timezone.utc)
    else:
        current_utc = current_utc.astimezone(timezone.utc)

    session_factory = _get_session_factory()
    dispatched = 0

    async with session_factory() as session:
        result = await session.execute(
            select(Reminder).where(Reminder.status.in_(["scheduled", "snoozed"]))
        )
        candidates = list(result.scalars().all())

        due_reminders: list[Reminder] = []
        for rem in candidates:
            rem_dt = rem.remind_at
            if rem_dt is None:
                continue
            if rem_dt.tzinfo is None:
                rem_dt = rem_dt.replace(tzinfo=timezone.utc)
            else:
                rem_dt = rem_dt.astimezone(timezone.utc)
            if rem_dt <= current_utc:
                due_reminders.append(rem)

        for rem in due_reminders:
            body_lines = [rem.title]
            if rem.notes:
                body_lines.append(rem.notes)
            await deliver_proactive_alert(
                rem.user_id,
                title=f"Lembrete: {rem.title}",
                body="\n".join(body_lines),
                category="reminder",
                data={"reminder_id": str(rem.id)},
            )
            rem.sent_at = current_utc
            next_time = _next_recurrence_time(
                rem.remind_at.replace(tzinfo=timezone.utc)
                if rem.remind_at.tzinfo is None
                else rem.remind_at,
                rem.recurrence,
            )
            if next_time is not None:
                rem.remind_at = next_time
                rem.status = "scheduled"
            else:
                rem.status = "sent"
            dispatched += 1

        if dispatched > 0:
            await session.commit()

    if dispatched > 0:
        logger.info("Dispatched %d due reminder(s)", dispatched)
    return dispatched


# ============================================================================
# 3. Morning Briefing Generator (Agenda + Tasks + Weather + Important Emails)
# ============================================================================


async def generate_morning_briefing(
    user_id: str | uuid.UUID,
    *,
    city: str = "São Paulo",
    tz_name: str = "America/Sao_Paulo",
    deliver: bool = False,
) -> dict[str, Any]:
    """Assemble a daily Morning Briefing combining tasks, reminders, Google Calendar, Gmail, and weather."""
    user_id_str = str(user_id)
    user_uuid = uuid.UUID(user_id_str)
    tz = _resolve_tz(tz_name)
    now_local = datetime.now(tz)
    today_str = now_local.strftime("%Y-%m-%d")
    today_br = now_local.strftime("%d/%m/%Y")

    # 1. Pending tasks & today's reminders from DB
    pending_tasks: list[dict[str, Any]] = []
    todays_reminders: list[dict[str, Any]] = []
    session_factory = _get_session_factory()
    try:
        async with session_factory() as session:
            tasks_rows = list(
                (
                    await session.execute(
                        select(PersonalTask)
                        .where(
                            PersonalTask.user_id == user_uuid,
                            PersonalTask.status == "pending",
                        )
                        .limit(10)
                    )
                )
                .scalars()
                .all()
            )
            pending_tasks = [
                {"title": t.title, "priority": t.priority}
                for t in tasks_rows
            ]

            rem_rows = list(
                (
                    await session.execute(
                        select(Reminder)
                        .where(
                            Reminder.user_id == user_uuid,
                            Reminder.status.in_(["scheduled", "snoozed"]),
                        )
                        .limit(10)
                    )
                )
                .scalars()
                .all()
            )
            for r in rem_rows:
                r_dt = r.remind_at.replace(tzinfo=timezone.utc) if r.remind_at.tzinfo is None else r.remind_at
                r_local = r_dt.astimezone(tz)
                if r_local.strftime("%Y-%m-%d") == today_str:
                    todays_reminders.append(
                        {"title": r.title, "time": r_local.strftime("%H:%M")}
                    )
    except Exception as exc:
        logger.warning("Briefing DB lookup failed for %s: %s", user_id_str, exc)

    # 2. Today's Google Calendar events (optional — skipped silently if not connected)
    calendar_events: list[dict[str, Any]] = []
    try:
        from app.core.google_calendar import list_calendar_events

        cal_data = await list_calendar_events(
            user_id_str,
            start_iso=today_str,
            end_iso=today_str,
            max_results=10,
            tz_name=tz_name,
        )
        calendar_events = cal_data.get("events", [])
    except Exception:
        pass

    # 3. Important unread emails (optional — skipped silently if Gmail not connected)
    important_emails: list[dict[str, Any]] = []
    try:
        from app.core.google_gmail import summarize_unread_emails

        gmail_data = await summarize_unread_emails(
            user_id_str,
            only_important=True,
            newer_than_days=1,
            max_results=5,
        )
        important_emails = gmail_data.get("emails", [])
    except Exception:
        pass

    # 4. Local weather via web_search (optional)
    weather_summary = ""
    try:
        from app.core.search import web_search

        weather_results = await web_search(f"previsão do tempo {city} hoje", max_results=2)
        if weather_results:
            weather_summary = weather_results[0].snippet[:180]
    except Exception:
        pass

    # Compose clean, readable PT-BR briefing
    sections: list[str] = [f"☀️ Bom dia! Aqui está o seu Briefing de {today_br}:"]

    if weather_summary:
        sections.append(f"🌤️ Clima ({city}): {weather_summary}")

    if calendar_events:
        ev_lines = [
            f"• {ev.get('start_local', '')[-5:]} — {ev.get('summary')}"
            for ev in calendar_events[:6]
        ]
        sections.append("📅 Agenda de hoje:\n" + "\n".join(ev_lines))
    else:
        sections.append("📅 Agenda de hoje: nenhum compromisso listado no Google Calendar.")

    if pending_tasks:
        t_lines = [
            f"• [{'ALTA' if t['priority'] == 'high' else t['priority'].upper()}] {t['title']}"
            for t in pending_tasks[:6]
        ]
        sections.append(f"✅ Tarefas pendentes ({len(pending_tasks)}):\n" + "\n".join(t_lines))
    else:
        sections.append("✅ Tarefas pendentes: tudo em dia!")

    if todays_reminders:
        r_lines = [f"• {r['time']} — {r['title']}" for r in todays_reminders[:5]]
        sections.append("⏰ Lembretes de hoje:\n" + "\n".join(r_lines))

    if important_emails:
        e_lines = [
            f"• {e.get('subject')} ({e.get('from')})"
            for e in important_emails[:5]
        ]
        sections.append(f"📧 E-mails importantes não lidos ({len(important_emails)}):\n" + "\n".join(e_lines))

    briefing_text = "\n\n".join(sections)

    delivery = None
    if deliver:
        delivery = await deliver_proactive_alert(
            user_id_str,
            title=f"Briefing Matinal ({today_br})",
            body=briefing_text,
            category="routine_complete",
            data={"type": "morning_briefing", "date": today_str},
        )

    return {
        "date": today_str,
        "city": city,
        "summary": briefing_text,
        "counts": {
            "calendar_events": len(calendar_events),
            "pending_tasks": len(pending_tasks),
            "todays_reminders": len(todays_reminders),
            "important_emails": len(important_emails),
        },
        "delivery": delivery,
    }


# ============================================================================
# 4. Agent-Prompt Routine Runner
# ============================================================================


async def run_agent_prompt_routine(
    user_id: str | uuid.UUID,
    *,
    routine_name: str,
    prompt: str,
    routine_id: str | None = None,
) -> dict[str, Any]:
    """Run an `agent_prompt` scheduled routine through Hermione's agent core and deliver the output."""
    from app.core.agent import process_message

    user_id_str = str(user_id)
    agent_resp = await process_message(
        message=prompt.strip(),
        user_id=user_id_str,
        conversation_id=f"routine:{routine_id or uuid.uuid4()}",
    )
    delivery = await deliver_proactive_alert(
        user_id_str,
        title=f"Hermione: {routine_name}",
        body=agent_resp.content,
        category="routine_complete",
        data={"routine_id": routine_id or "", "type": "agent_prompt"},
    )
    return {
        "routine_name": routine_name,
        "response": agent_resp.content,
        "tool_calls": agent_resp.tool_calls,
        "delivery": delivery,
    }
