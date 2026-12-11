# Implementation Plan: Alexa Integration

## Overview

This plan implements the Hermione ↔ Alexa integration in two phases: Custom Skill (conversational) and Smart Home Skill (device control). The backend work is in Python (FastAPI) and the Lambda functions are in Node.js. Tasks build incrementally — configuration first, then core backend logic, then Lambda functions, then wiring and testing.

## Tasks

- [ ] 1. Backend configuration and project setup
  - [ ] 1.1 Add Alexa settings to backend config
    - Add `alexa_skill_id`, `alexa_client_id`, `alexa_client_secret` fields to `Settings` class in `backend/app/config.py`
    - All fields should have empty string defaults and load from environment variables
    - _Requirements: 9.1, 9.2, 9.3_

  - [ ] 1.2 Create Alexa request/response data models
    - Create `backend/app/api/schemas/alexa.py` with Pydantic models:
      - `AlexaConversationRequest` (type, user_id, message, session_id, locale, person_name, access_token)
      - `AlexaConversationResponse` (response_text, should_end_session, reprompt, card)
      - `AlexaSmartHomeControlRequest` (device_id, action, params, directive_type)
      - `AlexaSmartHomeControlResponse` (success, endpoint_id, payload)
      - `AlexaSmartHomeStateRequest` (device_id, access_token)
      - `AlexaDiscoveryResponse` (endpoints)
    - _Requirements: 1.1, 1.2, 6.1, 7.1_

  - [ ] 1.3 Create Alexa token resolver module
    - Create `backend/app/core/alexa_auth.py`
    - Implement `resolve_alexa_token(access_token: str) -> str | None` that decodes JWT token and returns user_id
    - Return None for invalid or expired tokens
    - Use existing `jwt_secret` and `jwt_algorithm` from settings
    - _Requirements: 10.1, 10.2_

- [ ] 2. Backend: Alexa device mapper (pure functions)
  - [ ] 2.1 Implement device-to-endpoint mapper
    - Create `backend/app/core/alexa_mapper.py`
    - Implement `map_device_to_endpoint(device: DeviceInfo) -> dict` — converts DeviceInfo to Alexa endpoint format
    - Implement `map_device_type_to_category(device_type: str) -> str` — maps device type to Alexa displayCategory
    - Implement `map_capabilities_to_interfaces(capabilities: list[str]) -> list[dict]` — maps to Alexa interfaces
    - Include all mappings from the design document (light→LIGHT, switch→SWITCH, etc.)
    - _Requirements: 5.2, 5.3, 5.4_

  - [ ] 2.2 Implement state report formatter
    - In `backend/app/core/alexa_mapper.py`, add:
    - `format_state_report(device: DeviceInfo) -> dict` — full Alexa ReportState format
    - `format_power_state(state: dict) -> str` — returns "ON" or "OFF"
    - `format_brightness(state: dict) -> int` — returns integer 0-100, clamped
    - _Requirements: 7.1, 7.2, 7.3_

  - [ ]* 2.3 Write property tests for device mapper
    - **Property 5: Device-to-endpoint mapping correctness**
    - **Validates: Requirements 5.2, 5.3**
    - Use Hypothesis to generate random DeviceInfo with known device_types and capabilities
    - Verify correct displayCategory and Alexa interface mapping

  - [ ]* 2.4 Write property tests for discovery completeness
    - **Property 4: Discovery response completeness**
    - **Validates: Requirements 5.1, 5.4**
    - Use Hypothesis to generate random lists of DeviceInfo
    - Verify each produces an endpoint with all required fields (endpointId, friendlyName, description, manufacturerName, displayCategories, capabilities)

  - [ ]* 2.5 Write property tests for state report formatting
    - **Property 9: State report formatting**
    - **Validates: Requirements 7.1, 7.2, 7.3**
    - Use Hypothesis to generate random device states with power on/off and brightness 0-100
    - Verify powerState is exactly "ON" or "OFF" and brightness is integer in [0, 100]

