/**
 * Hermione IoT Device - Configuration
 * 
 * Copy this file to config_local.h and update with your actual values.
 * config_local.h is gitignored for security.
 */

#ifndef CONFIG_H
#define CONFIG_H

// ============================================================
// WiFi Configuration
// ============================================================
#define WIFI_SSID       "YOUR_WIFI_SSID"
#define WIFI_PASS       "YOUR_WIFI_PASSWORD"

// ============================================================
// MQTT Broker Configuration
// ============================================================
#define MQTT_HOST       "192.168.1.100"
#define MQTT_PORT       1883
#define MQTT_USER       ""    // Leave empty if no auth
#define MQTT_PASS       ""    // Leave empty if no auth

// ============================================================
// Device Configuration
// ============================================================
#define DEVICE_ID       "esp32_001"
#define DEVICE_NAME     "Luz da Sala"
#define DEVICE_TYPE     "switch"
#define FIRMWARE_VER    "1.0.0"

// ============================================================
// Hardware Pin Assignments
// ============================================================
#define LED_PIN         2       // GPIO 2 - Controllable LED (PWM brightness)
#define STATUS_LED_PIN  2       // GPIO 2 - Status feedback LED (same as LED_PIN on DevKit)
#define DHT_PIN         4       // GPIO 4 - DHT22 sensor data pin
#define DHT_TYPE        DHT22   // DHT sensor type (DHT11, DHT22, or DHT21)

// ============================================================
// PWM Configuration
// ============================================================
#define PWM_CHANNEL     0
#define PWM_FREQ        5000    // 5 kHz
#define PWM_RESOLUTION  8       // 8-bit (0-255)

// ============================================================
// Timing Configuration
// ============================================================
#define SENSOR_INTERVAL_MS      30000   // Sensor publish interval (30s)
#define MQTT_BACKOFF_MIN_MS     1000    // Initial MQTT reconnect delay (1s)
#define MQTT_BACKOFF_MAX_MS     60000   // Max MQTT reconnect delay (60s)
#define WIFI_RECONNECT_MS       5000    // WiFi reconnect interval (5s)

// ============================================================
// Status LED Blink Rates
// ============================================================
#define LED_BLINK_FAST  200     // Fast blink: WiFi connecting (ms)
#define LED_BLINK_SLOW  1000    // Slow blink: MQTT connecting (ms)

#endif // CONFIG_H
