# Design Document: Alexa Integration

## Overview

The Alexa Integration adds a new `Alexa_Gateway` router to the Hermione FastAPI backend and two AWS Lambda functions that bridge Amazon Alexa requests to the backend. The Custom Skill enables free-form conversation with Hermione via any Echo device. The Smart Home Skill exposes Hermione's IoT devices as native Alexa endpoints for direct voice control.

The design reuses the existing `Agent_Core` (LangGraph pipeline) for conversation processing and the existing `MQTT_Manager` for device commands — no modifications to those core components are needed. The new code is purely additive: a new API router and two Lambda functions.

## Architecture

```mermaid
graph TD
    subgraph "Amazon Cloud"
        AVS[Alexa Voice Service]
        CSL[Custom Skill Lambda<br/>Node.js]
        SHL[Smart Home Lambda<br/>Node.js]
    end

    subgraph "Hermione Backend (FastAPI)"
        AG[Alexa Gateway Router<br/>/api/v1/alexa/]
        VAL[Request Validator]
        AUTH[Token Resolver]
        AC[Agent Core<br/>LangGraph]
        MQTT[MQTT Manager]
    end

    subgraph "IoT Layer"
        ESP[ESP32 Devices]
    end

    AVS -->|LaunchRequest/IntentRequest| CSL
    AVS -->|Directives| SHL
    CSL -->|POST /alexa/conversation| AG
    SHL -->|POST /alexa/smarthome/*| AG
    AG --> VAL
    AG --> AUTH
    AG -->|conversation| AC
    AG -->|device control| MQTT
    MQTT -->|MQTT publish| ESP
```

### Flow: Custom Skill Conversation
1. User says "Alexa, fala com a Hermione"
2. Alexa sends LaunchRequest → Custom Skill Lambda
3. Lambda POSTs to `/api/v1/alexa/conversation` with `{type: "LaunchRequest", ...}`
4. Alexa Gateway validates signature + skill_id, resolves user token
5. Returns greeting response with `should_end_session: false`
6. User speaks → Alexa sends IntentRequest with CatchAllIntent
7. Lambda extracts utterance from slot, POSTs to `/api/v1/alexa/conversation`
8. Alexa Gateway calls `Agent_Core.process_message()` with user message
9. Returns `{response_text, should_end_session: false, reprompt}`
10. Lambda wraps in SSML, returns to Alexa

### Flow: Smart Home Control
1. User says "Alexa, liga a luz do escritório"
2. Alexa sends TurnOn directive → Smart Home Lambda
3. Lambda POSTs to `/api/v1/alexa/smarthome/control` with `{device_id, action: "turn_on"}`
4. Alexa Gateway calls `MQTT_Manager.send_device_command()`
5. MQTT message published to ESP32
6. Returns success → Lambda formats as Alexa Response event

## Components and Interfaces

### Backend: Alexa Gateway Router (`backend/app/api/alexa.py`)

```python
# Router mounted at /api/v1/alexa/
router = APIRouter()

# Endpoints:
# POST /conversation - handles Custom Skill requests
# POST /smarthome/discovery - returns devices as Alexa endpoints
# POST /smarthome/control - executes device commands
# POST /smarthome/state - reports device state
```

### Backend: Request Validator (`backend/app/core/alexa_validator.py`)

Validates incoming Alexa Custom Skill requests:
- Verifies request signature against Amazon certificate
- Checks skill_id matches configured `alexa_skill_id`
- Checks request timestamp is within tolerance (150 seconds)

```python
async def validate_alexa_request(body: bytes, headers: dict) -> bool:
    """Validate Alexa request signature and skill_id."""
    ...

def verify_skill_id(request_body: dict, expected_skill_id: str) -> bool:
    """Verify the application ID in the request matches our skill."""
    ...
```

### Backend: Device-to-Alexa Mapper (`backend/app/core/alexa_mapper.py`)

Pure functions that transform Hermione device representations into Alexa Smart Home format:

```python
def map_device_to_endpoint(device: DeviceInfo) -> dict:
    """Convert a Hermione DeviceInfo to an Alexa Smart Home endpoint."""
    ...

def map_device_type_to_category(device_type: str) -> str:
    """Map Hermione device type to Alexa displayCategory."""
    ...

def map_capabilities_to_interfaces(capabilities: list[str]) -> list[dict]:
    """Map Hermione capabilities to Alexa interface definitions."""
    ...

def format_state_report(device: DeviceInfo) -> dict:
    """Format device state as Alexa ReportState response."""
    ...

def format_power_state(state: dict) -> str:
    """Return 'ON' or 'OFF' based on device state."""
    ...

def format_brightness(state: dict) -> int:
    """Return brightness as integer 0-100, clamped."""
    ...
```

