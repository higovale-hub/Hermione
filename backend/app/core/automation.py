"""Automation Node - Natural-language routine creation via chat/voice for Hermione."""

import json
import logging
import re
import unicodedata
import uuid
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.llm_provider import LLMRole, extract_llm_text, invoke_with_fallback, is_mock_mode

logger = logging.getLogger(__name__)

AUTOMATION_EXTRACTION_PROMPT = """Você é um extrator de rotinas e automações residenciais para a assistente Hermione.

Extraia os dados da rotina solicitada pelo usuário e responda APENAS com um JSON válido no formato:
{
  "name": "<nome curto da rotina>",
  "trigger_type": "time" | "device_state",
  "trigger_config": {
    "time": "HH:MM",
    "days": ["mon","tue","wed","thu","fri","sat","sun"]
  },
  "actions": [
    {"device_id": "<id_snake_case>", "action": "turn_on" | "turn_off" | "set_brightness", "params": {}}
  ]
}

Regras:
- Se o gatilho for baseado em condição de dispositivo/sensor (ex: temperatura > 30), use:
  "trigger_type": "device_state" e "trigger_config": {"device_id": "<sensor_id>", "field": "temperature", "operator": ">", "value": 30}
- Para gatilho de horário ("às 18h", "todo dia às 7:30"), use "trigger_type": "time" com "time" no formato 24h "HH:MM" e "days" (vazio [] para todos os dias).
- Ações válidas: "turn_on", "turn_off", "set_brightness".
- Se não for possível identificar um gatilho OU uma ação clara, responda: {"valid": false}
"""

_DAY_MAP = {
    "segunda": "mon",
    "terca": "tue",
    "quarta": "wed",
    "quinta": "thu",
    "sexta": "fri",
    "sabado": "sat",
    "domingo": "sun",
}


def _normalize_ascii(text: str) -> str:
    norm = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in norm if not unicodedata.combining(ch))


def _slugify_device(raw: str) -> str:
    cleaned = _normalize_ascii(raw)
    cleaned = re.sub(r"^(a|o|as|os|do|da|dos|das|de)\s+", "", cleaned.strip())
    slug = re.sub(r"[^a-z0-9]+", "_", cleaned).strip("_")
    return slug or "dispositivo_principal"


def _parse_automation_regex(user_text: str) -> dict[str, Any] | None:
    """Deterministic Portuguese parser for common routine requests."""
    norm = _normalize_ascii(user_text)

    # 1. Detect action
    action = None
    params: dict[str, Any] = {}
    if any(w in norm for w in ("deslig", "apag", "desativ")):
        action = "turn_off"
    elif any(w in norm for w in ("brilho", "intensidade", "%")):
        action = "set_brightness"
        pct = re.search(r"(\d{1,3})\s*%", norm)
        params = {"brightness": min(100, max(0, int(pct.group(1))))} if pct else {"brightness": 50}
    elif any(w in norm for w in ("lig", "acend", "ativ")):
        action = "turn_on"

    if not action:
        return None

    # 2. Detect target device
    dev_match = re.search(
        r"(?:luz|lampada|ventilador|ar[- ]?condicionado|tv|televisao|abajur|tomada|cafeteira)"
        r"(?:\s+(?:da|do|de|na|no)\s+[a-z0-9_]+)?",
        norm,
    )
    device_id = _slugify_device(dev_match.group(0)) if dev_match else "luz_sala"

    # 3. Detect time trigger (e.g. "às 18h", "as 7:30", "as 22h15")
    time_match = re.search(r"\b(?:as|às)?\s*([01]?\d|2[0-3])\s*(?:h|:)\s*([0-5]\d)?\b", norm)
    if time_match:
        hour = int(time_match.group(1))
        minute = int(time_match.group(2)) if time_match.group(2) else 0
        time_str = f"{hour:02d}:{minute:02d}"
        days = [code for pt_day, code in _DAY_MAP.items() if pt_day in norm]
        action_label = {"turn_on": "Ligar", "turn_off": "Desligar", "set_brightness": "Ajustar"}[action]
        return {
            "name": f"{action_label} {device_id.replace('_', ' ')} às {time_str}",
            "trigger_type": "time",
            "trigger_config": {"time": time_str, "days": days},
            "actions": [{"device_id": device_id, "action": action, "params": params}],
        }

    # 4. Detect condition trigger (e.g. "temperatura passar de 30")
    cond_match = re.search(
        r"(temperatura|umidade)\s+(?:passar de|for maior que|acima de|>|abaixo de|menor que|<)\s*(\d+(?:\.\d+)?)",
        norm,
    )
    if cond_match:
        field = "temperature" if "temp" in cond_match.group(1) else "humidity"
        op = "<" if any(w in norm for w in ("abaixo", "menor", "<")) else ">"
        value = float(cond_match.group(2))
        return {
            "name": f"Automação {field} {op} {value:g} -> {device_id.replace('_', ' ')}",
            "trigger_type": "device_state",
            "trigger_config": {
                "device_id": "sensor_ambiente",
                "field": field,
                "operator": op,
                "value": value,
            },
            "actions": [{"device_id": device_id, "action": action, "params": params}],
        }

    return None


