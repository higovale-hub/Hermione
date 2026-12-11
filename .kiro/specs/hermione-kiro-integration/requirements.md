# Requirements Document

## Introduction

This document specifies the requirements for integrating the Hermione conversational AI agent with the Kiro IDE workspace. The integration enables Hermione to detect development-related requests from users (via chat or voice), generate structured spec files following the Kiro format, and write them to the `.kiro/specs/` directory. When the user opens Kiro IDE, the specs are ready to execute, bridging the gap between natural language development requests and actionable spec-driven implementation.

## Glossary

- **Hermione_Backend**: The FastAPI application serving the Hermione API at `/api/v1/`
- **Agent_Core**: The LangGraph-based conversation processing pipeline (identify_person → classify → route → handle → store)
- **Intent_Classifier**: The LLM-powered node that classifies user messages into intent categories (iot_command, conversation, search, automation, dev_task)
- **Dev_Task_Handler**: The new LangGraph node that processes dev_task intents, generates Kiro-compatible spec files, and writes them to the workspace
- **Spec_Generator**: The component within Dev_Task_Handler that uses an LLM to produce structured requirements.md, design.md, and tasks.md content
- **Workspace_Writer**: The component responsible for writing generated spec files to the `.kiro/specs/{feature-name}/` directory structure
- **Kiro_Spec**: A set of markdown files (requirements.md, design.md, tasks.md) following the Kiro IDE format that describe a feature for implementation
- **Feature_Name**: A kebab-case identifier derived from the user's development request, used as the directory name under `.kiro/specs/`

## Requirements

### Requirement 1: Dev Task Intent Classification

**User Story:** As a user, I want Hermione to recognize when I'm asking for a development task, so that my coding requests are handled differently from general conversation.

#### Acceptance Criteria

1. WHEN a user sends a message containing a software creation verb (criar, adicionar, implementar, refatorar, corrigir bug, desenvolver, construir, configurar endpoint, criar rota, criar API) combined with a software artifact noun (endpoint, API, rota, serviço, componente, módulo, classe, função, autenticação, middleware, banco de dados, migration), THE Intent_Classifier SHALL classify the message with intent "dev_task"
2. THE Intent_Classifier SHALL include "dev_task" in the set of valid intents alongside iot_command, conversation, search, and automation
3. WHEN the Intent_Classifier receives a message that contains at least one explicit software creation verb (criar, adicionar, implementar, refatorar, corrigir bug, desenvolver, construir) but lacks a clear software artifact noun, THE Intent_Classifier SHALL classify the message as "dev_task" rather than "conversation"
4. WHEN the user sends a message that asks about programming concepts using interrogative patterns (e.g., "o que é", "como funciona", "qual a diferença entre", "explica") without any software creation verb, THE Intent_Classifier SHALL classify the message as "conversation" rather than "dev_task"
5. IF the Intent_Classifier fails to classify a message due to an LLM error or timeout exceeding 5 seconds, THEN THE Intent_Classifier SHALL default the classification to "conversation"
6. WHEN a message contains both an IoT device keyword (luz, lâmpada, ventilador, dispositivo) with an IoT action verb (ligar, desligar, acender, apagar) AND a software creation verb, THE Intent_Classifier SHALL classify the message as "iot_command" taking precedence over "dev_task"
7. WHEN operating in mock mode without an LLM API key, THE Intent_Classifier SHALL classify messages as "dev_task" using keyword matching against the defined software creation verbs list

### Requirement 2: Feature Name Generation

**User Story:** As a user, I want Hermione to derive a meaningful feature name from my request, so that the spec directory is organized and identifiable.

#### Acceptance Criteria

1. WHEN a message is classified as "dev_task", THE Dev_Task_Handler SHALL generate a kebab-case Feature_Name from the user's request (e.g., "Cria um endpoint de notificações" → "notification-endpoint")
2. THE Dev_Task_Handler SHALL generate Feature_Name values using only lowercase ASCII letters, digits, and hyphens, with no leading hyphens, no trailing hyphens, and no consecutive hyphens
3. THE Dev_Task_Handler SHALL generate Feature_Name values with a minimum length of 3 characters and a maximum length of 50 characters
4. IF a directory with the generated Feature_Name already exists under `.kiro/specs/`, THEN THE Dev_Task_Handler SHALL append a numeric suffix starting at "-2" and incrementing by 1 until a unique name is found (e.g., "notification-endpoint-2", "notification-endpoint-3")
5. IF appending a numeric suffix would cause the Feature_Name to exceed 50 characters, THEN THE Dev_Task_Handler SHALL truncate the base name at a hyphen boundary before appending the suffix so that the total length does not exceed 50 characters

### Requirement 3: Spec File Generation

**User Story:** As a user, I want Hermione to generate complete Kiro-compatible spec files from my development request, so that I can start implementing immediately when I open the IDE.

#### Acceptance Criteria

