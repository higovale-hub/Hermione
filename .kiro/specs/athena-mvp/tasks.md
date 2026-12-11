# Implementation Plan: Athena MVP (Phase 1)

## Overview

This plan implements the Athena MVP end-to-end: database models, authentication, agent core with LangGraph, voice engine, IoT manager with MQTT, REST/WebSocket API, Flutter mobile app, and ESP32 firmware. Each task builds incrementally on previous work, with property-based tests validating core logic.

## Tasks

- [x] 1. Set up database models and migrations
  - [x] 1.1 Create SQLAlchemy models for User, Conversation, Message, and Device
    - Define models in `backend/app/models/` with fields matching the design document ER diagram
    - User: id (UUID), email (unique), hashed_password, name, created_at, updated_at
    - Conversation: id (UUID), user_id (FK), title, created_at, updated_at
    - Message: id (UUID), conversation_id (FK), role (user/assistant), content (text), timestamp
    - Device: id (UUID), device_id (unique), name, type, capabilities (JSON), status, state (JSON), last_seen, created_at
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.6_
  - [x] 1.2 Create async database session and engine configuration
    - Set up SQLAlchemy async engine using `database_url` from settings
    - Create `get_db` dependency for FastAPI injection
    - _Requirements: 5.5_
  - [x] 1.3 Configure Alembic and create initial migration
    - Initialize Alembic with async PostgreSQL support
    - Generate initial migration from models
    - _Requirements: 5.5_
  - [ ]* 1.4 Write unit tests for database models
    - Test model creation, relationships (User → Conversation → Message)
    - Test unique constraints and field validation
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.6_

- [x] 2. Implement JWT authentication
  - [x] 2.1 Create auth service with JWT token creation and verification
    - Implement `AuthService` in `backend/app/core/auth.py`
    - Use `python-jose` for JWT encoding/decoding with HS256
    - Use `passlib` with bcrypt for password hashing
    - Token payload: user_id, email, exp
    - _Requirements: 4.8, 4.9_
  - [x] 2.2 Create auth API endpoints (login, register)
    - POST `/api/v1/auth/login` - authenticate and return JWT
    - POST `/api/v1/auth/register` - create user account
    - Implement FastAPI dependency `get_current_user` that verifies JWT from Authorization header
    - _Requirements: 4.8, 4.9_
  - [ ]* 2.3 Write unit tests for auth service
    - Test token creation contains correct claims
    - Test token verification rejects expired/invalid tokens
    - Test password hashing and verification
    - _Requirements: 4.8, 4.9_

- [x] 3. Implement Agent Core with LangGraph
  - [x] 3.1 Implement intent classification node
    - Use OpenAI chat completion with a system prompt that classifies messages into: iot_command, conversation, search, automation
    - Return structured classification result
    - _Requirements: 1.1_
  - [ ]* 3.2 Write property test for intent classification output validity
    - **Property 1: Intent classification output validity**
    - Generate random message strings, verify output is always in {iot_command, conversation, search, automation}
    - Use mocked LLM responses to test the parsing/validation layer
    - **Validates: Requirements 1.1**
  - [x] 3.3 Implement conversation handler node
    - Use OpenAI chat completion with Athena personality system prompt (feminine, pt-BR, friendly)
    - Include recent messages from Redis context in the prompt
    - _Requirements: 1.2, 1.7_
  - [x] 3.4 Implement IoT command handler node
    - Extract device_id and action from classified intent
    - Delegate to IoT_Manager.send_device_command()
    - Return confirmation or error message in Portuguese
    - _Requirements: 1.3_
  - [ ]* 3.5 Write property test for IoT command extraction
    - **Property 2: IoT command extraction produces valid command structure**
    - Generate messages with device/action variations, verify extracted values are valid
    - **Validates: Requirements 1.3, 3.5**
  - [x] 3.6 Implement context storage node (Redis + PostgreSQL)
    - Store last 10 messages in Redis hash key `session:{user_id}:{conversation_id}`
    - Persist user + assistant message pair to PostgreSQL Message table
    - Set Redis TTL to 3600 seconds
    - _Requirements: 1.4, 1.6_
  - [ ]* 3.7 Write property test for context persistence round-trip
    - **Property 3: Context persistence round-trip**
    - Generate random messages, store in Redis, verify retrieval equals original
    - **Validates: Requirements 1.4**
  - [ ]* 3.8 Write property test for message history persistence
    - **Property 4: Message history persistence**
    - Generate random messages, process them, verify both user and assistant records exist in DB
    - **Validates: Requirements 1.6**
  - [x] 3.9 Wire LangGraph graph (classify → route → handler → store)
    - Build StateGraph with conditional routing based on intent
    - Implement `process_message` as the public entry point that compiles and invokes the graph
    - Handle new conversation creation (generate UUID when conversation_id is None)
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.6_

