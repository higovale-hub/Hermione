"""Async Google Calendar API v3 client with America/Sao_Paulo timezone & conflict detection."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
import logging
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from app.core.google_oauth import GoogleIntegrationError, get_valid_google_access_token

logger = logging.getLogger(__name__)

GOOGLE_CALENDAR_API_BASE = "https://www.googleapis.com/calendar/v3"
DEFAULT_TIMEZONE = "America/Sao_Paulo"


def resolve_tz(tz_name: str | None = None) -> tuple[str, tzinfo]:
    """Resolve an IANA timezone with a reliable BRT (-03:00) fallback when tzdata is absent."""
    name = (tz_name or DEFAULT_TIMEZONE).strip() or DEFAULT_TIMEZONE
    try:
        return name, ZoneInfo(name)
    except Exception:
        if name.upper() in ("UTC", "ETC/UTC"):
            return "UTC", timezone.utc
        return DEFAULT_TIMEZONE, timezone(timedelta(hours=-3), name="BRT")


def parse_calendar_datetime(raw: str, tz_name: str = DEFAULT_TIMEZONE) -> datetime:
    """Parse an ISO date or datetime string into an aware datetime in `tz_name`."""
    cleaned = raw.strip().replace("Z", "+00:00")
    _, tz = resolve_tz(tz_name)
    if len(cleaned) == 10:  # YYYY-MM-DD
        dt = datetime.fromisoformat(f"{cleaned}T00:00:00")
        return dt.replace(tzinfo=tz)
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=tz)
    return dt.astimezone(tz)


def _normalize_event(raw_event: dict[str, Any], tz_name: str = DEFAULT_TIMEZONE) -> dict[str, Any]:
    """Normalize a Google Calendar event JSON into a compact, LLM-friendly dict."""
    _, tz = resolve_tz(tz_name)
    start_obj = raw_event.get("start") or {}
    end_obj = raw_event.get("end") or {}
    start_raw = start_obj.get("dateTime") or start_obj.get("date") or ""
    end_raw = end_obj.get("dateTime") or end_obj.get("date") or ""
    all_day = "date" in start_obj and "dateTime" not in start_obj

    start_local_str = start_raw
    end_local_str = end_raw
    if start_raw and not all_day:
        try:
            start_local_str = parse_calendar_datetime(start_raw, tz_name).astimezone(tz).strftime("%d/%m/%Y %H:%M")
        except Exception:
            pass
    if end_raw and not all_day:
        try:
            end_local_str = parse_calendar_datetime(end_raw, tz_name).astimezone(tz).strftime("%d/%m/%Y %H:%M")
        except Exception:
            pass

    return {
        "id": raw_event.get("id", ""),
        "summary": raw_event.get("summary") or "(Sem título)",
        "description": raw_event.get("description") or "",
        "location": raw_event.get("location") or "",
        "start": start_raw,
        "end": end_raw,
        "start_local": start_local_str,
        "end_local": end_local_str,
        "all_day": all_day,
        "status": raw_event.get("status", "confirmed"),
        "html_link": raw_event.get("htmlLink") or "",
        "attendees": [
            a.get("email") for a in (raw_event.get("attendees") or []) if isinstance(a, dict) and a.get("email")
        ],
    }


async def _calendar_request(
    user_id: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Perform an authenticated HTTP request to Google Calendar API v3."""
    access_token = await get_valid_google_access_token(user_id)
    url = f"{GOOGLE_CALENDAR_API_BASE}{path}"
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.request(
            method,
            url,
            headers=headers,
            params=params,
            json=json_body,
        )

    if resp.status_code == 204:
        return {}
    if resp.status_code in (401, 403):
        raise GoogleIntegrationError(
            "Permissão expirada ou negada no Google Calendar. Reconecte sua conta Google."
        )
    if resp.status_code == 404:
        raise GoogleIntegrationError("Evento ou calendário não encontrado no Google Calendar.")
    if resp.status_code >= 400:
        logger.warning("Google Calendar API error (%s): %s", resp.status_code, resp.text[:300])
        raise GoogleIntegrationError(f"Erro na API do Google Calendar (HTTP {resp.status_code}).")

    return resp.json() if resp.text else {}


