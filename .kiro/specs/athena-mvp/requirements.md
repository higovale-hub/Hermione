# Requirements Document

## Introduction

Athena MVP (Phase 1) is an intelligent conversational agent with voice capabilities, IoT device control, and LLM-powered intent classification. The MVP delivers a working end-to-end system: a user speaks or types in Portuguese (pt-BR) via a Flutter mobile app, the backend processes the input through a LangGraph-based agent, classifies intent, executes IoT commands or generates conversational responses, and returns audio/text. A single ESP32 device is controlled via MQTT. Infrastructure runs locally via Docker Compose with PostgreSQL, Redis, and Mosquitto.

## Glossary

- **Agent_Core**: The LangGraph-based orchestrator that processes user messages, classifies intents, and routes to appropriate handlers
- **Voice_Engine**: The subsystem responsible for speech-to-text (Whisper) and text-to-speech (ElevenLabs) conversions
- **IoT_Manager**: The MQTT client subsystem that manages device communication, state tracking, and command execution
- **Device**: A physical ESP32 microcontroller running firmware that communicates over MQTT
- **MQTT_Broker**: The Mosquitto message broker mediating communication between backend and devices
- **Mobile_App**: The Flutter-based mobile application providing text and voice chat interfaces
- **Conversation_Session**: A contextual grouping of messages between user and Athena, tracked in Redis
- **Intent**: The classified purpose of a user message (iot_command, conversation, search, automation)
- **STT**: Speech-to-Text conversion using OpenAI Whisper API
- **TTS**: Text-to-Speech conversion using ElevenLabs API
- **WebSocket**: A persistent bidirectional connection for real-time voice and text communication

## Requirements

### Requirement 1: Conversational Agent Core

**User Story:** As a user, I want to send messages to Athena and receive intelligent, contextual responses, so that I can have natural conversations and issue commands in Portuguese.

#### Acceptance Criteria

1. WHEN a text message is received, THE Agent_Core SHALL classify the intent into one of: iot_command, conversation, search, or automation
2. WHEN the intent is classified as conversation, THE Agent_Core SHALL generate a response using the configured LLM with Athena's personality (feminine, pt-BR, friendly)
3. WHEN the intent is classified as iot_command, THE Agent_Core SHALL extract the target device and action from the message and delegate to the IoT_Manager
4. WHILE a Conversation_Session is active, THE Agent_Core SHALL maintain context by storing recent messages in Redis
5. WHEN a new conversation starts, THE Agent_Core SHALL create a Conversation_Session and persist the session identifier
6. WHEN a conversation message is processed, THE Agent_Core SHALL store the message pair (user + assistant) in PostgreSQL for history
7. THE Agent_Core SHALL respond in Portuguese (pt-BR) for all interactions

### Requirement 2: Voice Engine (STT + TTS)

**User Story:** As a user, I want to speak to Athena and hear voice responses, so that I can interact hands-free using natural speech in Portuguese.

#### Acceptance Criteria

1. WHEN an audio file is received, THE Voice_Engine SHALL transcribe it to text using the OpenAI Whisper API with language set to Portuguese
2. WHEN a text response is ready, THE Voice_Engine SHALL synthesize audio using the ElevenLabs API with a feminine voice profile
3. WHEN audio is received via WebSocket, THE Voice_Engine SHALL stream the transcription result back to the client
4. WHEN synthesized audio is generated, THE Voice_Engine SHALL return the audio bytes in a streamable format (mp3 or pcm)
5. IF the Whisper API returns an error, THEN THE Voice_Engine SHALL return a descriptive error message to the caller
6. IF the ElevenLabs API returns an error, THEN THE Voice_Engine SHALL return a descriptive error message and fall back to text-only response

### Requirement 3: IoT Device Control

**User Story:** As a user, I want to control my ESP32 device by speaking or typing commands, so that I can manage smart home devices through Athena.

#### Acceptance Criteria

1. WHEN a device command is received, THE IoT_Manager SHALL publish the command to the MQTT topic `athena/devices/{device_id}/command`
2. WHEN a device publishes its state to `athena/devices/{device_id}/state`, THE IoT_Manager SHALL update the in-memory device registry
3. WHEN a device publishes sensor data to `athena/devices/{device_id}/sensors`, THE IoT_Manager SHALL store the sensor reading with a timestamp
4. WHEN a device publishes a discovery message to `athena/devices/discovery`, THE IoT_Manager SHALL register the device in the device registry with its capabilities
5. THE IoT_Manager SHALL support the following command actions: turn_on, turn_off, set_brightness, and status
6. IF a command targets a device that is not registered, THEN THE IoT_Manager SHALL return an error indicating the device is unknown
7. IF a command targets a device that is offline, THEN THE IoT_Manager SHALL return an error indicating the device is unreachable