- [ ] 3. Backend: Request validation
  - [ ] 3.1 Implement Alexa request validator
    - Create `backend/app/core/alexa_validator.py`
    - Implement `verify_skill_id(request_body: dict, expected_skill_id: str) -> bool`
    - Implement `validate_alexa_request(body: bytes, headers: dict, skill_id: str) -> bool` — verifies signature chain and timestamp tolerance (150s)
    - Use `ask-sdk-webservice-support` pattern or manual cert validation via `cryptography` library
    - _Requirements: 2.1, 2.2, 2.3, 2.4_

  - [ ]* 3.2 Write property tests for request validation
    - **Property 2: Request signature validation correctness**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4**
    - Use Hypothesis to generate random skill_ids, verify only configured one passes
    - Generate requests with valid/invalid signatures, verify correct accept/reject behavior

- [ ] 4. Backend: Alexa Gateway router (conversation)
  - [ ] 4.1 Implement conversation endpoint
    - Create `backend/app/api/alexa.py` with FastAPI router
    - Implement `POST /conversation` endpoint:
      - Validate request (signature + skill_id) via middleware or dependency
      - Resolve access_token to user_id via `resolve_alexa_token()`
      - Handle LaunchRequest: return greeting with should_end_session=false
      - Handle IntentRequest: call `Agent_Core.process_message(message, user_id)` with 6.5s timeout
      - Handle SessionEndedRequest: acknowledge and return
      - Always include reprompt for IntentRequest/LaunchRequest
      - On timeout: return fallback response
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 10.1_

  - [ ] 4.2 Register Alexa router in API
    - Import and include alexa router in `backend/app/api/__init__.py`
    - Mount at prefix `/alexa` with tag "alexa"
    - _Requirements: 1.1_

  - [ ]* 4.3 Write property test for conversation response structure
    - **Property 1: Conversation endpoint always returns valid response structure**
    - **Validates: Requirements 1.2, 1.4**
    - Use Hypothesis to generate random non-empty messages
    - Mock Agent_Core, verify response always has non-empty response_text and reprompt, with should_end_session=false

- [ ] 5. Backend: Alexa Gateway router (Smart Home)
  - [ ] 5.1 Implement discovery endpoint
    - In `backend/app/api/alexa.py`, add `POST /smarthome/discovery`
    - Get all devices from MQTT_Manager.list_devices()
    - Map each through `map_device_to_endpoint()`
    - Return `AlexaDiscoveryResponse`
    - _Requirements: 5.1, 5.2, 5.3, 5.4_

  - [ ] 5.2 Implement control endpoint
    - In `backend/app/api/alexa.py`, add `POST /smarthome/control`
    - Accept `AlexaSmartHomeControlRequest`
    - Map directive_type to MQTT action (TurnOn→turn_on, TurnOff→turn_off, SetBrightness→set_brightness)
    - Call `MQTT_Manager.send_device_command(device_id, action, params)`
    - On success: return Alexa-formatted success response
    - On failure: return Alexa-formatted error (ENDPOINT_UNREACHABLE for offline/not found)
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5_

  - [ ] 5.3 Implement state endpoint
    - In `backend/app/api/alexa.py`, add `POST /smarthome/state`
    - Accept `AlexaSmartHomeStateRequest`
    - Get device from MQTT_Manager.get_device_state()
    - If not found: return ENDPOINT_UNREACHABLE error
    - Otherwise: call `format_state_report()` and return
    - _Requirements: 7.1, 7.2, 7.3, 7.4_

  - [ ]* 5.4 Write property test for control command routing
    - **Property 6: Smart Home control routes commands to MQTT**
    - **Validates: Requirements 6.1**
    - Use Hypothesis to generate random valid device_id/action pairs
    - Mock MQTT_Manager, verify send_device_command called with correct args

  - [ ]* 5.5 Write property test for control error mapping
    - **Property 7: Smart Home control error mapping**
    - **Validates: Requirements 6.3**
    - Use Hypothesis to generate random failure scenarios
    - Verify correct Alexa error type in response

  - [ ]* 5.6 Write property test for brightness parameter mapping
    - **Property 8: Brightness directive parameter mapping**
    - **Validates: Requirements 6.5**
    - Use Hypothesis to generate integers 0-100
    - Verify set_brightness action with correct brightness param