### Backend: Token Resolver (`backend/app/core/alexa_auth.py`)

Resolves Alexa Account Linking tokens to Hermione user IDs:

```python
async def resolve_alexa_token(access_token: str) -> str | None:
    """Resolve an Alexa access token to a Hermione user_id.
    Returns None if token is invalid or expired."""
    ...
```

### Lambda: Custom Skill (`alexa-skill/custom-skill/index.js`)

Uses ASK SDK (ask-sdk-core). Handlers:
- `LaunchRequestHandler` — sends LaunchRequest to backend, returns SSML greeting
- `CatchAllIntentHandler` — extracts slot value, sends IntentRequest to backend
- `SessionEndedRequestHandler` — forwards to backend, returns empty
- `ErrorHandler` — returns PT-BR fallback speech
- Timeout: axios with 7s timeout, fallback on failure

### Lambda: Smart Home (`alexa-skill/smart-home/index.js`)

Plain Lambda handler (no ASK SDK for Smart Home):
- Routes by `directive.header.namespace`:
  - `Alexa.Discovery` → calls `/smarthome/discovery`
  - `Alexa.PowerController` → calls `/smarthome/control`
  - `Alexa.BrightnessController` → calls `/smarthome/control`
  - `Alexa` (ReportState) → calls `/smarthome/state`
- Formats responses per Alexa Smart Home API v3

### Configuration Files

- `alexa-skill/custom-skill/skill.json` — Skill manifest (PT-BR, invocation "hermione")
- `alexa-skill/custom-skill/models/pt-BR.json` — Interaction model with CatchAllIntent + AMAZON.SearchQuery slot

## Data Models

### Request/Response Models (Backend)

```python
class AlexaConversationRequest(BaseModel):
    type: str  # "LaunchRequest" | "IntentRequest" | "SessionEndedRequest"
    user_id: str
    message: str | None = None
    session_id: str
    locale: str = "pt-BR"
    person_name: str | None = None
    access_token: str | None = None

class AlexaConversationResponse(BaseModel):
    response_text: str
    should_end_session: bool = False
    reprompt: str | None = None
    card: dict | None = None

class AlexaSmartHomeControlRequest(BaseModel):
    device_id: str
    action: str  # "turn_on" | "turn_off" | "set_brightness"
    params: dict = {}
    directive_type: str | None = None

class AlexaSmartHomeControlResponse(BaseModel):
    success: bool
    endpoint_id: str
    payload: dict = {}

class AlexaSmartHomeStateRequest(BaseModel):
    device_id: str
    access_token: str | None = None

class AlexaDiscoveryResponse(BaseModel):
    endpoints: list[dict]
```

### Device Type to Alexa Category Mapping

| Hermione device_type | Alexa displayCategory |
|---------------------|----------------------|
| light               | LIGHT                |
| switch              | SWITCH               |
| plug                | SMARTPLUG            |
| thermostat          | THERMOSTAT           |
| sensor_temperature  | TEMPERATURE_SENSOR   |
| sensor_contact      | CONTACT_SENSOR       |
| sensor_motion       | MOTION_SENSOR        |
| lock                | SMARTLOCK            |
| fan                 | FAN                  |

### Capability to Alexa Interface Mapping

| Hermione capability | Alexa Interface                |
|--------------------|-------------------------------|
| turn_on/turn_off   | Alexa.PowerController         |
| set_brightness     | Alexa.BrightnessController    |
| temperature_read   | Alexa.TemperatureSensor       |
| lock/unlock        | Alexa.LockController          |
| contact_detect     | Alexa.ContactSensor           |
| motion_detect      | Alexa.MotionSensor            |

## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system — essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Conversation endpoint always returns valid response structure

*For any* valid AlexaConversationRequest with type "IntentRequest" and a non-empty message, the Alexa_Gateway SHALL return a response containing a non-empty response_text and a non-empty reprompt field, with should_end_session set to false.

**Validates: Requirements 1.2, 1.4**

### Property 2: Request signature validation correctness

*For any* incoming request to the Alexa_Gateway, requests with invalid signatures or mismatched skill_id SHALL be rejected with HTTP 403, and requests with valid signatures and matching skill_id SHALL be accepted.

**Validates: Requirements 2.1, 2.2, 2.3, 2.4**

### Property 3: Custom Skill Lambda response formatting

*For any* valid backend response (containing response_text, should_end_session, and reprompt), the Custom_Skill_Lambda SHALL produce an Alexa response with the response_text wrapped in SSML, shouldEndSession matching should_end_session, and reprompt wrapped in SSML.

**Validates: Requirements 3.3, 3.4**

### Property 4: Discovery response completeness

