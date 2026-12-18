"""Background scheduler that evaluates active routines (IoT, agent_prompt, morning_briefing)
and dispatches due personal reminders proactively."""

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models.database import async_session
from app.models.routine import Routine

logger = logging.getLogger(__name__)

_WEEKDAY_CODES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


def _resolve_local_now(now: datetime | None) -> tuple[datetime, datetime]:
    """Return `(local_now, utc_now)` using America/Sao_Paulo (or BRT -03:00 fallback)."""
    if now is not None:
        local = now
        utc = now.astimezone(timezone.utc) if now.tzinfo else now.replace(tzinfo=timezone.utc)
        return local, utc

    utc = datetime.now(timezone.utc)
    try:
        local = utc.astimezone(ZoneInfo("America/Sao_Paulo"))
    except Exception:
        local = utc.astimezone(timezone(timedelta(hours=-3), name="BRT"))
    return local, utc

# Map Portuguese or friendly action names from the Flutter app to MQTT actions
_ACTION_MAP = {
    "ligar": "turn_on",
    "acender": "turn_on",
    "turn_on": "turn_on",
    "desligar": "turn_off",
    "apagar": "turn_off",
    "turn_off": "turn_off",
    "ajustar": "set_brightness",
    "set_brightness": "set_brightness",
    "status": "status",
}


def evaluate_condition(actual_value: Any, operator: str, expected_value: Any) -> bool:
    """Evaluate a device condition comparison safely."""
    if actual_value is None:
        return False

    try:
        if operator in (">", "<", ">=", "<="):
            a_num = float(actual_value)
            e_num = float(expected_value)
            if operator == ">":
                return a_num > e_num
            if operator == "<":
                return a_num < e_num
            if operator == ">=":
                return a_num >= e_num
            if operator == "<=":
                return a_num <= e_num
        elif operator == "==":
            return actual_value == expected_value or str(actual_value).lower() == str(expected_value).lower()
        elif operator == "!=":
            return actual_value != expected_value and str(actual_value).lower() != str(expected_value).lower()
    except (ValueError, TypeError):
        return False

    return False


class RoutineScheduler:
    """Periodically checks active routines and runs their IoT actions via MQTT."""

    def __init__(self, mqtt_manager, check_interval_seconds: int = 30):
        self._mqtt_manager = mqtt_manager
        self._interval = check_interval_seconds
        self._task: asyncio.Task | None = None
        self._running = False
        # Track last executed minute per routine to prevent duplicate fires
        self._last_fired: dict[str, str] = {}

    async def start(self) -> None:
        """Start background routine evaluation loop."""
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("RoutineScheduler started (interval=%ds)", self._interval)

    async def stop(self) -> None:
        """Stop background routine evaluation loop."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        self._task = None
        logger.info("RoutineScheduler stopped")

    async def _loop(self) -> None:
        while self._running:
            try:
                await self.evaluate_once()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning("RoutineScheduler evaluation error: %s", e)
            await asyncio.sleep(self._interval)

    async def evaluate_once(self, now: datetime | None = None) -> int:
        """Evaluate all active routines and due reminders once. Returns total items triggered."""
        current, current_utc = _resolve_local_now(now)
        minute_key = current.strftime("%Y-%m-%d %H:%M")
        hh_mm = current.strftime("%H:%M")
        today_code = _WEEKDAY_CODES[current.weekday()]
        triggered_count = 0

        async with async_session() as session:
            result = await session.execute(
                select(Routine).where(Routine.is_active.is_(True))
            )
            routines = result.scalars().all()

        for routine in routines:
            routine_id = str(routine.id)
            if self._last_fired.get(routine_id) == minute_key:
                continue

            trigger = routine.trigger or {}
            should_trigger = False

            if trigger.get("type") == "time" and trigger.get("time") == hh_mm:
                days = trigger.get("days") or []
                if not days or today_code in days:
                    should_trigger = True
            elif trigger.get("type") == "condition":
                cond = trigger.get("condition") or {}
                device_id = cond.get("device_id")
                prop = cond.get("property")
                op = cond.get("operator", "==")
                expected = cond.get("value")

                if device_id and prop and self._mqtt_manager is not None:
                    device = await self._mqtt_manager.get_device_state(device_id)
                    actual = None
                    if device and isinstance(device.state, dict) and prop in device.state:
                        actual = device.state.get(prop)
                    else:
                        # Check latest sensor reading for this device
                        for reading in reversed(self._mqtt_manager.sensor_readings):
                            if reading.get("device_id") == device_id and prop in reading:
                                actual = reading.get(prop)
                                break
                    should_trigger = evaluate_condition(actual, op, expected)

            if should_trigger:
                self._last_fired[routine_id] = minute_key
                triggered_count += 1
                await self._execute_actions(routine)

        # Also dispatch any personal reminders due at or before current_utc
        try:
            from app.core.proactive import dispatch_due_reminders

            triggered_count += await dispatch_due_reminders(now=current_utc)
        except Exception as exc:
            logger.debug("Due reminders dispatch skipped: %s", exc)

        return triggered_count

    async def _execute_actions(self, routine: Routine) -> None:
        succeeded = 0
        total_iot = 0

        for action_item in routine.actions or []:
            if not isinstance(action_item, dict):
                continue

            action_type = str(action_item.get("type") or "").strip().lower()

            # 1. Agent prompt proactive routine
            if action_type == "agent_prompt":
                prompt = str(action_item.get("prompt") or "").strip()
                if not prompt:
                    continue
                try:
                    from app.core.proactive import run_agent_prompt_routine

                    await run_agent_prompt_routine(
                        routine.user_id,
                        routine_name=routine.name,
                        prompt=prompt,
                        routine_id=str(routine.id),
                    )
                except Exception as e:
                    logger.error("Routine '%s' agent_prompt failed: %s", routine.name, e)
                continue

            # 2. Morning Briefing proactive routine
            if action_type == "morning_briefing":
                city = str(action_item.get("city") or "São Paulo").strip()
                try:
                    from app.core.proactive import generate_morning_briefing

                    await generate_morning_briefing(
                        routine.user_id,
                        city=city,
                        deliver=True,
                    )
                except Exception as e:
                    logger.error("Routine '%s' morning_briefing failed: %s", routine.name, e)
                continue

            # 3. Classic IoT MQTT action
            if self._mqtt_manager is None:
                continue
            device_id = action_item.get("device_id")
            raw_action = str(action_item.get("action", "")).lower()
            mqtt_action = _ACTION_MAP.get(raw_action, raw_action)
            params = action_item.get("params") or {}
            if not device_id or not mqtt_action:
                continue
            total_iot += 1
            try:
                res = await self._mqtt_manager.send_device_command(
                    device_id=device_id,
                    action=mqtt_action,
                    params=params,
                )
                if res.success:
                    succeeded += 1
                logger.info(
                    "Routine '%s' action %s -> %s: success=%s",
                    routine.name,
                    mqtt_action,
                    device_id,
                    res.success,
                )
            except Exception as e:
                logger.error("Routine '%s' action failed: %s", routine.name, e)

        # Notify routine owner via FCM (and Telegram) for IoT routines
        if total_iot > 0:
            try:
                from app.core.fcm_service import fcm_service

                await fcm_service.send_to_user(
                    user_id=routine.user_id,
                    category="routine_complete",
                    title=f"Rotina: {routine.name}",
                    body=f"Executada ({succeeded}/{total_iot} ações concluídas).",
                    data={"routine_id": str(routine.id)},
                )
            except Exception as e:
                logger.debug("Routine notification dispatch skipped: %s", e)
