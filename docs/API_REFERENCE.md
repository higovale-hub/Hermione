# API Reference - Athena

## Base URL
```
http://localhost:8000/api/v1
```

## Endpoints

---

### Conversation

#### POST /conversation/message
Envia uma mensagem de texto para o agente.

**Request Body:**
```json
{
  "content": "Ligue a luz da sala",
  "conversation_id": "uuid-optional"
}
```

**Response:**
```json
{
  "content": "Pronto! Luz da sala ligada.",
  "conversation_id": "uuid",
  "intent": "iot_command"
}
```

#### WebSocket /conversation/ws
Conexão WebSocket para conversação em tempo real (texto e áudio).

**Mensagem de envio:**
```json
{
  "type": "text",
  "content": "Qual a temperatura do quarto?"
}
```

---

### Voice

#### POST /voice/transcribe
Converte áudio em texto (Speech-to-Text).

**Request:** `multipart/form-data`
- `file`: arquivo de áudio (WAV, MP3, WEBM)

**Response:**
```json
{
  "text": "Texto transcrito do áudio",
  "confidence": 0.95,
  "language": "pt-BR"
}
```

#### POST /voice/synthesize
Converte texto em áudio (Text-to-Speech).

**Request Body:**
```json
{
  "text": "Olá, eu sou a Athena!",
  "voice_id": "optional-voice-id"
}
```

**Response:** Audio stream (MP3)

---

### Devices

#### GET /devices/
Lista todos os dispositivos IoT registrados.

**Response:**
```json
[
  {
    "id": "esp32_001",
    "name": "Luz da Sala",
    "type": "switch",
    "status": "online",
    "state": {"relay": "off"}
  }
]
```

#### POST /devices/command
Envia comando para um dispositivo.

**Request Body:**
```json
{
  "device_id": "esp32_001",
  "action": "turn_on",
  "params": {}
}
```

**Response:**
```json
{
  "status": "sent",
  "device_id": "esp32_001",
  "action": "turn_on"
}
```

#### GET /devices/{device_id}
Retorna detalhes de um dispositivo específico.

---

### Health

#### GET /health
Verifica se o serviço está ativo.

**Response:**
```json
{
  "status": "healthy",
  "service": "athena"
}
```

---

## Autenticação

Todos os endpoints (exceto /health) requerem autenticação JWT:

```
Authorization: Bearer <token>
```

## WebSocket Protocol

### Conexão
```
ws://localhost:8000/api/v1/conversation/ws
```

### Formatos de mensagem

**Texto:**
```json
{"type": "text", "content": "mensagem"}
```

**Áudio (base64):**
```json
{"type": "audio", "data": "base64_encoded_audio", "format": "webm"}
```

## Rate Limits

| Endpoint | Limite |
|----------|--------|
| /conversation/message | 60 req/min |
| /voice/transcribe | 20 req/min |
| /voice/synthesize | 30 req/min |
| /devices/command | 100 req/min |
