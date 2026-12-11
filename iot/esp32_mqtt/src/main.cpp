/**
 * Hermione IoT Device - ESP32 MQTT Client
 * 
 * Features:
 * - WiFi connection with auto-reconnect
 * - MQTT connection with exponential backoff (1s → 60s max)
 * - Status LED feedback: fast blink (WiFi), slow blink (MQTT), solid (connected)
 * - Device discovery announcement on boot
 * - Command handling: LED on/off, set_brightness (PWM), status
 * - DHT22 temperature/humidity sensor (or simulated if no sensor)
 * - Periodic sensor data publishing every 30 seconds
 */

#include <Arduino.h>
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include "config.h"

// ============================================================
// MQTT Topics (built from DEVICE_ID)
// ============================================================
static String topicCommand;
static String topicState;
static String topicSensors;
static const char* TOPIC_DISCOVERY = "hermione/devices/discovery";

// ============================================================
// MQTT Client ID: "hermione_esp32_{device_id}"
// ============================================================
static String mqttClientId;

// ============================================================
// Global Objects
// ============================================================
WiFiClient espClient;
PubSubClient mqttClient(espClient);
DHT dht(DHT_PIN, DHT_TYPE);

// ============================================================
// Device State
// ============================================================
bool ledOn = false;
int brightness = 255;   // 0-255 PWM value

// ============================================================
// Sensor State
// ============================================================
unsigned long lastSensorPublish = 0;
bool dhtAvailable = false;

// ============================================================
// MQTT Reconnection State (exponential backoff)
// ============================================================
unsigned long mqttReconnectDelay = MQTT_BACKOFF_MIN_MS;
unsigned long lastMqttAttempt = 0;

// ============================================================
// WiFi Reconnection State
// ============================================================
unsigned long lastWifiAttempt = 0;

// ============================================================
// Status LED State
// ============================================================
unsigned long lastLedToggle = 0;
bool statusLedState = false;

// Connection state enum for LED feedback
enum ConnectionState {
    STATE_WIFI_CONNECTING,
    STATE_MQTT_CONNECTING,
    STATE_CONNECTED
};
ConnectionState connState = STATE_WIFI_CONNECTING;

// ============================================================
// Forward Declarations
// ============================================================
void setupWiFi();
void checkWiFi();
bool connectMQTT();
void checkMQTT();
void mqttCallback(char* topic, byte* payload, unsigned int length);
void handleCommand(const char* payload);
void publishState();
void publishDiscovery();
void publishSensorData();
void setLed(bool on, int level);
void updateStatusLed();

// ============================================================
// Status LED Management
// ============================================================

void updateStatusLed() {
    unsigned long now = millis();

    switch (connState) {
        case STATE_WIFI_CONNECTING:
            // Fast blink while connecting to WiFi
            if (now - lastLedToggle >= LED_BLINK_FAST) {
                lastLedToggle = now;
                statusLedState = !statusLedState;
                digitalWrite(STATUS_LED_PIN, statusLedState ? HIGH : LOW);
            }
            break;

        case STATE_MQTT_CONNECTING:
            // Slow blink while connecting to MQTT
            if (now - lastLedToggle >= LED_BLINK_SLOW) {
                lastLedToggle = now;
                statusLedState = !statusLedState;
                digitalWrite(STATUS_LED_PIN, statusLedState ? HIGH : LOW);
            }
            break;

        case STATE_CONNECTED:
            // Solid ON when fully connected
            if (!statusLedState) {
                statusLedState = true;
                digitalWrite(STATUS_LED_PIN, HIGH);
            }
            break;
    }
}

// ============================================================
// WiFi Management
// ============================================================

void setupWiFi() {
    Serial.println();
    Serial.print("[WiFi] Connecting to ");
    Serial.println(WIFI_SSID);

    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASS);

    connState = STATE_WIFI_CONNECTING;

    int attempts = 0;
    while (WiFi.status() != WL_CONNECTED && attempts < 40) {
        delay(500);
        Serial.print(".");
        // Blink LED fast during initial WiFi connection
        statusLedState = !statusLedState;
        digitalWrite(STATUS_LED_PIN, statusLedState ? HIGH : LOW);
        attempts++;
    }

    if (WiFi.status() == WL_CONNECTED) {
        Serial.println();
        Serial.println("[WiFi] Connected!");
        Serial.print("[WiFi] IP: ");
        Serial.println(WiFi.localIP());
        connState = STATE_MQTT_CONNECTING;
    } else {
        Serial.println();
        Serial.println("[WiFi] Initial connection failed. Will retry in loop.");
    }
}

void checkWiFi() {
    if (WiFi.status() != WL_CONNECTED) {
        connState = STATE_WIFI_CONNECTING;
        unsigned long now = millis();
        if (now - lastWifiAttempt >= WIFI_RECONNECT_MS) {
            lastWifiAttempt = now;
            Serial.println("[WiFi] Disconnected. Reconnecting...");
            WiFi.disconnect();
            WiFi.begin(WIFI_SSID, WIFI_PASS);
        }
    }
}