### Requirement 4: REST API and WebSocket Interface

**User Story:** As a mobile app developer, I want well-defined API endpoints for conversation, voice, and device control, so that the Flutter app can communicate with the backend.

#### Acceptance Criteria

1. THE API SHALL expose a POST `/api/v1/conversation/message` endpoint that accepts a text message and returns the agent response
2. THE API SHALL expose a WebSocket `/api/v1/conversation/ws` endpoint for real-time bidirectional text communication
3. THE API SHALL expose a POST `/api/v1/voice/transcribe` endpoint that accepts an audio file and returns transcribed text
4. THE API SHALL expose a POST `/api/v1/voice/synthesize` endpoint that accepts text and returns synthesized audio
5. THE API SHALL expose a GET `/api/v1/devices/` endpoint that returns all registered devices with their current state
6. THE API SHALL expose a POST `/api/v1/devices/command` endpoint that sends a command to a specific device
7. THE API SHALL expose a GET `/api/v1/devices/{device_id}` endpoint that returns the state of a specific device
8. WHEN a request lacks a valid JWT token, THE API SHALL return HTTP 401 Unauthorized
9. THE API SHALL expose a POST `/api/v1/auth/login` endpoint that authenticates a user and returns a JWT token
10. THE API SHALL expose a GET `/health` endpoint that returns service status without requiring authentication

### Requirement 5: Database Layer

**User Story:** As a system operator, I want persistent data storage for users, conversations, and devices, so that the system maintains state across restarts.

#### Acceptance Criteria

1. THE Database_Layer SHALL store User records with fields: id, email, hashed_password, name, created_at
2. THE Database_Layer SHALL store Conversation records with fields: id, user_id, title, created_at, updated_at
3. THE Database_Layer SHALL store Message records with fields: id, conversation_id, role (user/assistant), content, timestamp
4. THE Database_Layer SHALL store Device records with fields: id, device_id, name, type, capabilities, status, last_seen
5. WHEN a new database schema is required, THE Database_Layer SHALL use Alembic migrations to apply changes
6. WHEN a Message is stored, THE Database_Layer SHALL associate it with both a Conversation and a User

### Requirement 6: Flutter Mobile App

**User Story:** As an end user, I want a mobile app where I can chat with Athena via text or voice and control my devices, so that I have a portable interface to the system.

#### Acceptance Criteria

1. WHEN the app starts, THE Mobile_App SHALL display a login screen requiring email and password
2. WHEN the user authenticates successfully, THE Mobile_App SHALL navigate to the chat interface
3. WHEN the user types a message and presses send, THE Mobile_App SHALL send the message to the backend and display the response
4. WHEN the user presses the microphone button, THE Mobile_App SHALL record audio and send it to the voice transcription endpoint
5. WHEN a voice response is received from the backend, THE Mobile_App SHALL play the audio through the device speaker
6. WHEN the user navigates to the devices tab, THE Mobile_App SHALL display a list of registered devices with their current status
7. WHEN the user taps a device action button, THE Mobile_App SHALL send the command to the backend device endpoint
8. WHILE a WebSocket connection is active, THE Mobile_App SHALL display incoming messages in real-time

### Requirement 7: Infrastructure and IoT Firmware

**User Story:** As a developer, I want a containerized local environment and working ESP32 firmware, so that all system components can run and communicate together.

#### Acceptance Criteria

1. THE Docker_Compose configuration SHALL start PostgreSQL, Redis, Mosquitto, and the backend service together
2. WHEN the backend starts, THE backend service SHALL connect to PostgreSQL, Redis, and the MQTT_Broker
3. THE ESP32_Firmware SHALL connect to WiFi and the MQTT_Broker on boot
4. WHEN the ESP32 boots, THE ESP32_Firmware SHALL publish a discovery message with device capabilities
5. WHEN the ESP32 receives a command on its command topic, THE ESP32_Firmware SHALL execute the action (LED on/off, brightness)
6. WHILE the ESP32 is online, THE ESP32_Firmware SHALL publish temperature sensor readings every 30 seconds to its sensors topic
7. IF the ESP32 loses MQTT connection, THEN THE ESP32_Firmware SHALL attempt reconnection with exponential backoff
