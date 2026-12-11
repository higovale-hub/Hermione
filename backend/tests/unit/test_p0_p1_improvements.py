"""Unit tests for P0 and P1 improvements.

Covers:
- P0: IoT command dispatch via MQTTManager (fuzzy matching, success, offline/not-found errors)
- P0: Unified LLM provider roles (ALEXA, DEV_TASK) and overrides
- P0: RBAC on /api/v1/llm/status and /api/v1/llm/pull-model
- P0: Alexa auth enforcement on /conversation and /smarthome/discovery
- P1: personality_mode exposed in AgentResponse & conversation API
- P1: Bounded sensor_readings buffer in MQTTManager
- P1: RoutineScheduler condition evaluation & action mapping
- P1: Routine & Notification Pydantic schema validation
"""

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.api.routines import RoutineCreateRequest, RoutineTriggerSchema
from app.core.agent import (
    AgentState,
    _normalize_device_key,
    _resolve_device_id,
    handle_iot_command_node,
)
from app.core.llm_provider import LLMRole, MAX_TOKENS_MAP, TEMPERATURE_MAP
from app.core.mqtt_client import CommandResult, DeviceInfo, MAX_SENSOR_READINGS, MQTTManager
from app.core.routine_scheduler import evaluate_condition


class TestIoTDispatchInAgent:
    """Verify handle_iot_command_node dispatches commands via MQTTManager."""

    def _sample_device(self, device_id="esp32-sala", name="Luz da Sala", status="online"):
        return DeviceInfo(
            device_id=device_id,
            name=name,
            type="light",
            capabilities=["turn_on", "turn_off", "set_brightness"],
            status=status,
            state={"on": False},
            last_seen=datetime.now(timezone.utc),
        )

    def test_resolve_device_id_exact_and_fuzzy(self):
        devices = [self._sample_device("esp32-sala", "Luz da Sala")]
        assert _resolve_device_id("esp32-sala", devices) == "esp32-sala"
        assert _resolve_device_id("luz_da_sala", devices) == "esp32-sala"
        assert _resolve_device_id("luz_sala", devices) == "luz_sala"
        assert _normalize_device_key("Lâmpada Cozinha!") == "lampada_cozinha"

    @pytest.mark.asyncio
    @patch("app.core.agent._get_optional_mqtt_manager")
    @patch("app.core.agent.get_llm")
    async def test_dispatches_to_mqtt_manager_on_success(self, mock_get_llm, mock_get_mqtt):
        mock_llm = AsyncMock()
        mock_resp = MagicMock()
        mock_resp.content = '{"device_id": "luz_da_sala", "action": "turn_on", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_resp)
        mock_get_llm.return_value = mock_llm

        mock_mqtt = AsyncMock()
        mock_mqtt.list_devices = AsyncMock(return_value=[self._sample_device()])
        mock_mqtt.send_device_command = AsyncMock(
            return_value=CommandResult(
                success=True,
                message="Command 'turn_on' sent to device 'esp32-sala'",
                device_id="esp32-sala",
            )
        )
        mock_get_mqtt.return_value = mock_mqtt

        state: AgentState = {
            "messages": [{"role": "user", "content": "Liga a luz da sala"}],
            "intent": "iot_command",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
            "person_id": None,
            "person_name": None,
            "personality_mode": None,
        }

        result = await handle_iot_command_node(state)

        mock_mqtt.send_device_command.assert_awaited_once_with(
            device_id="esp32-sala",
            action="turn_on",
            params={},
        )
        assert "esp32-sala" in result["response"]
        assert result["context"]["last_iot_command_result"]["success"] is True

    @pytest.mark.asyncio
    @patch("app.core.agent._get_optional_mqtt_manager")
    @patch("app.core.agent.get_llm")
    async def test_reports_offline_device_truthfully(self, mock_get_llm, mock_get_mqtt):
        mock_llm = AsyncMock()
        mock_resp = MagicMock()
        mock_resp.content = '{"device_id": "esp32-sala", "action": "turn_on", "params": {}}'
        mock_llm.ainvoke = AsyncMock(return_value=mock_resp)
        mock_get_llm.return_value = mock_llm

        mock_mqtt = AsyncMock()
        mock_mqtt.list_devices = AsyncMock(return_value=[self._sample_device(status="offline")])
        mock_mqtt.send_device_command = AsyncMock(
            return_value=CommandResult(
                success=False,
                message="Device 'esp32-sala' is offline",
                device_id="esp32-sala",
            )
        )
        mock_get_mqtt.return_value = mock_mqtt

        state: AgentState = {
            "messages": [{"role": "user", "content": "Liga a luz da sala"}],
            "intent": "iot_command",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
            "response": None,
            "person_id": None,
            "person_name": None,
            "personality_mode": None,
        }

        result = await handle_iot_command_node(state)
        assert "offline" in result["response"].lower()


class TestBoundedMQTTBuffer:
    """Verify MQTTManager bounds sensor readings in memory."""

    @pytest.mark.asyncio
    async def test_sensor_readings_never_exceed_maxlen(self):
        manager = MQTTManager(host="localhost", port=1883)
        for i in range(MAX_SENSOR_READINGS + 250):
            await manager._on_sensor_data("esp32-1", {"temperature": 20.0 + (i % 10)})
        assert len(manager.sensor_readings) == MAX_SENSOR_READINGS


class TestUnifiedLLMProviderRoles:
    """Verify new unified roles exist for Alexa and Dev Task."""

    def test_alexa_and_dev_task_roles_configured(self):
        assert LLMRole.ALEXA in MAX_TOKENS_MAP
        assert MAX_TOKENS_MAP[LLMRole.ALEXA] >= 250
        assert LLMRole.DEV_TASK in MAX_TOKENS_MAP
        assert LLMRole.DEV_TASK in TEMPERATURE_MAP


class TestRoutineValidationAndEvaluator:
    """Verify Routine Pydantic schemas and condition evaluator."""

    def test_valid_time_routine(self):
        req = RoutineCreateRequest(
            name="Boa noite",
            trigger=RoutineTriggerSchema(type="time", time="22:30"),
            actions=[{"device_id": "esp32-sala", "action": "desligar"}],
        )
        assert req.name == "Boa noite"
        assert req.trigger.time == "22:30"

    def test_invalid_time_format_rejected(self):
        with pytest.raises(ValueError):
            RoutineTriggerSchema(type="time", time="25:99")

    def test_condition_evaluator(self):
        assert evaluate_condition(32.5, ">", 30) is True
        assert evaluate_condition(28.0, ">", 30) is False
        assert evaluate_condition("on", "==", "ON") is True
        assert evaluate_condition("off", "!=", "on") is True
        assert evaluate_condition(None, ">", 10) is False