// ============================================================
// LED / PWM Control
// ============================================================

void setLed(bool on, int level) {
    ledOn = on;
    brightness = level;

    if (on) {
        ledcWrite(PWM_CHANNEL, brightness);
    } else {
        ledcWrite(PWM_CHANNEL, 0);
    }
}

// ============================================================
// State Publishing
// ============================================================

void publishState() {
    JsonDocument doc;
    doc["device_id"] = DEVICE_ID;
    doc["status"] = "online";
    doc["type"] = DEVICE_TYPE;

    JsonObject state = doc["state"].to<JsonObject>();
    state["relay"] = ledOn ? "on" : "off";
    state["brightness"] = brightness;
    state["uptime"] = millis() / 1000;

    char buffer[256];
    serializeJson(doc, buffer);
    mqttClient.publish(topicState.c_str(), buffer);

    Serial.print("[MQTT] Published state: ");
    Serial.println(buffer);
}

// ============================================================
// Discovery
// ============================================================

void publishDiscovery() {
    JsonDocument doc;
    doc["device_id"] = DEVICE_ID;
    doc["name"] = DEVICE_NAME;
    doc["type"] = DEVICE_TYPE;
    doc["firmware_version"] = FIRMWARE_VER;

    JsonArray capabilities = doc["capabilities"].to<JsonArray>();
    capabilities.add("turn_on");
    capabilities.add("turn_off");
    capabilities.add("set_brightness");

    char buffer[256];
    serializeJson(doc, buffer);
    mqttClient.publish(TOPIC_DISCOVERY, buffer);

    Serial.print("[MQTT] Discovery published: ");
    Serial.println(buffer);
}

// ============================================================
// Command Handling
// ============================================================

void handleCommand(const char* payload) {
    JsonDocument doc;
    DeserializationError error = deserializeJson(doc, payload);

    if (error) {
        Serial.print("[CMD] JSON parse error: ");
        Serial.println(error.c_str());
        return;
    }

    const char* action = doc["action"];
    if (!action) {
        Serial.println("[CMD] No action field in payload");
        return;
    }

    Serial.printf("[CMD] Action: %s\n", action);

    if (strcmp(action, "turn_on") == 0) {
        setLed(true, brightness > 0 ? brightness : 255);
        Serial.println("[CMD] LED ON");
    }
    else if (strcmp(action, "turn_off") == 0) {
        setLed(false, 0);
        Serial.println("[CMD] LED OFF");
    }
    else if (strcmp(action, "set_brightness") == 0) {
        JsonObject params = doc["params"];
        if (params && params.containsKey("brightness")) {
            int newBrightness = params["brightness"];
            // Map 0-100 percentage to 0-255 PWM value
            int pwmValue = map(newBrightness, 0, 100, 0, 255);
            setLed(pwmValue > 0, pwmValue);
            Serial.printf("[CMD] Brightness set to %d%% (PWM: %d)\n", newBrightness, pwmValue);
        }
    }
    else if (strcmp(action, "status") == 0) {
        Serial.println("[CMD] Status requested");
    }
    else {
        Serial.printf("[CMD] Unknown action: %s\n", action);
        return;
    }

    // Publish state after every command execution
    publishState();
}

// ============================================================
// MQTT Callback
// ============================================================

void mqttCallback(char* topic, byte* payload, unsigned int length) {
    char message[length + 1];
    memcpy(message, payload, length);
    message[length] = '\0';

    Serial.printf("[MQTT] Received on [%s]: %s\n", topic, message);

    if (String(topic) == topicCommand) {
        handleCommand(message);
    }
}

// ============================================================
// MQTT Connection with Exponential Backoff
// ============================================================

bool connectMQTT() {
    Serial.printf("[MQTT] Connecting as '%s' to %s:%d...\n",
                  mqttClientId.c_str(), MQTT_HOST, MQTT_PORT);

    bool connected = false;

    // Connect with or without credentials
    if (strlen(MQTT_USER) > 0) {
        connected = mqttClient.connect(mqttClientId.c_str(), MQTT_USER, MQTT_PASS);
    } else {
        connected = mqttClient.connect(mqttClientId.c_str());
    }

    if (connected) {
        Serial.println("[MQTT] Connected!");

        // Reset backoff on successful connection
        mqttReconnectDelay = MQTT_BACKOFF_MIN_MS;

        // Update connection state for LED
        connState = STATE_CONNECTED;

        // Subscribe to command topic
        mqttClient.subscribe(topicCommand.c_str());
        Serial.printf("[MQTT] Subscribed to: %s\n", topicCommand.c_str());

        // Publish discovery on (re)connect
        publishDiscovery();

        // Publish initial state
        publishState();

        return true;
    } else {
        Serial.printf("[MQTT] Connection failed, rc=%d\n", mqttClient.state());
        connState = STATE_MQTT_CONNECTING;
        return false;
    }
}

