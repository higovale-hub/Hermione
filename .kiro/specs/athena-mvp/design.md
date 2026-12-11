# Design Document: Athena MVP (Phase 1)

## Overview

The Athena MVP implements an end-to-end intelligent conversational agent with voice capabilities and IoT control. The system follows an event-driven microservices architecture with a central FastAPI backend orchestrating all interactions.

The core flow is: User input (text or audio) → Agent Core (LangGraph intent classification and response generation) → Output (text or synthesized audio). IoT commands are executed as side effects during agent processing via MQTT publish/subscribe.

Key architectural decisions:
- **LangGraph** for agent orchestration provides a composable, stateful graph execution model
- **MQTT** for IoT communication enables decoupled, low-latency device control
- **Redis** for session context allows fast read/write of transient conversation state
- **PostgreSQL** for persistence stores durable data (users, history, devices)
- **WebSocket** for real-time communication reduces latency for voice interactions

## Architecture

```mermaid
graph TB
    subgraph "Client Layer"
        APP[Flutter Mobile App]
    end

    subgraph "API Layer"
        REST[REST API - FastAPI]
        WS[WebSocket Handler]
        AUTH[JWT Auth Middleware]
    end

    subgraph "Core Layer"
        AGENT[Agent Core - LangGraph]
        VOICE[Voice Engine]
        IOT[IoT Manager]
    end

    subgraph "External Services"
        WHISPER[OpenAI Whisper API]
        ELEVEN[ElevenLabs API]
        OPENAI[OpenAI Chat API]
    end

    subgraph "Data Layer"
        PG[(PostgreSQL)]
        REDIS[(Redis)]
        MQTT[Mosquitto MQTT Broker]
    end

    subgraph "IoT Layer"
        ESP[ESP32 Device]
    end

    APP -->|HTTP/WS| REST
    APP -->|WebSocket| WS
    REST --> AUTH
    WS --> AUTH
    AUTH --> AGENT
    AUTH --> VOICE
    AUTH --> IOT

    AGENT --> OPENAI
    AGENT --> IOT
    AGENT --> REDIS
    AGENT --> PG

    VOICE --> WHISPER
    VOICE --> ELEVEN

    IOT --> MQTT
    MQTT --> ESP
    ESP --> MQTT

```

### Request Flow Sequence

```mermaid
sequenceDiagram
    participant User
    participant App as Flutter App
    participant API as FastAPI
    participant Agent as Agent Core
    participant Voice as Voice Engine
    participant IoT as IoT Manager
    participant MQTT as Mosquitto
    participant Device as ESP32

    User->>App: Speaks/Types message
    App->>API: POST /conversation/message or WS
    API->>Agent: process_message(text, context)
    Agent->>Agent: classify_intent()
    
    alt Intent: iot_command
        Agent->>IoT: handle_iot_command(device, action)
        IoT->>MQTT: publish(athena/devices/{id}/command)
        MQTT->>Device: Forward command
        Device->>MQTT: publish state update
        MQTT->>IoT: Receive state
        IoT->>Agent: Command result
    else Intent: conversation
        Agent->>Agent: generate_response(LLM + personality)
    end
    
    Agent->>API: Response text
    API->>App: JSON response
    
    opt Voice mode
        App->>API: POST /voice/synthesize
        API->>Voice: text_to_speech(text)
        Voice->>API: Audio bytes
        API->>App: Audio stream
        App->>User: Play audio
    end
```

## Components and Interfaces

### 1. Agent Core (`backend/app/core/agent.py`)

The Agent Core uses LangGraph to build a stateful execution graph. The graph has the following nodes:

- **classify_intent**: Uses OpenAI to categorize the user message
- **handle_conversation**: Generates a conversational response with Athena's personality
- **handle_iot_command**: Extracts device + action and delegates to IoT Manager
- **store_context**: Persists messages to Redis (session) and PostgreSQL (history)

**Interface:**

