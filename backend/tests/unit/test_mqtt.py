"""Unit tests for MQTTManager."""

import pytest
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from app.core.mqtt_client import (
    CommandResult,
    DeviceInfo,
    MQTTManager,
    VALID_ACTIONS,
)


@pytest.fixture
def mqtt_manager():
    """Create a MQTTManager instance for testing."""
    return MQTTManager(host="localhost", port=1883)


@pytest.fixture
def mqtt_manager_with_device(mqtt_manager):
    """MQTTManager with a pre-registered online device."""
    mqtt_manager.devices["esp32_001"] = DeviceInfo(
        device_id="esp32_001",
        name="Luz da Sala",
        type="switch",
        capabilities=["turn_on", "turn_off"],
        status="online",
        state={"relay": "on"},
        last_seen=datetime.now(timezone.utc),
    )
    return mqtt_manager


class TestDeviceRegistry:
    """Tests for device registry (Task 6.4)."""

    async def test_state_update_creates_device_if_missing(self, mqtt_manager):
        """State message for unknown device registers it."""
        payload = {
            "device_id": "esp32_new",
            "status": "online",
            "type": "sensor",
            "state": {"temperature": 22.5},
        }

        await mqtt_manager._on_state_update("esp32_new", payload)

        assert "esp32_new" in mqtt_manager.devices
        device = mqtt_manager.devices["esp32_new"]
        assert device.status == "online"
        assert device.type == "sensor"
        assert device.state == {"temperature": 22.5}

    async def test_state_update_modifies_existing_device(self, mqtt_manager_with_device):
        """State message updates existing device fields."""
        manager = mqtt_manager_with_device
        payload = {
            "status": "online",
            "state": {"relay": "off", "uptime": 7200},
        }

        await manager._on_state_update("esp32_001", payload)

        device = manager.devices["esp32_001"]
        assert device.state == {"relay": "off", "uptime": 7200}
        assert device.status == "online"

    async def test_state_update_tracks_last_seen(self, mqtt_manager_with_device):
        """State messages update last_seen timestamp."""
        manager = mqtt_manager_with_device
        old_last_seen = manager.devices["esp32_001"].last_seen

        payload = {"status": "online", "state": {}}
        await manager._on_state_update("esp32_001", payload)

        assert manager.devices["esp32_001"].last_seen >= old_last_seen

    async def test_discovery_registers_new_device(self, mqtt_manager):
        """Discovery message registers device with capabilities."""
        payload = {
            "device_id": "esp32_002",
            "name": "Luz do Quarto",
            "type": "dimmer",
            "capabilities": ["turn_on", "turn_off", "set_brightness"],
            "firmware_version": "1.0.0",
        }

        await mqtt_manager._on_device_discovery(payload)

        assert "esp32_002" in mqtt_manager.devices
        device = mqtt_manager.devices["esp32_002"]
        assert device.name == "Luz do Quarto"
        assert device.type == "dimmer"
        assert device.capabilities == ["turn_on", "turn_off", "set_brightness"]
        assert device.status == "online"

    async def test_discovery_without_device_id_is_ignored(self, mqtt_manager):
        """Discovery message without device_id is ignored."""
        payload = {"name": "Unknown", "type": "switch"}

        await mqtt_manager._on_device_discovery(payload)

        assert len(mqtt_manager.devices) == 0

    async def test_discovery_updates_existing_device(self, mqtt_manager_with_device):
        """Discovery message overwrites existing device registration."""
        manager = mqtt_manager_with_device
        payload = {
            "device_id": "esp32_001",
            "name": "Luz da Sala v2",
            "type": "dimmer",
            "capabilities": ["turn_on", "turn_off", "set_brightness"],
        }

        await manager._on_device_discovery(payload)

        device = manager.devices["esp32_001"]
        assert device.name == "Luz da Sala v2"
        assert device.type == "dimmer"
        assert "set_brightness" in device.capabilities