1. WHEN the Dev_Task_Handler processes a dev_task intent, THE Spec_Generator SHALL produce a requirements.md file containing an Introduction section, a Glossary section, and at least one Requirement with a user story and 1 to 15 acceptance criteria written in EARS pattern format
2. WHEN the Dev_Task_Handler processes a dev_task intent, THE Spec_Generator SHALL produce a design.md file containing at minimum an implementation approach section, a component descriptions section listing each involved system module, and a data flow section describing data movement between components
3. WHEN the Dev_Task_Handler processes a dev_task intent, THE Spec_Generator SHALL produce a tasks.md file containing an ordered list of 2 to 30 implementation tasks, each prefixed with a markdown checkbox (`- [ ]`)
4. THE Spec_Generator SHALL write all spec content in the same language as the user's original request, as determined by the language of the input message text
5. WHEN the dev_task involves functionality that interacts with or extends Agent_Core, Hermione_Backend, or MQTT_Manager, THE Spec_Generator SHALL reference those components by their glossary-defined names and describe integration points with them
6. IF the LLM fails to generate spec content due to timeout, API error, or malformed output, THEN THE Spec_Generator SHALL return an error message in Portuguese to the user indicating that spec generation failed and the reason, without crashing the Agent_Core
7. IF the Spec_Generator produces output that does not contain the required sections for any of the three files, THEN THE Spec_Generator SHALL retry generation once, and if the second attempt also fails validation, return an error message in Portuguese indicating incomplete generation

### Requirement 4: Workspace File Writing

**User Story:** As a user, I want the generated spec files written to the correct directory in my workspace, so that Kiro IDE can discover and execute them automatically.

#### Acceptance Criteria

1. WHEN the Spec_Generator produces spec content, THE Workspace_Writer SHALL create the directory `.kiro/specs/{Feature_Name}/` if it does not exist, creating any necessary parent directories
2. WHEN the Spec_Generator produces spec content, THE Workspace_Writer SHALL write requirements.md, design.md, and tasks.md to the `.kiro/specs/{Feature_Name}/` directory with UTF-8 encoding
3. WHEN the Workspace_Writer successfully writes all spec files, THE Workspace_Writer SHALL create a `.config.kiro` file in the same directory containing JSON metadata with keys: specType, workflowType, featureName, and createdAt
4. IF the Workspace_Writer encounters a file system error (permission denied, disk full, path too long), THEN THE Workspace_Writer SHALL return a descriptive error message in Portuguese to the user without crashing the Agent_Core
5. THE Workspace_Writer SHALL write all three spec files atomically — if any file write fails, previously written files for that spec SHALL be cleaned up

### Requirement 5: LangGraph Integration

**User Story:** As a developer, I want the dev_task handler integrated into the existing LangGraph pipeline, so that it follows the same architecture as other intent handlers.

#### Acceptance Criteria

1. THE Agent_Core SHALL include "dev_task" in the set of valid intents recognized by the intent classification node, enabling messages to be classified with this intent
2. THE Agent_Core SHALL route messages classified as "dev_task" to the Dev_Task_Handler node in the LangGraph state graph via the route_by_intent function
3. WHEN the Dev_Task_Handler completes processing, THE Agent_Core SHALL pass the state to the store node for context persistence, following the same edge pattern as conversation and iot_command handlers (handler → store → END)
4. THE Dev_Task_Handler SHALL update AgentState["response"] with a Portuguese confirmation message that includes the Feature_Name of the created spec
5. THE Dev_Task_Handler SHALL store the generated Feature_Name as a string value in AgentState["context"]["last_spec_created"] for reference in subsequent messages
6. IF the Dev_Task_Handler encounters an error during processing, THEN THE Agent_Core SHALL set AgentState["response"] to a Portuguese error message indicating the spec creation failed, and SHALL still pass the state to the store node

### Requirement 6: User Confirmation Response

**User Story:** As a user, I want Hermione to confirm what was created and where, so that I know the spec is ready when I open Kiro.

#### Acceptance Criteria

1. WHEN the Workspace_Writer successfully writes all spec files, THE Dev_Task_Handler SHALL respond with a message containing the Feature_Name and the relative file path where the spec was created
2. WHEN the Workspace_Writer successfully writes all spec files, THE Dev_Task_Handler SHALL include in the response a summary listing the total number of requirements generated and the title of each requirement
3. IF the user asks a follow-up question about the generated spec within the same conversation, THEN THE Dev_Task_Handler SHALL respond with information derived from the previously generated spec without requiring the user to re-state the Feature_Name or file path
4. IF the Workspace_Writer fails to write one or more spec files, THEN THE Dev_Task_Handler SHALL respond with an error message indicating which files could not be written and the Feature_Name of the affected spec

### Requirement 7: Configuration for Workspace Path

**User Story:** As a developer, I want the workspace path to be configurable, so that the spec generation works regardless of where the project is mounted.

#### Acceptance Criteria

1. THE Hermione_Backend SHALL include a `KIRO_WORKSPACE_PATH` environment variable setting that defines the absolute root path for writing spec files, loaded from the .env file following the existing environment variable pattern
2. IF `KIRO_WORKSPACE_PATH` is not set or is empty, THEN THE Workspace_Writer SHALL default to the current working directory of the Hermione_Backend process
3. IF `KIRO_WORKSPACE_PATH` is set to a relative path, THEN THE Workspace_Writer SHALL resolve it relative to the current working directory of the Hermione_Backend process
4. WHEN the Hermione_Backend starts, THE Workspace_Writer SHALL validate that the resolved workspace path exists and is writable
5. IF the workspace path validation fails at startup, THEN THE Workspace_Writer SHALL log a warning message indicating the path and failure reason, and SHALL fall back to the current working directory of the Hermione_Backend process