void checkMQTT() {
    if (!mqttClient.connected()) {
        // If we were connected before, update state
        if (connState == STATE_CONNECTED) {
            connState = STATE_MQTT_CONNECTING;
        }

        unsigned long now = millis();
        if (now - lastMqttAttempt >= mqttReconnectDelay) {
            lastMqttAttempt = now;

            Serial.printf("[MQTT] Reconnect attempt (backoff: %lu ms)\n", mqttReconnectDelay);

            if (!connectMQTT()) {
                // Exponential backoff: double the delay, cap at max
                mqttReconnectDelay = min(mqttReconnectDelay * 2, (unsigned long)MQTT_BACKOFF_MAX_MS);
            }
        }
    }
}

// ============================================================
// Sensor Reading and Publishing
// ============================================================

void publishSensorData() {
    float temperature = NAN;
    float humidity = NAN;

    // Try reading from DHT22 sensor
    if (dhtAvailable) {
        temperature = dht.readTemperature();
        humidity = dht.readHumidity();

        if (isnan(temperature) || isnan(humidity)) {
            Serial.println("[SENSOR] DHT22 read failed, using simulated data");
            dhtAvailable = false;
        }
    }

    // Simulate if no real sensor or read failed
    if (isnan(temperature) || isnan(humidity)) {
        temperature = 20.0 + (random(0, 150) / 10.0);  // 20.0 - 35.0 °C
        humidity = 40.0 + (random(0, 400) / 10.0);     // 40.0 - 80.0 %
    }

    JsonDocument doc;
    doc["device_id"] = DEVICE_ID;
    doc["temperature"] = serialized(String(temperature, 1));
    doc["humidity"] = serialized(String(humidity, 1));
    doc["timestamp"] = millis() / 1000;  // Uptime as timestamp (no RTC)

    char buffer[256];
    serializeJson(doc, buffer);
    mqttClient.publish(topicSensors.c_str(), buffer);

    Serial.printf("[SENSOR] Published: T=%.1f°C, H=%.1f%%\n", temperature, humidity);
}

// ============================================================
// Setup
// ============================================================

void setup() {
    Serial.begin(115200);
    delay(100);
    Serial.println();
    Serial.println("=================================");
    Serial.println(" Hermione IoT Device - ESP32");
    Serial.printf(" Device ID: %s\n", DEVICE_ID);
    Serial.printf(" Firmware:  %s\n", FIRMWARE_VER);
    Serial.println("=================================");

    // Build MQTT topics from device ID
    topicCommand = String("hermione/devices/") + DEVICE_ID + "/command";
    topicState   = String("hermione/devices/") + DEVICE_ID + "/state";
    topicSensors = String("hermione/devices/") + DEVICE_ID + "/sensors";

    // Build MQTT client ID: "hermione_esp32_{device_id}"
    mqttClientId = String("hermione_esp32_") + DEVICE_ID;

    // Initialize status LED pin as digital output for blink feedback
    pinMode(STATUS_LED_PIN, OUTPUT);
    digitalWrite(STATUS_LED_PIN, LOW);

    // Initialize LED PWM for brightness control
    ledcSetup(PWM_CHANNEL, PWM_FREQ, PWM_RESOLUTION);
    ledcAttachPin(LED_PIN, PWM_CHANNEL);
    setLed(false, 0);

    // Initialize DHT22 sensor
    dht.begin();
    delay(2000);  // DHT22 needs time to stabilize

    // Test if DHT22 is available
    float testTemp = dht.readTemperature();
    if (!isnan(testTemp)) {
        dhtAvailable = true;
        Serial.println("[SENSOR] DHT22 detected and ready");
    } else {
        dhtAvailable = false;
        Serial.println("[SENSOR] DHT22 not detected - using simulated data");
    }

    // Connect to WiFi
    setupWiFi();

    // Configure MQTT client
    mqttClient.setServer(MQTT_HOST, MQTT_PORT);
    mqttClient.setCallback(mqttCallback);
    mqttClient.setBufferSize(512);  // Larger buffer for JSON payloads

    // Initial MQTT connection attempt
    if (WiFi.status() == WL_CONNECTED) {
        connectMQTT();
    }
}

// ============================================================
// Main Loop
// ============================================================

void loop() {
    // Update status LED based on connection state
    updateStatusLed();

    // Check WiFi connectivity
    checkWiFi();

    // Only attempt MQTT operations when WiFi is connected
    if (WiFi.status() == WL_CONNECTED) {
        // Transition from WiFi connecting to MQTT connecting
        if (connState == STATE_WIFI_CONNECTING) {
            connState = STATE_MQTT_CONNECTING;
        }

        // Check MQTT connectivity (with exponential backoff)
        checkMQTT();

        // Process MQTT messages
        if (mqttClient.connected()) {
            mqttClient.loop();

            // Publish sensor data at configured interval
            unsigned long now = millis();
            if (now - lastSensorPublish >= SENSOR_INTERVAL_MS) {
                lastSensorPublish = now;
                publishSensorData();
            }
        }
    }

    // Small delay to prevent watchdog issues
    delay(10);
}