def _parse_automation_json(raw: str) -> dict[str, Any] | None:
    """Parse and validate an LLM JSON routine specification."""
    start = raw.find("{")
    end = raw.rfind("}") + 1
    if start == -1 or end == 0:
        return None
    try:
        data = json.loads(raw[start:end])
    except (json.JSONDecodeError, ValueError):
        return None

    if data.get("valid") is False:
        return None

    trigger_type = data.get("trigger_type")
    actions = data.get("actions")
    trigger_config = data.get("trigger_config")
    name = (data.get("name") or "").strip()

    if trigger_type not in ("time", "device_state"):
        return None
    if not isinstance(trigger_config, dict) or not trigger_config:
        return None
    if not isinstance(actions, list) or not actions:
        return None

    if trigger_type == "time":
        t = str(trigger_config.get("time", "")).strip()
        if not re.match(r"^(?:[01]\d|2[0-3]):[0-5]\d$", t):
            return None

    valid_actions = {"turn_on", "turn_off", "set_brightness"}
    normalized_actions = []
    for act in actions:
        if not isinstance(act, dict):
            continue
        dev = str(act.get("device_id", "")).strip()
        op = str(act.get("action", "")).strip()
        if dev and op in valid_actions:
            normalized_actions.append(
                {"device_id": dev, "action": op, "params": act.get("params") or {}}
            )
    if not normalized_actions:
        return None

    return {
        "name": name or f"Rotina {normalized_actions[0]['device_id']}",
        "trigger_type": trigger_type,
        "trigger_config": trigger_config,
        "actions": normalized_actions,
    }


async def _persist_routine(user_id: str, spec: dict[str, Any]) -> str | None:
    """Save the extracted routine to PostgreSQL if possible, returning its UUID string."""
    try:
        user_uuid = uuid.UUID(str(user_id))
    except (ValueError, TypeError):
        return None

    try:
        from app.models.database import async_session
        from app.models.routine import Routine

        routine = Routine(
            user_id=user_uuid,
            name=spec["name"][:120],
            trigger_type=spec["trigger_type"],
            trigger_config=spec["trigger_config"],
            actions=spec["actions"],
            enabled=True,
        )
        async with async_session() as session:
            async with session.begin():
                session.add(routine)
            return str(routine.id)
    except Exception as e:
        logger.warning("Could not persist routine to PostgreSQL: %s", e)
        return None


def _format_routine_confirmation(spec: dict[str, Any], persisted: bool) -> str:
    """Format a friendly Portuguese confirmation message for the created routine."""
    trigger_type = spec["trigger_type"]
    cfg = spec["trigger_config"]
    if trigger_type == "time":
        days = cfg.get("days") or []
        days_text = ", ".join(days) if days else "todos os dias"
        trigger_desc = f"às {cfg.get('time')} ({days_text})"
    else:
        trigger_desc = (
            f"quando {cfg.get('field', 'estado')} {cfg.get('operator', '==')} {cfg.get('value')}"
        )

    act = spec["actions"][0]
    action_labels = {
        "turn_on": "ligar",
        "turn_off": "desligar",
        "set_brightness": "ajustar o brilho de",
    }
    act_desc = f"{action_labels.get(act['action'], act['action'])} `{act['device_id']}`"

    suffix = " Já salvei e ativei no agendador!" if persisted else " Rotina preparada!"
    return (
        f"⚡ Rotina **{spec['name']}** configurada: {trigger_desc}, vou {act_desc}.{suffix}"
    )


async def handle_automation_node(state: dict[str, Any]) -> dict[str, Any]:
    """LangGraph node that creates smart-home routines from natural language."""
    messages = state.get("messages", [])
    latest = messages[-1] if messages else ""
    user_text = latest.get("content", "") if isinstance(latest, dict) else str(latest)

    state["personality_mode"] = "nerd"
    state["context"] = state.get("context", {})

    if not user_text.strip():
        state["response"] = (
            "Me diga o horário (ou condição) e qual dispositivo controlar para eu criar a rotina!"
        )
        return state

    spec: dict[str, Any] | None = None
    if not is_mock_mode():
        try:
            response, provider = await invoke_with_fallback(
                LLMRole.AUTOMATION,
                [
                    SystemMessage(content=AUTOMATION_EXTRACTION_PROMPT),
                    HumanMessage(content=user_text),
                ],
            )
            state["context"]["llm_provider"] = provider.value
            spec = _parse_automation_json(extract_llm_text(response))
        except Exception as e:
            logger.warning("LLM automation extraction failed, trying regex fallback: %s", e)

    if spec is None:
        spec = _parse_automation_regex(user_text)

    if spec is None:
        state["response"] = (
            "Não consegui extrair todos os detalhes da rotina. "
            "Tente algo como: \"Crie uma rotina para ligar a luz da sala às 18h\" "
            "ou \"Quando a temperatura passar de 30 graus, ligue o ar condicionado\"."
        )
        return state

    routine_id = await _persist_routine(state.get("user_id", ""), spec)
    state["context"]["last_created_routine"] = {
        **spec,
        "id": routine_id,
        "persisted": routine_id is not None,
    }
    state["response"] = _format_routine_confirmation(spec, persisted=routine_id is not None)
    return state