```python
class AgentState(TypedDict):
    messages: list[dict]          # Conversation history
    intent: str | None            # Classified intent
    context: dict                 # Session context from Redis
    user_id: str                  # Authenticated user
    conversation_id: str          # Active conversation
    response: str | None          # Generated response

class AthenaAgent:
    async def process_message(self, message: str, user_id: str, conversation_id: str | None) -> AgentResponse
    async def classify_intent(self, message: str, context: dict) -> str
    async def handle_conversation(self, state: AgentState) -> AgentState
    async def handle_iot_command(self, state: AgentState) -> AgentState
```

**LangGraph Graph Definition:**

```python
from langgraph.graph import StateGraph, END

graph = StateGraph(AgentState)
graph.add_node("classify", classify_intent_node)
graph.add_node("conversation", handle_conversation_node)
graph.add_node("iot_command", handle_iot_command_node)
graph.add_node("store", store_context_node)

graph.set_entry_point("classify")
graph.add_conditional_edges("classify", route_by_intent, {
    "conversation": "conversation",
    "iot_command": "iot_command",
})
graph.add_edge("conversation", "store")
graph.add_edge("iot_command", "store")
graph.add_edge("store", END)
```

### 2. Voice Engine (`backend/app/core/voice.py`)

Handles STT via Whisper and TTS via ElevenLabs.

**Interface:**

```python
class VoiceEngine:
    async def speech_to_text(self, audio_bytes: bytes, language: str = "pt") -> TranscriptionResult
    async def text_to_speech(self, text: str) -> bytes
```

**TranscriptionResult:**

```python
class TranscriptionResult(BaseModel):
    text: str
    confidence: float
    language: str
```

### 3. IoT Manager (`backend/app/core/mqtt_client.py`)

Manages MQTT communication and device registry.

**Interface:**

```python
class DeviceInfo(BaseModel):
    device_id: str
    name: str
    type: str
    capabilities: list[str]
    status: str  # online | offline
    state: dict
    last_seen: datetime

class MQTTManager:
    # Device registry (in-memory, synced to DB)
    devices: dict[str, DeviceInfo]
    
    async def connect(self) -> None
    async def disconnect(self) -> None
    async def send_device_command(self, device_id: str, action: str, params: dict) -> CommandResult
    async def get_device_state(self, device_id: str) -> DeviceInfo | None
    async def list_devices(self) -> list[DeviceInfo]
    
    # Internal handlers for MQTT messages
    async def _on_state_update(self, device_id: str, payload: dict) -> None
    async def _on_sensor_data(self, device_id: str, payload: dict) -> None
    async def _on_device_discovery(self, payload: dict) -> None
```

**MQTT Topic Structure:**

| Topic | Direction | Purpose |
|-------|-----------|---------|
| `athena/devices/{id}/command` | Backend → Device | Send commands |
| `athena/devices/{id}/state` | Device → Backend | State updates |
| `athena/devices/{id}/state/get` | Backend → Device | Request state |
| `athena/devices/{id}/sensors` | Device → Backend | Sensor data |
| `athena/devices/discovery` | Device → Backend | Device announcements |

### 4. Auth Module (`backend/app/core/auth.py`)

JWT-based authentication.

**Interface:**

```python
class AuthService:
    def create_access_token(self, user_id: str, email: str) -> str
    def verify_token(self, token: str) -> TokenPayload
    async def authenticate_user(self, email: str, password: str) -> User | None
    async def get_current_user(self, token: str) -> User
```

### 5. Database Layer (`backend/app/models/`)

SQLAlchemy models with async support.

### 6. Flutter Mobile App (`app/`)

Riverpod-based state management with WebSocket and HTTP clients.

**Key Components:**

- `AuthProvider`: Manages JWT token storage and login state
- `ChatProvider`: Manages message list and WebSocket connection
- `VoiceProvider`: Handles audio recording, sending, and playback
- `DeviceProvider`: Manages device list and command sending

## Data Models