- [ ] 6. Checkpoint - Backend tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [ ] 7. Lambda: Custom Skill
  - [ ] 7.1 Restructure alexa-skill directory for two Lambda functions
    - Create `alexa-skill/custom-skill/` directory
    - Create `alexa-skill/smart-home/` directory
    - Move/refactor existing `alexa-skill/index.js` to `alexa-skill/custom-skill/index.js`
    - Create `alexa-skill/custom-skill/package.json` with ask-sdk-core and axios dependencies
    - _Requirements: 3.1_

  - [ ] 7.2 Implement Custom Skill Lambda handler
    - Rewrite `alexa-skill/custom-skill/index.js` using ASK SDK:
    - `LaunchRequestHandler`: POST to backend with type "LaunchRequest", return SSML
    - `CatchAllIntentHandler`: extract utterance from AMAZON.SearchQuery slot, POST to backend with type "IntentRequest"
    - `SessionEndedRequestHandler`: POST to backend with type "SessionEndedRequest", return empty
    - `HelpIntentHandler`, `CancelAndStopIntentHandler`: standard Alexa built-in handlers in PT-BR
    - `ErrorHandler`: return PT-BR fallback speech
    - Configure axios timeout at 7000ms with fallback on timeout
    - Include person_name from request envelope if available
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 10.3_

  - [ ] 7.3 Create skill manifest and interaction model
    - Create `alexa-skill/custom-skill/skill.json`:
      - Locale: pt-BR
      - Invocation name: "hermione"
      - Category: SMART_HOME or COMMUNICATION
    - Create `alexa-skill/custom-skill/models/pt-BR.json`:
      - Define CatchAllIntent with slot "query" of type AMAZON.SearchQuery
      - Add sample utterances: "{query}", "me diz {query}", "quero saber {query}", etc.
    - _Requirements: 4.1, 4.2, 4.3, 4.4_

  - [ ]* 7.4 Write unit tests for Custom Skill Lambda
    - **Property 3: Custom Skill Lambda response formatting**
    - **Validates: Requirements 3.3, 3.4**
    - Test LaunchRequest handler returns SSML with greeting
    - Test CatchAllIntent handler extracts slot and calls backend
    - Test response formatting: response_text → SSML, shouldEndSession mapping
    - Test timeout produces PT-BR fallback
    - Use Jest with mocked axios

- [ ] 8. Lambda: Smart Home Skill
  - [ ] 8.1 Implement Smart Home Lambda handler
    - Create `alexa-skill/smart-home/index.js`:
    - Plain Lambda handler (no ASK SDK)
    - Route by `directive.header.namespace`:
      - `Alexa.Discovery` → call `/smarthome/discovery`, format as Discover.Response
      - `Alexa.PowerController` → extract endpointId, map TurnOn/TurnOff, call `/smarthome/control`
      - `Alexa.BrightnessController` → extract endpointId + brightness, call `/smarthome/control`
      - `Alexa` (name: "ReportState") → call `/smarthome/state`, format as StateReport
    - Format all responses per Alexa Smart Home API v3 with correct headers (namespace, name, correlationToken)
    - Axios timeout at 5000ms
    - On error: return INTERNAL_ERROR or ENDPOINT_UNREACHABLE
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_

  - [ ] 8.2 Create Smart Home Lambda package.json
    - Create `alexa-skill/smart-home/package.json` with axios dependency only (no ASK SDK needed)
    - _Requirements: 8.1_

  - [ ]* 8.3 Write unit tests for Smart Home Lambda
    - Test Discovery routing and response format
    - Test PowerController TurnOn/TurnOff directive handling
    - Test BrightnessController SetBrightness directive handling
    - Test ReportState directive handling
    - Test error responses on backend failure
    - Use Jest with mocked axios
    - _Requirements: 8.1, 8.2, 8.3, 8.4, 8.5_

- [ ] 9. Token resolution and account linking
  - [ ]* 9.1 Write property test for token resolution
    - **Property 10: Token resolution correctness**
    - **Validates: Requirements 10.1, 10.2**
    - Use Hypothesis to generate random JWT tokens (valid, expired, malformed)
    - Verify valid tokens return correct user_id, invalid/expired return None

- [ ] 10. Final checkpoint - All tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Backend uses Python with Hypothesis for property-based testing
- Lambda functions use Node.js with Jest for unit testing
- The existing `alexa-skill/index.js` placeholder will be replaced by the restructured Lambda code in task 7.1
- Smart Home Lambda uses plain handler (no ASK SDK) as recommended by Amazon for Smart Home skills
- All MQTT interactions use the existing `MQTTManager` — no modifications needed
- All conversation processing uses the existing `Agent_Core.process_message()` — no modifications needed
- Property tests must run minimum 100 iterations each
