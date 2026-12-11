# MQTT Topics - Hermione IoT

## Estrutura de Tópicos

```
hermione/
├── devices/
│   ├── {device_id}/
│   │   ├── command      # Backend → Device (comandos)
│   │   ├── state        # Device → Backend (estado atual)
│   │   ├── state/get    # Backend → Device (solicita estado)
│   │   └── sensors      # Device → Backend (dados de sensores)
│   └── discovery        # Devices anunciam-se aqui
├── system/
│   ├── status           # Status geral do sistema
│   └── logs             # Logs centralizados
└── automations/
    └── trigger          # Triggers de automação
```

## Payloads

### Command (Backend → Device)
```json
{
  "action": "turn_on | turn_off | set_brightness | status",
  "params": {
    "brightness": 75
  }
}
```

### State (Device → Backend)
```json
{
  "device_id": "esp32_001",
  "status": "online",
  "type": "switch",
  "state": {
    "relay": "on",
    "uptime": 3600
  }
}
```

### Sensors (Device → Backend)
```json
{
  "device_id": "esp32_001",
  "temperature": 25.5,
  "humidity": 60.0,
  "timestamp": 1690000000
}
```

### Discovery (Device → Backend)
```json
{
  "device_id": "esp32_001",
  "name": "Luz da Sala",
  "type": "switch",
  "capabilities": ["turn_on", "turn_off"],
  "firmware_version": "1.0.0"
}
```