- [x] 4. Checkpoint - Agent Core
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Implement Voice Engine
  - [x] 5.1 Implement speech_to_text with OpenAI Whisper API
    - Use `openai.AsyncOpenAI` client
    - Send audio bytes to `audio.transcriptions.create` with model="whisper-1", language="pt"
    - Return TranscriptionResult with text and confidence
    - _Requirements: 2.1_
  - [x] 5.2 Implement text_to_speech with ElevenLabs API
    - Use `httpx.AsyncClient` to call ElevenLabs v1/text-to-speech endpoint
    - Configure voice_id from settings, model="eleven_multilingual_v2"
    - Return audio bytes (mp3 format)
    - _Requirements: 2.2, 2.4_
  - [x] 5.3 Implement error handling with fallback behavior
    - Wrap Whisper calls in try/except, return descriptive VoiceError on failure
    - Wrap ElevenLabs calls in try/except, return text-only fallback on failure
    - _Requirements: 2.5, 2.6_
  - [ ]* 5.4 Write property test for voice API error resilience
    - **Property 10: Voice API error resilience**
    - Mock various API error responses (HTTP 429, 500, timeout, connection error)
    - Verify VoiceEngine always returns a descriptive error, never raises unhandled exception
    - **Validates: Requirements 2.5, 2.6**

- [x] 6. Implement IoT Manager (MQTT)
  - [x] 6.1 Implement MQTT connection and subscription logic
    - Use `aiomqtt.Client` for async MQTT operations
    - Subscribe to: `athena/devices/+/state`, `athena/devices/+/sensors`, `athena/devices/discovery`
    - Implement message dispatch loop
    - _Requirements: 3.2, 3.3, 3.4_
  - [x] 6.2 Implement device command publishing
    - Construct topic `athena/devices/{device_id}/command`
    - Validate action is in {turn_on, turn_off, set_brightness, status}
    - Serialize payload as JSON and publish
    - _Requirements: 3.1, 3.5_
  - [ ]* 6.3 Write property test for MQTT topic construction
    - **Property 5: MQTT topic construction**
    - Generate random device_id strings and valid actions
    - Verify published topic matches `athena/devices/{device_id}/command` exactly
    - **Validates: Requirements 3.1**
  - [x] 6.4 Implement device registry with state/discovery handlers
    - In-memory dict[str, DeviceInfo] updated on state messages
    - Register new devices on discovery messages with capabilities
    - Track last_seen timestamp on every message
    - _Requirements: 3.2, 3.4_
  - [ ]* 6.5 Write property test for device state update
    - **Property 6: Device state update on MQTT message**
    - Generate random state payloads, simulate receive, verify registry reflects new state
    - **Validates: Requirements 3.2**
  - [ ]* 6.6 Write property test for device discovery registration
    - **Property 8: Device discovery registration**
    - Generate random discovery payloads, verify device appears in registry with all capabilities
    - **Validates: Requirements 3.4**
  - [x] 6.7 Implement sensor data storage
    - Store sensor readings with timestamp in memory (and optionally DB)
    - Preserve original sensor values unchanged
    - _Requirements: 3.3_
  - [ ]* 6.8 Write property test for sensor data timestamping
    - **Property 7: Sensor data timestamping**
    - Generate random sensor payloads, verify stored reading includes timestamp and preserves values
    - **Validates: Requirements 3.3**
  - [x] 6.9 Implement command validation (unknown/offline devices)
    - Check device registry before publishing command
    - Return error if device_id not in registry or status is "offline"
    - _Requirements: 3.6, 3.7_
  - [ ]* 6.10 Write property test for command validation
    - **Property 9: Command validation rejects unavailable devices**
    - Generate random device_ids not in registry and devices with offline status
    - Verify error result is returned
    - **Validates: Requirements 3.6, 3.7**