*For any* set of registered devices in MQTT_Manager, the discovery endpoint SHALL return exactly one Alexa endpoint per device, and each endpoint SHALL contain a valid endpointId, friendlyName, description, manufacturerName, displayCategories array, and capabilities array.

**Validates: Requirements 5.1, 5.4**

### Property 5: Device-to-endpoint mapping correctness

*For any* Hermione device with a known device_type and capabilities list, the mapper SHALL produce an Alexa endpoint with the correct displayCategory and the corresponding set of Alexa interface capabilities.

**Validates: Requirements 5.2, 5.3**

### Property 6: Smart Home control routes commands to MQTT

*For any* valid AlexaSmartHomeControlRequest with a registered device_id and valid action, the Alexa_Gateway SHALL call MQTT_Manager.send_device_command() with the same device_id, action, and params.

**Validates: Requirements 6.1**

### Property 7: Smart Home control error mapping

*For any* device command that fails (device offline or not found), the Alexa_Gateway SHALL return an Alexa-formatted error response with error type matching the failure reason (ENDPOINT_UNREACHABLE for offline, NO_SUCH_ENDPOINT for not found).

**Validates: Requirements 6.3**

### Property 8: Brightness directive parameter mapping

*For any* SetBrightness directive with a brightness value between 0 and 100, the Alexa_Gateway SHALL map it to action "set_brightness" with params containing the brightness value as an integer.

**Validates: Requirements 6.5**

### Property 9: State report formatting

*For any* device with power and/or brightness state, the state endpoint SHALL return powerState as exactly "ON" or "OFF" based on device on/off status, and brightness as an integer clamped between 0 and 100.

**Validates: Requirements 7.1, 7.2, 7.3**

### Property 10: Token resolution correctness

*For any* access token, the Alexa_Gateway token resolver SHALL return a valid user_id for valid non-expired tokens, and SHALL return an INVALID_AUTHORIZATION_CREDENTIAL error for invalid or expired tokens.

**Validates: Requirements 10.1, 10.2**

## Error Handling

### Backend (Alexa Gateway)

| Error Condition | Response |
|----------------|----------|
| Invalid signature | HTTP 403 Forbidden |
| Invalid/mismatched skill_id | HTTP 403 Forbidden |
| Invalid/expired access token | Alexa INVALID_AUTHORIZATION_CREDENTIAL error |
| Agent_Core timeout (>7s) | Fallback response: "Desculpe, estou demorando para responder. Tente novamente." |
| Agent_Core exception | Fallback response: "Desculpe, ocorreu um erro. Tente novamente." |
| Device not found (Smart Home) | Alexa ENDPOINT_UNREACHABLE error |
| Device offline (Smart Home) | Alexa ENDPOINT_UNREACHABLE error |
| MQTT not connected | Alexa INTERNAL_ERROR |
| Invalid action | HTTP 400 Bad Request |

### Lambda Functions

| Error Condition | Response |
|----------------|----------|
| Backend unreachable (timeout) | SSML fallback: "Desculpe, não consegui me conectar. Tente novamente." |
| Backend HTTP error (5xx) | SSML fallback with generic error message |
| Network error | Custom Skill: SSML error / Smart Home: INTERNAL_ERROR |
| Malformed backend response | Log error, return fallback |

### Timeout Strategy

- Custom Skill Lambda: axios timeout = 7000ms (leaves 1s buffer for Alexa's 8s limit)
- Backend conversation endpoint: asyncio.wait_for with 6.5s timeout on Agent_Core call
- Smart Home Lambda: axios timeout = 5000ms (Smart Home has tighter requirements)

## Testing Strategy

### Property-Based Tests (Python — backend)

Library: **Hypothesis** (Python PBT framework)
Configuration: Minimum 100 examples per test

Property-based tests will focus on the pure transformation functions in `alexa_mapper.py` and the validation logic in `alexa_validator.py`. These are ideal for PBT because:
- They are pure functions with clear input/output behavior
- The input space is large (all possible device states, types, capabilities)
- Universal properties hold across all valid inputs

Each property test references its design document property:
- Tag format: **Feature: alexa-integration, Property {number}: {property_text}**

### Unit Tests (Python — backend)

- Endpoint integration tests with mocked Agent_Core and MQTT_Manager
- Request validation with known valid/invalid signatures
- Timeout handling with mocked delays
- Account linking token resolution
- Error response formatting

### Unit Tests (JavaScript — Lambda)

Library: **Jest**

- Custom Skill handler tests with mocked axios
- Smart Home handler tests with mocked axios
- SSML formatting
- Timeout and error fallback behavior
- Directive routing

### Integration Tests

- End-to-end flow: mock Alexa request → Lambda → Backend → response
- Device discovery with real MQTT_Manager (test environment)
- Account linking flow