class TestSendDeviceCommand:
    """Tests for command publishing (Task 6.2) and validation (Task 6.9)."""

    async def test_command_to_unknown_device_fails(self, mqtt_manager):
        """Command to unregistered device returns error."""
        result = await mqtt_manager.send_device_command("unknown_device", "turn_on")

        assert result.success is False
        assert "not found" in result.message
        assert result.device_id == "unknown_device"

    async def test_command_to_offline_device_fails(self, mqtt_manager):
        """Command to offline device returns error."""
        mqtt_manager.devices["esp32_offline"] = DeviceInfo(
            device_id="esp32_offline",
            name="Offline Device",
            type="switch",
            capabilities=["turn_on", "turn_off"],
            status="offline",
            state={},
            last_seen=datetime.now(timezone.utc),
        )

        result = await mqtt_manager.send_device_command("esp32_offline", "turn_on")

        assert result.success is False
        assert "offline" in result.message

    async def test_invalid_action_fails(self, mqtt_manager_with_device):
        """Invalid action returns error."""
        manager = mqtt_manager_with_device
        result = await manager.send_device_command("esp32_001", "explode")

        assert result.success is False
        assert "Invalid action" in result.message

    async def test_valid_command_without_connection_fails(self, mqtt_manager_with_device):
        """Command with no MQTT connection returns error."""
        manager = mqtt_manager_with_device
        # _client is None, _connected is False
        result = await manager.send_device_command("esp32_001", "turn_on")

        assert result.success is False
        assert "not connected" in result.message

    async def test_valid_command_publishes_successfully(self, mqtt_manager_with_device):
        """Valid command to online device publishes and returns success."""
        manager = mqtt_manager_with_device
        manager._connected = True
        manager._client = MagicMock()
        manager._client.publish = AsyncMock()

        result = await manager.send_device_command(
            "esp32_001", "turn_on", {"brightness": 100}
        )

        assert result.success is True
        assert result.device_id == "esp32_001"
        manager._client.publish.assert_called_once()

        # Verify topic
        call_args = manager._client.publish.call_args
        assert call_args[0][0] == "hermione/devices/esp32_001/command"

    async def test_all_valid_actions_accepted(self, mqtt_manager_with_device):
        """All defined valid actions are accepted."""
        manager = mqtt_manager_with_device
        manager._connected = True
        manager._client = MagicMock()
        manager._client.publish = AsyncMock()

        for action in VALID_ACTIONS:
            result = await manager.send_device_command("esp32_001", action)
            assert result.success is True, f"Action '{action}' should be valid"

    async def test_command_payload_is_json(self, mqtt_manager_with_device):
        """Published command payload is valid JSON with action and params."""
        manager = mqtt_manager_with_device
        manager._connected = True
        manager._client = MagicMock()
        manager._client.publish = AsyncMock()

        await manager.send_device_command("esp32_001", "set_brightness", {"brightness": 75})

        call_args = manager._client.publish.call_args
        payload_bytes = call_args[0][1]
        import json
        payload = json.loads(payload_bytes.decode())

        assert payload["action"] == "set_brightness"
        assert payload["params"] == {"brightness": 75}