### PostgreSQL Schema

```mermaid
erDiagram
    User {
        uuid id PK
        string email UK
        string hashed_password
        string name
        datetime created_at
        datetime updated_at
    }
    
    Conversation {
        uuid id PK
        uuid user_id FK
        string title
        datetime created_at
        datetime updated_at
    }
    
    Message {
        uuid id PK
        uuid conversation_id FK
        string role
        text content
        datetime timestamp
    }
    
    Device {
        uuid id PK
        string device_id UK
        string name
        string type
        json capabilities
        string status
        json state
        datetime last_seen
        datetime created_at
    }
    
    User ||--o{ Conversation : has
    Conversation ||--o{ Message : contains
```

### Redis Session Structure

```
Key: session:{user_id}:{conversation_id}
Type: Hash
Fields:
  - messages: JSON array of last 10 messages
  - context: JSON object with extracted entities
  - last_activity: Unix timestamp
TTL: 3600 seconds (1 hour)
```

### MQTT Message Payloads

**Command (Backend → Device):**
```json
{
  "action": "turn_on | turn_off | set_brightness | status",
  "params": {"brightness": 75}
}
```

**State (Device → Backend):**
```json
{
  "device_id": "esp32_001",
  "status": "online",
  "type": "switch",
  "state": {"relay": "on", "uptime": 3600}
}
```

**Sensors (Device → Backend):**
```json
{
  "device_id": "esp32_001",
  "temperature": 25.5,
  "humidity": 60.0,
  "timestamp": 1690000000
}
```

**Discovery (Device → Backend):**
```json
{
  "device_id": "esp32_001",
  "name": "Luz da Sala",
  "type": "switch",
  "capabilities": ["turn_on", "turn_off"],
  "firmware_version": "1.0.0"
}
```


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Intent classification output validity

*For any* user message string, the Agent_Core classify_intent function SHALL return a value that is a member of the set {iot_command, conversation, search, automation}.

**Validates: Requirements 1.1**

### Property 2: IoT command extraction produces valid command structure

*For any* message classified as iot_command and a non-empty device registry, the Agent_Core SHALL extract a device_id that exists in the registry and an action that is a member of {turn_on, turn_off, set_brightness, status}.

**Validates: Requirements 1.3, 3.5**

### Property 3: Context persistence round-trip

*For any* processed message within a session, the message content stored in Redis SHALL be retrievable and equal to the original message content when queried by session key.

**Validates: Requirements 1.4**

### Property 4: Message history persistence

*For any* processed message, the PostgreSQL Message table SHALL contain both a user-role record and an assistant-role record with the correct conversation_id association.

**Validates: Requirements 1.6**

### Property 5: MQTT topic construction

*For any* device_id string and valid action, the IoT_Manager SHALL publish to the topic `athena/devices/{device_id}/command` where the topic contains the exact device_id provided.

**Validates: Requirements 3.1**

### Property 6: Device state update on MQTT message

*For any* valid state payload received on topic `athena/devices/{device_id}/state`, the in-memory device registry SHALL reflect the new state values for that device_id.

**Validates: Requirements 3.2**

### Property 7: Sensor data timestamping

*For any* sensor payload received from a device, the stored sensor reading SHALL include a timestamp and the original sensor values SHALL be preserved unchanged.

**Validates: Requirements 3.3**

### Property 8: Device discovery registration

*For any* valid discovery payload, the device SHALL appear in the device registry with all capabilities from the discovery message present in the registered capabilities list.

**Validates: Requirements 3.4**

### Property 9: Command validation rejects unavailable devices

*For any* command targeting a device_id that is either not registered or has status "offline", the IoT_Manager SHALL return an error result (not a success).

**Validates: Requirements 3.6, 3.7**

### Property 10: Voice API error resilience

*For any* error returned by the Whisper or ElevenLabs external APIs, the Voice_Engine SHALL return a result containing a non-empty descriptive error message rather than raising an unhandled exception.

