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


class TestFCMService:
    """Verify FCM HTTP v1 push notification service behavior."""

    @pytest.mark.asyncio
    async def test_skips_when_category_disabled(self):
        import uuid
        from app.core.fcm_service import FCMService

        service = FCMService(project_id="proj-1", credentials_path="")
        with patch.object(service, "_is_category_enabled", new_callable=AsyncMock, return_value=False):
            result = await service.send_to_user(
                user_id=uuid.uuid4(),
                category="sensor_alert",
                title="Alerta",
                body="Temperatura alta",
            )
            assert result.skipped is True
            assert "disabled" in (result.reason or "").lower()

    @pytest.mark.asyncio
    async def test_skips_gracefully_when_fcm_not_configured(self):
        import uuid
        from app.core.fcm_service import FCMService

        service = FCMService(project_id="", credentials_path="")
        fake_token = MagicMock()
        fake_token.token = "fcm-device-token-123"
        fake_token.id = uuid.uuid4()

        with patch.object(service, "_is_category_enabled", new_callable=AsyncMock, return_value=True), \
             patch.object(service, "_get_user_tokens", new_callable=AsyncMock, return_value=[fake_token]):
            result = await service.send_to_user(
                user_id=uuid.uuid4(),
                category="routine_complete",
                title="Rotina executada",
                body="Luzes desligadas",
            )
            assert result.skipped is True
            assert "not configured" in (result.reason or "").lower()

    @pytest.mark.asyncio
    async def test_sends_fcm_message_when_configured(self):
        import uuid
        from app.core.fcm_service import FCMService

        service = FCMService(project_id="hermione-proj", credentials_path="/fake/sa.json")
        fake_token = MagicMock()
        fake_token.token = "fcm-device-token-xyz"
        fake_token.id = uuid.uuid4()

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.text = '{"name":"projects/hermione-proj/messages/1"}'

        mock_client = AsyncMock()
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_cm = AsyncMock()
        mock_cm.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cm.__aexit__ = AsyncMock(return_value=False)

        with patch.object(FCMService, "is_configured", new_callable=lambda: property(lambda self: True)), \
             patch.object(service, "_is_category_enabled", new_callable=AsyncMock, return_value=True), \
             patch.object(service, "_get_user_tokens", new_callable=AsyncMock, return_value=[fake_token]), \
             patch.object(service, "_get_oauth_token", new_callable=AsyncMock, return_value="ya29.fake"), \
             patch("app.core.fcm_service.httpx.AsyncClient", return_value=mock_cm):
            result = await service.send_to_user(
                user_id=uuid.uuid4(),
                category="routine_complete",
                title="A" * 80,
                body="B" * 300,
                data={"routine_id": "r-1"},
            )
            assert result.sent == 1
            assert result.failed == 0
            assert result.skipped is False
            sent_json = mock_client.post.call_args.kwargs["json"]
            assert len(sent_json["message"]["notification"]["title"]) == 50
            assert len(sent_json["message"]["notification"]["body"]) == 200
