# Requirements Document

## Introduction

This document specifies the requirements for integrating the Hermione virtual assistant with Amazon Alexa. The integration covers two phases: a Custom Skill for conversational interaction ("Alexa, fala com a Hermione") and a Smart Home Skill for direct device control ("Alexa, liga a luz"). The backend receives requests from AWS Lambda functions and processes them through the existing Agent Core and MQTT infrastructure.

## Glossary

- **Hermione_Backend**: The FastAPI application serving the Hermione API at `/api/v1/`
- **Custom_Skill_Lambda**: The AWS Lambda function (Node.js) that handles Alexa Custom Skill requests and forwards them to the Hermione Backend
- **Smart_Home_Lambda**: The AWS Lambda function (Node.js) that handles Alexa Smart Home directives and forwards them to the Hermione Backend
- **Alexa_Gateway**: The FastAPI router at `/api/v1/alexa/` that receives and processes requests from both Lambda functions
- **Agent_Core**: The LangGraph-based conversation processing pipeline (identify_person → classify → route → handle → store)
- **MQTT_Manager**: The existing component that manages MQTT connections and device commands
- **Endpoint**: An Alexa Smart Home device representation with capabilities and display categories
- **Directive**: An Alexa Smart Home command instruction (e.g., TurnOn, SetBrightness)
- **Session**: A multi-turn conversation session between user and Hermione via Alexa Custom Skill
- **Account_Linking**: The OAuth2 process that maps an Alexa user to a Hermione user account
- **SSML**: Speech Synthesis Markup Language used to format Alexa speech output
- **CatchAllIntent**: A custom intent with a single open-ended slot that captures any user utterance

## Requirements

### Requirement 1: Custom Skill Conversation Endpoint

**User Story:** As a user, I want to talk to Hermione through my Alexa device, so that I can access Hermione's intelligence from any room with an Echo.

#### Acceptance Criteria

1. WHEN the Alexa_Gateway receives a POST request at `/api/v1/alexa/conversation` with type "LaunchRequest", THE Alexa_Gateway SHALL return a greeting response_text and set should_end_session to false
2. WHEN the Alexa_Gateway receives a POST request at `/api/v1/alexa/conversation` with type "IntentRequest" and a non-empty message, THE Alexa_Gateway SHALL process the message through the Agent_Core and return the agent response as response_text
3. WHEN the Alexa_Gateway receives a POST request at `/api/v1/alexa/conversation` with type "SessionEndedRequest", THE Alexa_Gateway SHALL acknowledge the session end and perform cleanup
4. WHEN the Agent_Core processes a message from Alexa, THE Alexa_Gateway SHALL include a reprompt field in the response to keep the session open
5. IF the Agent_Core takes longer than 7 seconds to respond, THEN THE Alexa_Gateway SHALL return a timeout fallback response within the 8-second Alexa limit

### Requirement 2: Custom Skill Request Validation

**User Story:** As a developer, I want to validate that incoming Alexa requests are authentic, so that the API is protected from unauthorized callers.

#### Acceptance Criteria

1. WHEN the Alexa_Gateway receives a request, THE Alexa_Gateway SHALL validate the request signature against Amazon's certificate chain
2. WHEN the Alexa_Gateway receives a request with an invalid signature, THE Alexa_Gateway SHALL reject the request with HTTP 403 status
3. WHEN the Alexa_Gateway receives a request, THE Alexa_Gateway SHALL verify the skill_id matches the configured alexa_skill_id
4. IF the skill_id in the request does not match the configured alexa_skill_id, THEN THE Alexa_Gateway SHALL reject the request with HTTP 403 status

### Requirement 3: Custom Skill Lambda Function

**User Story:** As a developer, I want a Lambda function that bridges Alexa Custom Skill requests to the Hermione backend, so that Alexa can route conversations to Hermione.

#### Acceptance Criteria

1. WHEN Alexa sends a LaunchRequest to the Custom_Skill_Lambda, THE Custom_Skill_Lambda SHALL forward the request to `/api/v1/alexa/conversation` with type "LaunchRequest" and return the response as SSML speech
2. WHEN Alexa sends an IntentRequest with CatchAllIntent, THE Custom_Skill_Lambda SHALL extract the user utterance from the slot value and forward it to `/api/v1/alexa/conversation` with type "IntentRequest"
3. WHEN the Custom_Skill_Lambda receives a response from the Hermione_Backend, THE Custom_Skill_Lambda SHALL format the response_text as SSML and set shouldEndSession based on the should_end_session field
4. WHEN the Custom_Skill_Lambda receives a reprompt from the Hermione_Backend, THE Custom_Skill_Lambda SHALL include the reprompt as SSML in the Alexa response
5. IF the Custom_Skill_Lambda fails to reach the Hermione_Backend within 7 seconds, THEN THE Custom_Skill_Lambda SHALL return a fallback speech response in PT-BR
6. WHEN Alexa sends a SessionEndedRequest, THE Custom_Skill_Lambda SHALL forward it to the backend and return an empty response

### Requirement 4: Alexa Skill Configuration

**User Story:** As a developer, I want the Alexa skill properly configured for PT-BR with the invocation name "hermione", so that Brazilian users can invoke the skill naturally.

#### Acceptance Criteria

1. THE Custom_Skill_Lambda SHALL be configured with the invocation name "hermione" in PT-BR locale
2. THE Custom_Skill_Lambda SHALL define a CatchAllIntent with a single slot of type AMAZON.SearchQuery to capture free-form user input
3. THE Custom_Skill_Lambda SHALL include a skill manifest (skill.json) with PT-BR as the primary locale
4. THE Custom_Skill_Lambda SHALL include an interaction model (pt-BR.json) with sample utterances for the CatchAllIntent