- [x] 7. Checkpoint - Voice and IoT
  - Ensure all tests pass, ask the user if questions arise.

- [x] 8. Implement REST API and WebSocket endpoints
  - [x] 8.1 Update conversation endpoints with Agent Core integration
    - POST `/api/v1/conversation/message`: parse request, call agent.process_message, return response
    - Add JWT auth dependency to endpoint
    - Return conversation_id, intent, and response content
    - _Requirements: 4.1, 4.8_
  - [x] 8.2 Implement WebSocket conversation endpoint
    - Accept WebSocket, verify JWT from query param or first message
    - Loop: receive text → process with agent → send response text
    - Handle disconnect gracefully
    - _Requirements: 4.2, 4.8_
  - [x] 8.3 Update voice endpoints with Voice Engine integration
    - POST `/api/v1/voice/transcribe`: receive audio file, call voice.speech_to_text, return text
    - POST `/api/v1/voice/synthesize`: receive text, call voice.text_to_speech, return audio as StreamingResponse
    - Add JWT auth dependency
    - _Requirements: 4.3, 4.4, 4.8_
  - [x] 8.4 Update device endpoints with IoT Manager integration
    - GET `/api/v1/devices/`: call mqtt_manager.list_devices()
    - POST `/api/v1/devices/command`: call mqtt_manager.send_device_command()
    - GET `/api/v1/devices/{device_id}`: call mqtt_manager.get_device_state()
    - Add JWT auth dependency
    - _Requirements: 4.5, 4.6, 4.7, 4.8_
  - [x] 8.5 Implement health check and startup wiring
    - Health endpoint returns status of PostgreSQL, Redis, MQTT connections
    - Wire MQTTManager.connect() on app startup, disconnect on shutdown
    - _Requirements: 4.10, 7.2_
  - [ ]* 8.6 Write integration tests for API endpoints
    - Test all endpoints with valid/invalid JWT
    - Test conversation flow (send message, get response)
    - Test device command flow
    - _Requirements: 4.1-4.10_

- [x] 9. Implement Flutter Mobile App
  - [x] 9.1 Set up Flutter project structure with Riverpod
    - Initialize Flutter project in `app/` directory
    - Add dependencies: riverpod, dio, web_socket_channel, record, audioplayers
    - Create folder structure: lib/providers, lib/screens, lib/models, lib/services
    - _Requirements: 6.1-6.8_
  - [x] 9.2 Implement authentication flow (login screen + token storage)
    - Create LoginScreen with email/password fields
    - Implement AuthService that calls POST /api/v1/auth/login
    - Store JWT in secure storage (flutter_secure_storage)
    - AuthProvider manages login state and auto-navigation
    - _Requirements: 6.1, 6.2_
  - [x] 9.3 Implement chat interface with text messaging
    - Create ChatScreen with message list and text input
    - ChatProvider sends messages via HTTP POST to /api/v1/conversation/message
    - Display messages with role-based styling (user right, assistant left)
    - _Requirements: 6.3_
  - [x] 9.4 Implement WebSocket real-time connection
    - Connect WebSocket to /api/v1/conversation/ws with JWT
    - Display incoming messages in real-time in the chat list
    - Handle reconnection on disconnect
    - _Requirements: 6.8_
  - [x] 9.5 Implement voice recording and playback
    - Microphone button triggers audio recording (record package)
    - Send recorded audio to POST /api/v1/voice/transcribe
    - Display transcribed text as user message
    - Receive and play audio response (audioplayers package)
    - _Requirements: 6.4, 6.5_
  - [x] 9.6 Implement device control panel
    - Create DevicesScreen showing list of devices from GET /api/v1/devices/
    - Display device name, type, and status (online/offline indicator)
    - Action buttons for each device (turn_on, turn_off)
    - Send commands via POST /api/v1/devices/command
    - _Requirements: 6.6, 6.7_

