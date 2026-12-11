# Athena IoT - ESP32 MQTT Device

Firmware for ESP32 devices that connect to the Athena IoT platform via MQTT.

## Features

- WiFi connection with automatic reconnection
- MQTT connection with exponential backoff (1s → 2s → 4s → 8s → ... → 60s max)
- Status LED feedback: fast blink (WiFi connecting), slow blink (MQTT connecting), solid (connected)
- Device discovery announcement on boot/reconnect
- Command handling: turn_on, turn_off, set_brightness (PWM), status
- DHT22 temperature/humidity sensor reading (with simulation fallback)
- Periodic sensor data publishing every 30 seconds

## Hardware

| Component | GPIO Pin | Description |
|-----------|----------|-------------|
| Built-in LED | GPIO 2 | Status indicator + PWM brightness control |
| DHT22 Sensor | GPIO 4 | Temperature and humidity sensor |

## LED Status Indicators

| LED Behavior | Meaning |
|-------------|---------|
| Fast blink (150ms) | Connecting to WiFi |
| Slow blink (500ms) | WiFi connected, connecting to MQTT |
| Solid ON | Fully connected (WiFi + MQTT) |

## MQTT Topics

| Topic | Direction | Purpose |
|-------|-----------|---------|
| `athena/devices/discovery` | Device → Broker | Device announcement on boot |
| `athena/devices/{device_id}/command` | Broker → Device | Receive commands |
| `athena/devices/{device_id}/state` | Device → Broker | Publish state after commands |
| `athena/devices/{device_id}/sensors` | Device → Broker | Periodic sensor data |

## MQTT Client ID

Format: `athena_esp32_{device_id}` (e.g., `athena_esp32_esp32_001`)

## Setup

1. Install [PlatformIO](https://platformio.org/)
2. Update WiFi and MQTT settings in `include/config.h`
3. Connect ESP32 via USB
4. Build and upload:

```bash
pio run -t upload
pio device monitor
```

## Configuration

Edit `include/config.h`:

```cpp
#define WIFI_SSID       "YOUR_WIFI_SSID"
#define WIFI_PASS       "YOUR_WIFI_PASSWORD"
#define MQTT_HOST       "192.168.1.100"
#define MQTT_PORT       1883
#define MQTT_USER       ""    // Leave empty if no auth
#define MQTT_PASS       ""    // Leave empty if no auth
#define DEVICE_ID       "esp32_001"
```

## Command Payloads

### Turn On
```json
{"action": "turn_on"}
```

### Turn Off
```json
{"action": "turn_off"}
```

### Set Brightness (0-100%)
```json
{"action": "set_brightness", "params": {"brightness": 75}}
```

### Request Status
```json
{"action": "status"}
```

## Reconnection Strategy

The MQTT reconnection uses exponential backoff:
- Initial delay: 1 second
- Each failed attempt doubles the delay: 1s → 2s → 4s → 8s → 16s → 32s → 60s
- Maximum delay capped at 60 seconds
- Delay resets to 1 second on successful connection