**Validates: Requirements 2.5, 2.6**

## Error Handling

### Strategy

All errors follow a layered approach:

1. **External API Errors** (Whisper, ElevenLabs, OpenAI): Caught at the service layer, wrapped in descriptive error responses. Voice errors fall back to text-only mode.
2. **MQTT Errors**: Connection loss triggers reconnection with exponential backoff. Command timeouts return error to caller.
3. **Database Errors**: SQLAlchemy exceptions are caught and converted to HTTP 500 with generic message. Transactions are rolled back.
4. **Validation Errors**: Pydantic validation produces HTTP 422 with field-level error details.
5. **Authentication Errors**: Invalid/expired JWT returns HTTP 401.

### Error Response Format

```python
class ErrorResponse(BaseModel):
    error: str           # Error code (e.g., "device_not_found")
    message: str         # Human-readable description
    details: dict = {}   # Additional context
```

### Retry Policies

| Component | Retry Strategy | Max Retries | Backoff |
|-----------|---------------|-------------|---------|
| OpenAI API | Exponential | 3 | 1s, 2s, 4s |
| ElevenLabs API | Exponential | 2 | 1s, 2s |
| Whisper API | Exponential | 2 | 1s, 2s |
| MQTT Connection | Exponential | ∞ | 1s → 60s max |
| Redis Connection | Exponential | 5 | 0.5s, 1s, 2s, 4s, 8s |

### Fallback Behaviors

- **TTS failure**: Return text-only response, log warning
- **STT failure**: Return error to client with "retry" suggestion
- **LLM failure**: Return generic "unable to process" message in Portuguese
- **MQTT failure**: Queue commands for retry, mark device as "unknown" status
- **Redis failure**: Fall back to stateless processing (no context), log error

## Testing Strategy

### Dual Testing Approach

The testing strategy combines:
- **Property-based tests** for universal correctness properties (using `hypothesis` library for Python)
- **Unit tests** for specific examples, edge cases, and integration points
- **Integration tests** for external API interactions and end-to-end flows

### Property-Based Testing

**Library**: `hypothesis` (Python) for backend
**Configuration**: Minimum 100 iterations per property test
**Tag format**: `Feature: athena-mvp, Property {N}: {title}`

Properties to test:
- Intent classification output validity (Property 1)
- IoT command extraction (Property 2)
- Context persistence round-trip (Property 3)
- Message history persistence (Property 4)
- MQTT topic construction (Property 5)
- Device state update (Property 6)
- Sensor data timestamping (Property 7)
- Device discovery registration (Property 8)
- Command validation for unavailable devices (Property 9)
- Voice API error resilience (Property 10)

### Unit Testing

**Framework**: `pytest` with `pytest-asyncio`
**Focus Areas**:
- API endpoint response shapes and status codes
- Authentication token creation and validation
- Database model creation and relationships
- Specific edge cases (empty messages, malformed payloads)

### Integration Testing

**Framework**: `pytest` with Docker test containers
**Focus Areas**:
- Full voice pipeline (mock audio → transcription → response → synthesis)
- MQTT publish/subscribe roundtrip
- Database migrations and queries
- WebSocket connection lifecycle

### Flutter Testing

**Framework**: `flutter_test` with `mockito`
**Focus Areas**:
- Widget rendering (login, chat, devices)
- State management (Riverpod providers)
- HTTP/WebSocket client behavior with mocks

### Test Organization

```
backend/tests/
├── properties/          # Property-based tests (hypothesis)
│   ├── test_agent_properties.py
│   ├── test_iot_properties.py
│   └── test_voice_properties.py
├── unit/                # Unit tests
│   ├── test_agent.py
│   ├── test_auth.py
│   ├── test_mqtt.py
│   └── test_voice.py
├── integration/         # Integration tests
│   ├── test_api_endpoints.py
│   ├── test_mqtt_flow.py
│   └── test_database.py
└── conftest.py          # Shared fixtures
```
