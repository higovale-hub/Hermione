"""Alexa device mapper — maps Hermione devices to Alexa Smart Home format."""
from datetime import datetime, timezone


# Device type → Alexa displayCategory
DEVICE_TYPE_TO_CATEGORY = {
    "light": "LIGHT",
    "switch": "SWITCH",
    "plug": "SMARTPLUG",
    "sensor": "TEMPERATURE_SENSOR",
    "fan": "FAN",
    "lock": "SMARTLOCK",
}

# Capability → Alexa interface mapping
CAPABILITY_TO_INTERFACE = {
    "turn_on": {
        "type": "AlexaInterface",
        "interface": "Alexa.PowerController",
        "version": "3",
        "properties": {
            "supported": [{"name": "powerState"}],
            "proactivelyReported": True,
            "retrievable": True,
        },
    },
    "turn_off": {
        "type": "AlexaInterface",
        "interface": "Alexa.PowerController",
        "version": "3",
        "properties": {
            "supported": [{"name": "powerState"}],
            "proactivelyReported": True,
            "retrievable": True,
        },
    },
    "set_brightness": {
        "type": "AlexaInterface",
        "interface": "Alexa.BrightnessController",
        "version": "3",
        "properties": {
            "supported": [{"name": "brightness"}],
            "proactivelyReported": True,
            "retrievable": True,
        },
    },
    "temperature_read": {
        "type": "AlexaInterface",
        "interface": "Alexa.TemperatureSensor",
        "version": "3",
        "properties": {
            "supported": [{"name": "temperature"}],
            "proactivelyReported": True,
            "retrievable": True,
        },
    },
}


def map_device_type_to_category(device_type: str) -> str:
    """Map Hermione device type to Alexa displayCategory."""
    return DEVICE_TYPE_TO_CATEGORY.get(device_type, "OTHER")


def map_capabilities_to_interfaces(capabilities: list[str]) -> list[dict]:
    """Map Hermione capabilities to Alexa interface definitions.

    Deduplicates interfaces (e.g., turn_on and turn_off both map to PowerController).
    """
    seen_interfaces: set[str] = set()
    interfaces: list[dict] = []

    for cap in capabilities:
        if cap in CAPABILITY_TO_INTERFACE:
            interface_def = CAPABILITY_TO_INTERFACE[cap]
            interface_name = interface_def["interface"]
            if interface_name not in seen_interfaces:
                seen_interfaces.add(interface_name)
                interfaces.append(interface_def)

    # Always include Alexa base interface
    interfaces.append({
        "type": "AlexaInterface",
        "interface": "Alexa",
        "version": "3",
    })

    return interfaces


def map_device_to_endpoint(device) -> dict:
    """Convert a Hermione DeviceInfo to an Alexa Smart Home endpoint.

    Args:
        device: DeviceInfo instance with device_id, name, type, capabilities, etc.

    Returns:
        Alexa Smart Home endpoint dict.
    """
    category = map_device_type_to_category(device.type)
    capabilities = map_capabilities_to_interfaces(device.capabilities)

    return {
        "endpointId": device.device_id,
        "friendlyName": device.name,
        "description": f"Hermione {device.type} device: {device.name}",
        "manufacturerName": "Hermione",
        "displayCategories": [category],
        "capabilities": capabilities,
    }


def format_power_state(state: dict) -> str:
    """Return 'ON' or 'OFF' based on device state.

    Checks for relay='on' or on=True patterns.
    """
    if state.get("relay") == "on":
        return "ON"
    if state.get("on") is True:
        return "ON"
    if state.get("power") == "on":
        return "ON"
    if state.get("powerState") == "ON":
        return "ON"
    return "OFF"


def format_brightness(state: dict) -> int:
    """Return brightness as integer clamped 0-100."""
    brightness = state.get("brightness", 0)
    try:
        brightness = int(brightness)
    except (ValueError, TypeError):
        brightness = 0
    return max(0, min(100, brightness))


def format_state_report(device) -> dict:
    """Format device state as Alexa StateReport format.

    Args:
        device: DeviceInfo instance with state dict.

    Returns:
        Alexa StateReport-compatible dict with properties array.
    """
    now = datetime.now(timezone.utc).isoformat()
    properties = []

    # Power state
    if any(cap in device.capabilities for cap in ("turn_on", "turn_off")):
        properties.append({
            "namespace": "Alexa.PowerController",
            "name": "powerState",
            "value": format_power_state(device.state),
            "timeOfSample": now,
            "uncertaintyInMilliseconds": 500,
        })

    # Brightness
    if "set_brightness" in device.capabilities:
        properties.append({
            "namespace": "Alexa.BrightnessController",
            "name": "brightness",
            "value": format_brightness(device.state),
            "timeOfSample": now,
            "uncertaintyInMilliseconds": 500,
        })

    # Temperature
    if "temperature_read" in device.capabilities:
        temp = device.state.get("temperature", 0)
        properties.append({
            "namespace": "Alexa.TemperatureSensor",
            "name": "temperature",
            "value": {
                "value": float(temp) if temp else 0.0,
                "scale": "CELSIUS",
            },
            "timeOfSample": now,
            "uncertaintyInMilliseconds": 1000,
        })

    # Connectivity (always report)
    properties.append({
        "namespace": "Alexa.EndpointHealth",
        "name": "connectivity",
        "value": {"value": "OK" if device.status == "online" else "UNREACHABLE"},
        "timeOfSample": now,
        "uncertaintyInMilliseconds": 0,
    })

    return {
        "context": {
            "properties": properties,
        },
        "event": {
            "header": {
                "namespace": "Alexa",
                "name": "StateReport",
                "payloadVersion": "3",
                "messageId": "",
            },
            "endpoint": {
                "endpointId": device.device_id,
            },
            "payload": {},
        },
    }