### Requirement 5: Smart Home Device Discovery

**User Story:** As a user, I want my Hermione IoT devices to appear in the Alexa app, so that I can control them with native Alexa voice commands.

#### Acceptance Criteria

1. WHEN the Alexa_Gateway receives a POST request at `/api/v1/alexa/smarthome/discovery`, THE Alexa_Gateway SHALL return all registered devices formatted as Alexa Smart Home endpoints
2. WHEN formatting a device as an Alexa endpoint, THE Alexa_Gateway SHALL map the device type to the appropriate Alexa displayCategory
3. WHEN formatting a device as an Alexa endpoint, THE Alexa_Gateway SHALL map device capabilities to Alexa interface capabilities (PowerController, BrightnessController, TemperatureSensor)
4. THE Alexa_Gateway SHALL include the device friendly name, description, and manufacturer information in each endpoint

### Requirement 6: Smart Home Device Control

**User Story:** As a user, I want to control my IoT devices through Alexa using natural commands like "Alexa, liga a luz", so that I can operate devices without invoking the custom skill.

#### Acceptance Criteria

1. WHEN the Alexa_Gateway receives a POST request at `/api/v1/alexa/smarthome/control` with a valid device_id and action, THE Alexa_Gateway SHALL execute the command via MQTT_Manager.send_device_command()
2. WHEN the MQTT_Manager successfully sends a device command, THE Alexa_Gateway SHALL return a success response formatted according to the Alexa Smart Home API specification
3. IF the MQTT_Manager reports a command failure (device offline or not found), THEN THE Alexa_Gateway SHALL return an Alexa-formatted error response with the appropriate error type
4. WHEN the Alexa_Gateway receives a TurnOn or TurnOff directive, THE Alexa_Gateway SHALL map it to the "turn_on" or "turn_off" action for MQTT_Manager
5. WHEN the Alexa_Gateway receives a SetBrightness directive with a brightness value, THE Alexa_Gateway SHALL map it to the "set_brightness" action with the brightness parameter for MQTT_Manager

### Requirement 7: Smart Home State Reporting

**User Story:** As a user, I want Alexa to show the current state of my devices accurately, so that I can ask "Alexa, is the living room light on?" and get a correct answer.

#### Acceptance Criteria

1. WHEN the Alexa_Gateway receives a POST request at `/api/v1/alexa/smarthome/state` with a device_id, THE Alexa_Gateway SHALL return the current device state from MQTT_Manager formatted in Alexa ReportState format
2. WHEN reporting power state, THE Alexa_Gateway SHALL return powerState as "ON" or "OFF" based on the device state
3. WHEN reporting brightness, THE Alexa_Gateway SHALL return the brightness value as an integer between 0 and 100
4. IF the requested device is not found in MQTT_Manager, THEN THE Alexa_Gateway SHALL return an Alexa-formatted ENDPOINT_UNREACHABLE error

### Requirement 8: Smart Home Lambda Function

**User Story:** As a developer, I want a Lambda function that translates Alexa Smart Home directives into Hermione backend API calls, so that native Alexa device commands reach the Hermione IoT system.

#### Acceptance Criteria

1. WHEN the Smart_Home_Lambda receives an Alexa.Discovery directive, THE Smart_Home_Lambda SHALL call `/api/v1/alexa/smarthome/discovery` and format the response as a Discover.Response event
2. WHEN the Smart_Home_Lambda receives an Alexa.PowerController directive (TurnOn/TurnOff), THE Smart_Home_Lambda SHALL call `/api/v1/alexa/smarthome/control` with the mapped device_id and action
3. WHEN the Smart_Home_Lambda receives an Alexa.BrightnessController directive (SetBrightness), THE Smart_Home_Lambda SHALL call `/api/v1/alexa/smarthome/control` with device_id, action "set_brightness", and brightness params
4. WHEN the Smart_Home_Lambda receives a ReportState directive, THE Smart_Home_Lambda SHALL call `/api/v1/alexa/smarthome/state` and format the response as a StateReport event
5. IF the Smart_Home_Lambda fails to reach the Hermione_Backend, THEN THE Smart_Home_Lambda SHALL return an Alexa-formatted INTERNAL_ERROR response

### Requirement 9: Backend Configuration for Alexa

**User Story:** As a developer, I want Alexa-specific configuration parameters in the backend settings, so that deployment is configurable without code changes.

#### Acceptance Criteria

1. THE Hermione_Backend SHALL include an `alexa_skill_id` setting for validating incoming Custom Skill requests
2. THE Hermione_Backend SHALL include `alexa_client_id` and `alexa_client_secret` settings for Alexa account linking
3. THE Hermione_Backend SHALL load Alexa configuration from environment variables following the existing .env pattern

### Requirement 10: Account Linking and User Identification

**User Story:** As a user, I want my Alexa account linked to my Hermione account, so that Hermione recognizes me and maintains my conversation history across devices.

#### Acceptance Criteria

1. WHEN the Alexa_Gateway receives a request with an access token from Account_Linking, THE Alexa_Gateway SHALL resolve the token to a Hermione user_id
2. IF the access token is invalid or expired, THEN THE Alexa_Gateway SHALL return an Alexa-formatted INVALID_AUTHORIZATION_CREDENTIAL error
3. WHEN the Custom_Skill_Lambda receives a request with person profile information, THE Custom_Skill_Lambda SHALL include the person_name in the payload to the Hermione_Backend