- [x] 10. Checkpoint - API and Mobile App
  - Ensure all tests pass, ask the user if questions arise.

- [x] 11. Implement ESP32 Firmware
  - [x] 11.1 Implement WiFi and MQTT connection with auto-reconnect
    - Configure WiFi credentials and MQTT broker address
    - Connect to MQTT broker on boot with client ID based on device_id
    - Implement reconnection with exponential backoff (1s → 60s max)
    - _Requirements: 7.3, 7.7_
  - [x] 11.2 Implement device discovery and command handling
    - Publish discovery message to `athena/devices/discovery` on boot
    - Subscribe to `athena/devices/{device_id}/command`
    - Parse JSON command payload and execute: LED on/off, set brightness (PWM)
    - Publish state update to `athena/devices/{device_id}/state` after command execution
    - _Requirements: 7.4, 7.5_
  - [x] 11.3 Implement temperature sensor reading and periodic publishing
    - Read temperature from DHT22 or DS18B20 sensor
    - Publish sensor data to `athena/devices/{device_id}/sensors` every 30 seconds
    - Include device_id, temperature, humidity (if available), and timestamp
    - _Requirements: 7.6_

- [x] 12. Docker Compose and integration wiring
  - [x] 12.1 Update Docker Compose for full stack operation
    - Ensure backend, PostgreSQL, Redis, and Mosquitto all start and connect
    - Add Mosquitto configuration file with listener on 1883 and 9001 (WebSocket)
    - Add environment variables for all service connections
    - Verify backend healthcheck passes with all services running
    - _Requirements: 7.1, 7.2_
  - [ ]* 12.2 Write end-to-end integration test
    - Test full flow: send text message → agent processes → response returned
    - Test device command flow with mock MQTT device
    - _Requirements: 4.1, 3.1, 1.1_

- [x] 13. Final checkpoint - Full system integration
  - Ensure all tests pass, ask the user if questions arise.

## Task Dependency Graph

```json
{
  "waves": [
    {
      "wave": 1,
      "tasks": ["1"],
      "description": "Database models and migrations"
    },
    {
      "wave": 2,
      "tasks": ["2"],
      "description": "JWT authentication (depends on User model)"
    },
    {
      "wave": 3,
      "tasks": ["3"],
      "description": "Agent Core with LangGraph (depends on auth + DB)"
    },
    {
      "wave": 4,
      "tasks": ["4"],
      "description": "Checkpoint - Agent Core verification"
    },
    {
      "wave": 5,
      "tasks": ["5", "6"],
      "description": "Voice Engine and IoT Manager (parallel, depend on Agent Core)"
    },
    {
      "wave": 6,
      "tasks": ["7"],
      "description": "Checkpoint - Voice and IoT verification"
    },
    {
      "wave": 7,
      "tasks": ["8"],
      "description": "REST API and WebSocket (depends on all core modules)"
    },
    {
      "wave": 8,
      "tasks": ["9"],
      "description": "Flutter Mobile App (depends on API)"
    },
    {
      "wave": 9,
      "tasks": ["10"],
      "description": "Checkpoint - API and Mobile App verification"
    },
    {
      "wave": 10,
      "tasks": ["11", "12"],
      "description": "ESP32 Firmware and Docker Compose (parallel)"
    },
    {
      "wave": 11,
      "tasks": ["13"],
      "description": "Final checkpoint - Full system integration"
    }
  ]
}
```

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP delivery
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation after major component completions
- Property tests use the `hypothesis` library (Python) with minimum 100 iterations
- Unit tests use `pytest` with `pytest-asyncio` for async code
- Flutter tests use `flutter_test` with widget testing
- ESP32 firmware uses PlatformIO with Arduino framework