class TestSensorDataStorage:
    """Tests for sensor data storage (Task 6.7)."""

    async def test_sensor_data_stored_with_timestamp(self, mqtt_manager):
        """Sensor readings are stored with a timestamp."""
        payload = {
            "temperature": 25.5,
            "humidity": 60.0,
            "timestamp": 1690000000,
        }

        await mqtt_manager._on_sensor_data("esp32_001", payload)

        assert len(mqtt_manager.sensor_readings) == 1
        reading = mqtt_manager.sensor_readings[0]
        assert reading["temperature"] == 25.5
        assert reading["humidity"] == 60.0
        assert reading["timestamp"] == 1690000000
        assert reading["device_id"] == "esp32_001"

    async def test_sensor_data_preserves_original_values(self, mqtt_manager):
        """Original sensor values are stored unchanged."""
        payload = {
            "temperature": -5.3,
            "pressure": 1013.25,
            "co2_ppm": 412,
            "timestamp": 1690000001,
        }

        await mqtt_manager._on_sensor_data("esp32_002", payload)

        reading = mqtt_manager.sensor_readings[0]
        assert reading["temperature"] == -5.3
        assert reading["pressure"] == 1013.25
        assert reading["co2_ppm"] == 412

    async def test_sensor_data_adds_timestamp_if_missing(self, mqtt_manager):
        """If payload has no timestamp, server adds one."""
        payload = {"temperature": 22.0}

        await mqtt_manager._on_sensor_data("esp32_001", payload)

        reading = mqtt_manager.sensor_readings[0]
        assert "timestamp" in reading
        assert isinstance(reading["timestamp"], int)

    async def test_sensor_data_updates_device_last_seen(self, mqtt_manager_with_device):
        """Sensor data updates device last_seen."""
        manager = mqtt_manager_with_device
        old_last_seen = manager.devices["esp32_001"].last_seen

        payload = {"temperature": 25.0, "timestamp": 1690000000}
        await manager._on_sensor_data("esp32_001", payload)

        assert manager.devices["esp32_001"].last_seen >= old_last_seen

    async def test_multiple_readings_accumulated(self, mqtt_manager):
        """Multiple sensor readings are accumulated in the list."""
        for i in range(5):
            payload = {"temperature": 20.0 + i, "timestamp": 1690000000 + i}
            await mqtt_manager._on_sensor_data("esp32_001", payload)

        assert len(mqtt_manager.sensor_readings) == 5


class TestMessageDispatch:
    """Tests for message dispatch routing (Task 6.1)."""

    async def test_dispatch_state_topic(self, mqtt_manager):
        """State topic messages are dispatched to _on_state_update."""
        payload = {"status": "online", "state": {"relay": "on"}}

        await mqtt_manager._dispatch_message(
            "hermione/devices/esp32_001/state", payload
        )

        assert "esp32_001" in mqtt_manager.devices

    async def test_dispatch_sensors_topic(self, mqtt_manager):
        """Sensor topic messages are dispatched to _on_sensor_data."""
        payload = {"temperature": 25.5, "timestamp": 1690000000}

        await mqtt_manager._dispatch_message(
            "hermione/devices/esp32_001/sensors", payload
        )

        assert len(mqtt_manager.sensor_readings) == 1

    async def test_dispatch_discovery_topic(self, mqtt_manager):
        """Discovery topic messages are dispatched to _on_device_discovery."""
        payload = {
            "device_id": "esp32_003",
            "name": "New Device",
            "type": "switch",
            "capabilities": ["turn_on", "turn_off"],
        }

        await mqtt_manager._dispatch_message("hermione/devices/discovery", payload)

        assert "esp32_003" in mqtt_manager.devices


class TestQueryMethods:
    """Tests for public query methods."""

    async def test_get_device_state_returns_device(self, mqtt_manager_with_device):
        """get_device_state returns DeviceInfo for known device."""
        device = await mqtt_manager_with_device.get_device_state("esp32_001")
        assert device is not None
        assert device.device_id == "esp32_001"

    async def test_get_device_state_returns_none_for_unknown(self, mqtt_manager):
        """get_device_state returns None for unknown device."""
        device = await mqtt_manager.get_device_state("unknown")
        assert device is None

    async def test_list_devices_returns_all(self, mqtt_manager_with_device):
        """list_devices returns all registered devices."""
        manager = mqtt_manager_with_device
        # Add a second device
        manager.devices["esp32_002"] = DeviceInfo(
            device_id="esp32_002",
            name="Device 2",
            type="sensor",
            capabilities=[],
            status="online",
            state={},
            last_seen=datetime.now(timezone.utc),
        )

        devices = await manager.list_devices()
        assert len(devices) == 2

    async def test_list_devices_empty_registry(self, mqtt_manager):
        """list_devices returns empty list when no devices registered."""
        devices = await mqtt_manager.list_devices()
        assert devices == []