async def list_calendar_events(
    user_id: str,
    *,
    start_iso: str | None = None,
    end_iso: str | None = None,
    query: str | None = None,
    max_results: int = 20,
    calendar_id: str = "primary",
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """List Google Calendar events in `[start_iso, end_iso]` (defaults to today → +7 days)."""
    resolved_tz_name, tz = resolve_tz(tz_name)
    now = datetime.now(tz)

    start_dt = parse_calendar_datetime(start_iso, resolved_tz_name) if start_iso else now.replace(hour=0, minute=0, second=0, microsecond=0)
    if end_iso:
        end_dt = parse_calendar_datetime(end_iso, resolved_tz_name)
        if len(end_iso.strip()) == 10:
            end_dt = end_dt.replace(hour=23, minute=59, second=59)
    else:
        end_dt = start_dt + timedelta(days=7)

    params: dict[str, Any] = {
        "timeMin": start_dt.astimezone(timezone.utc).isoformat(),
        "timeMax": end_dt.astimezone(timezone.utc).isoformat(),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": max(1, min(100, max_results)),
        "timeZone": resolved_tz_name,
    }
    if query and query.strip():
        params["q"] = query.strip()

    data = await _calendar_request(
        user_id,
        "GET",
        f"/calendars/{calendar_id}/events",
        params=params,
    )
    items = [
        _normalize_event(ev, resolved_tz_name)
        for ev in data.get("items", [])
        if ev.get("status") != "cancelled"
    ]
    return {
        "timezone": resolved_tz_name,
        "range_start": start_dt.isoformat(),
        "range_end": end_dt.isoformat(),
        "count": len(items),
        "events": items,
    }


async def check_calendar_conflicts(
    user_id: str,
    *,
    start_dt: datetime,
    end_dt: datetime,
    exclude_event_id: str | None = None,
    calendar_id: str = "primary",
    tz_name: str = DEFAULT_TIMEZONE,
) -> list[dict[str, Any]]:
    """Return any existing events overlapping `[start_dt, end_dt)`."""
    listing = await list_calendar_events(
        user_id,
        start_iso=(start_dt - timedelta(minutes=1)).isoformat(),
        end_iso=(end_dt + timedelta(minutes=1)).isoformat(),
        max_results=50,
        calendar_id=calendar_id,
        tz_name=tz_name,
    )
    conflicts: list[dict[str, Any]] = []
    for ev in listing["events"]:
        if exclude_event_id and ev["id"] == exclude_event_id:
            continue
        if ev.get("all_day"):
            continue
        try:
            ev_start = parse_calendar_datetime(ev["start"], tz_name)
            ev_end = parse_calendar_datetime(ev["end"], tz_name)
        except Exception:
            continue
        if ev_start < end_dt and ev_end > start_dt:
            conflicts.append(ev)
    return conflicts


async def find_free_slots(
    user_id: str,
    *,
    date_iso: str,
    duration_minutes: int = 60,
    work_start_hour: int = 8,
    work_end_hour: int = 20,
    calendar_id: str = "primary",
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """Compute available free time windows on `date_iso` respecting existing events."""
    resolved_tz_name, tz = resolve_tz(tz_name)
    base_day = parse_calendar_datetime(date_iso, resolved_tz_name)
    day_start = base_day.replace(hour=work_start_hour, minute=0, second=0, microsecond=0)
    day_end = base_day.replace(hour=work_end_hour, minute=0, second=0, microsecond=0)

    listing = await list_calendar_events(
        user_id,
        start_iso=day_start.isoformat(),
        end_iso=day_end.isoformat(),
        max_results=50,
        calendar_id=calendar_id,
        tz_name=resolved_tz_name,
    )

    busy_intervals: list[tuple[datetime, datetime]] = []
    for ev in listing["events"]:
        if ev.get("all_day"):
            continue
        try:
            s = max(day_start, parse_calendar_datetime(ev["start"], resolved_tz_name))
            e = min(day_end, parse_calendar_datetime(ev["end"], resolved_tz_name))
            if e > s:
                busy_intervals.append((s, e))
        except Exception:
            continue

    busy_intervals.sort(key=lambda pair: pair[0])
    merged: list[tuple[datetime, datetime]] = []
    for s, e in busy_intervals:
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))

    min_delta = timedelta(minutes=duration_minutes)
    free_slots: list[dict[str, Any]] = []
    cursor = day_start
    for s, e in merged:
        if s - cursor >= min_delta:
            free_slots.append(
                {
                    "start": cursor.isoformat(),
                    "end": s.isoformat(),
                    "start_time": cursor.strftime("%H:%M"),
                    "end_time": s.strftime("%H:%M"),
                    "duration_minutes": int((s - cursor).total_seconds() // 60),
                }
            )
        cursor = max(cursor, e)

    if day_end - cursor >= min_delta:
        free_slots.append(
            {
                "start": cursor.isoformat(),
                "end": day_end.isoformat(),
                "start_time": cursor.strftime("%H:%M"),
                "end_time": day_end.strftime("%H:%M"),
                "duration_minutes": int((day_end - cursor).total_seconds() // 60),
            }
        )

    return {
        "date": base_day.strftime("%Y-%m-%d"),
        "date_br": base_day.strftime("%d/%m/%Y"),
        "timezone": resolved_tz_name,
        "requested_duration_minutes": duration_minutes,
        "busy_events_count": len(listing["events"]),
        "free_slots": free_slots,
    }


async def create_calendar_event(
    user_id: str,
    *,
    summary: str,
    start_iso: str,
    end_iso: str | None = None,
    duration_minutes: int = 60,
    description: str | None = None,
    location: str | None = None,
    attendees: list[str] | None = None,
    allow_conflicts: bool = False,
    calendar_id: str = "primary",
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """Create a Google Calendar event after checking for scheduling conflicts."""
    resolved_tz_name, _ = resolve_tz(tz_name)
    start_dt = parse_calendar_datetime(start_iso, resolved_tz_name)
    end_dt = (
        parse_calendar_datetime(end_iso, resolved_tz_name)
        if end_iso
        else start_dt + timedelta(minutes=duration_minutes)
    )
    if end_dt <= start_dt:
        raise ValueError("O horário de término deve ser posterior ao horário de início.")

    conflicts = await check_calendar_conflicts(
        user_id,
        start_dt=start_dt,
        end_dt=end_dt,
        calendar_id=calendar_id,
        tz_name=resolved_tz_name,
    )
    if conflicts and not allow_conflicts:
        return {
            "created": False,
            "has_conflicts": True,
            "conflicts": conflicts,
            "message": (
                f"Encontrei {len(conflicts)} conflito(s) no horário "
                f"{start_dt.strftime('%d/%m/%Y %H:%M')}–{end_dt.strftime('%H:%M')}. "
                "Confirme com o usuário se deseja agendar mesmo assim (allow_conflicts=true) "
                "ou escolher outro horário livre."
            ),
        }

    body: dict[str, Any] = {
        "summary": summary.strip(),
        "start": {"dateTime": start_dt.isoformat(), "timeZone": resolved_tz_name},
        "end": {"dateTime": end_dt.isoformat(), "timeZone": resolved_tz_name},
    }
    if description:
        body["description"] = description.strip()
    if location:
        body["location"] = location.strip()
    if attendees:
        body["attendees"] = [{"email": email.strip()} for email in attendees if email.strip()]

    created_raw = await _calendar_request(
        user_id,
        "POST",
        f"/calendars/{calendar_id}/events",
        json_body=body,
    )
    return {
        "created": True,
        "has_conflicts": bool(conflicts),
        "conflicts": conflicts,
        "event": _normalize_event(created_raw, resolved_tz_name),
    }


async def update_calendar_event(
    user_id: str,
    *,
    event_id: str,
    summary: str | None = None,
    start_iso: str | None = None,
    end_iso: str | None = None,
    duration_minutes: int | None = None,
    description: str | None = None,
    location: str | None = None,
    allow_conflicts: bool = False,
    calendar_id: str = "primary",
    tz_name: str = DEFAULT_TIMEZONE,
) -> dict[str, Any]:
    """Update/reschedule a Google Calendar event, checking conflicts when time changes."""
    resolved_tz_name, _ = resolve_tz(tz_name)
    body: dict[str, Any] = {}
    if summary is not None:
        body["summary"] = summary.strip()
    if description is not None:
        body["description"] = description.strip()
    if location is not None:
        body["location"] = location.strip()

    conflicts: list[dict[str, Any]] = []
    if start_iso is not None:
        start_dt = parse_calendar_datetime(start_iso, resolved_tz_name)
        end_dt = (
            parse_calendar_datetime(end_iso, resolved_tz_name)
            if end_iso
            else start_dt + timedelta(minutes=duration_minutes or 60)
        )
        if end_dt <= start_dt:
            raise ValueError("O horário de término deve ser posterior ao horário de início.")

        conflicts = await check_calendar_conflicts(
            user_id,
            start_dt=start_dt,
            end_dt=end_dt,
            exclude_event_id=event_id,
            calendar_id=calendar_id,
            tz_name=resolved_tz_name,
        )
        if conflicts and not allow_conflicts:
            return {
                "updated": False,
                "has_conflicts": True,
                "conflicts": conflicts,
                "message": (
                    f"O novo horário ({start_dt.strftime('%d/%m/%Y %H:%M')}–{end_dt.strftime('%H:%M')}) "
                    f"conflita com {len(conflicts)} compromisso(s)."
                ),
            }
        body["start"] = {"dateTime": start_dt.isoformat(), "timeZone": resolved_tz_name}
        body["end"] = {"dateTime": end_dt.isoformat(), "timeZone": resolved_tz_name}

    if not body:
        raise ValueError("Informe ao menos um campo para atualizar o evento.")

    updated_raw = await _calendar_request(
        user_id,
        "PATCH",
        f"/calendars/{calendar_id}/events/{event_id}",
        json_body=body,
    )
    return {
        "updated": True,
        "has_conflicts": bool(conflicts),
        "conflicts": conflicts,
        "event": _normalize_event(updated_raw, resolved_tz_name),
    }


async def cancel_calendar_event(
    user_id: str,
    *,
    event_id: str,
    calendar_id: str = "primary",
) -> dict[str, Any]:
    """Delete/cancel a Google Calendar event by ID."""
    await _calendar_request(
        user_id,
        "DELETE",
        f"/calendars/{calendar_id}/events/{event_id}",
    )
    return {
        "cancelled": True,
        "event_id": event_id,
    }
