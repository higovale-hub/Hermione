# Implementation Plan: Hermione-Kiro Integration

## Overview

This plan implements the integration between the Hermione conversational AI agent and the Kiro IDE workspace. The implementation follows an incremental approach: first extending the configuration and adding the new module skeleton, then implementing each component (intent classification, feature naming, spec generation, file writing), wiring everything into the LangGraph pipeline, and finally adding tests.

## Tasks

- [x] 1. Configuration and module setup
  - [x] 1.1 Add KIRO_WORKSPACE_PATH to configuration
    - Add `kiro_workspace_path: str = ""` field to the `Settings` class in `backend/app/config.py`
    - Add `KIRO_WORKSPACE_PATH=` entry to `backend/.env.example`
    - _Requirements: 7.1, 7.2_

  - [x] 1.2 Create dev_task module with error types and data models
    - Create `backend/app/core/dev_task.py`
    - Define `DevTaskError`, `FeatureNameError`, `SpecGenerationError`, `WorkspaceWriteError` exception classes
    - Define `GeneratedSpecs` dataclass with fields: `requirements_md`, `design_md`, `tasks_md`, `requirement_titles`, `requirement_count`
    - Define `WriteResult` dataclass with fields: `success`, `feature_name`, `spec_path`, `error_message`, `failed_files`
    - _Requirements: 3.6, 4.4, 4.5_

- [x] 2. Intent classification extension
  - [x] 2.1 Extend intent classifier to recognize dev_task
    - In `backend/app/core/agent.py`, add `"dev_task"` to the `VALID_INTENTS` set
    - Update `INTENT_CLASSIFICATION_PROMPT` to include the dev_task category description with Portuguese examples (software creation verbs + artifact nouns)
    - Add priority rule text: IoT commands take precedence when both IoT and dev keywords are present
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.6_

  - [x] 2.2 Add mock mode keyword matching for dev_task
    - In `backend/app/core/agent.py` (or `mock_llm.py` if mock classification lives there), add `DEV_TASK_KEYWORDS` list with all defined keywords
    - Implement keyword-based classification logic: check IoT keywords first (precedence), then check dev_task keywords
    - _Requirements: 1.7, 1.6_

  - [x] 2.3 Update route_by_intent to handle dev_task
    - Modify `route_by_intent` function to return `"dev_task"` when `state["intent"] == "dev_task"`
    - Ensure the routing still defaults to `"conversation"` for unknown intents
    - _Requirements: 5.2_

  - [x] 2.4 Write property tests for intent classification
    - **Property 1: Creation verb messages classify as dev_task**
    - **Property 2: Interrogative messages without creation verbs classify as conversation**
    - **Property 3: IoT keywords take precedence over dev_task**
    - **Property 4: Mock mode keyword classification for dev_task**
    - **Validates: Requirements 1.1, 1.3, 1.4, 1.6, 1.7**

- [x] 3. Feature name generation
  - [x] 3.1 Implement sanitize_feature_name function
    - In `backend/app/core/dev_task.py`, implement `sanitize_feature_name(raw_name: str) -> str`
    - Apply rules: lowercase, ASCII letters + digits + hyphens only, no leading/trailing/consecutive hyphens
    - Enforce 3-50 character length, truncating at hyphen boundary if needed
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.2 Implement generate_feature_name function
    - In `backend/app/core/dev_task.py`, implement `async def generate_feature_name(user_message: str) -> str`
    - Use LLM (gpt-4o-mini) with a prompt that extracts a kebab-case name from the user message
    - Pass the LLM output through `sanitize_feature_name`
    - Add mock mode fallback: extract key nouns via simple regex for when no API key is configured
    - Raise `FeatureNameError` if generation fails
    - _Requirements: 2.1, 2.2, 2.3_

  - [x] 3.3 Implement resolve_unique_name function
    - In `backend/app/core/dev_task.py`, implement `async def resolve_unique_name(base_name: str, workspace_path: Path) -> str`
    - Check if `.kiro/specs/{base_name}/` directory exists
    - If it exists, append `-2`, `-3`, etc. until a unique name is found
    - If suffix would exceed 50 chars, truncate base at hyphen boundary first
    - _Requirements: 2.4, 2.5_

  - [x] 3.4 Write property tests for feature name generation
    - **Property 5: Feature name sanitization invariant**
    - **Property 6: Unique name suffix resolution**
    - **Validates: Requirements 2.1, 2.2, 2.3, 2.4, 2.5**

- [x] 4. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 5. Spec file generation
  - [x] 5.1 Implement spec validation functions
    - In `backend/app/core/dev_task.py`, implement `validate_requirements_md(content: str) -> bool`
    - Implement `validate_design_md(content: str) -> bool`
    - Implement `validate_tasks_md(content: str) -> bool`
    - Each function checks for required sections using regex/string matching
    - _Requirements: 3.1, 3.2, 3.3_

  - [x] 5.2 Implement generate_specs function
    - In `backend/app/core/dev_task.py`, implement `async def generate_specs(user_message: str, feature_name: str) -> GeneratedSpecs`
    - Create structured prompts for gpt-4o-mini to produce each spec file
    - Call LLM to generate requirements.md, design.md, and tasks.md content
    - Validate output with the validation functions; retry once on failure
    - Raise `SpecGenerationError` if both attempts fail
    - Set 30-second timeout on LLM calls
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7_

  - [x] 5.3 Implement mock mode spec generation
    - In `backend/app/core/dev_task.py`, implement template-based spec generation for mock mode
    - Use pre-defined markdown templates with placeholders filled from user message and feature name
    - Produce valid requirements.md, design.md, tasks.md without LLM calls
    - _Requirements: 3.1, 3.2, 3.3_

  - [x] 5.4 Write property tests for spec validation
    - **Property 7: Spec validation detects missing required sections**
    - **Validates: Requirements 3.1, 3.2, 3.3**

- [x] 6. Workspace file writing
  - [x] 6.1 Implement get_workspace_path function
    - In `backend/app/core/dev_task.py`, implement `def get_workspace_path() -> Path`
    - Read `KIRO_WORKSPACE_PATH` from settings
    - If empty, use `Path.cwd()`; if relative, resolve against `Path.cwd()`
    - Validate path exists and is writable; log warning and fallback to cwd on failure
    - _Requirements: 7.1, 7.2, 7.3, 7.4, 7.5_

  - [x] 6.2 Implement write_specs_to_workspace function
    - In `backend/app/core/dev_task.py`, implement `async def write_specs_to_workspace(feature_name: str, specs: GeneratedSpecs, workspace_path: Path) -> WriteResult`
    - Create `.kiro/specs/{feature_name}/` directory (and parents)
    - Write requirements.md, design.md, tasks.md with UTF-8 encoding
    - Write `.config.kiro` JSON file with specType, workflowType, featureName, createdAt fields
    - Implement atomic cleanup: if any write fails, remove previously written files and directory
    - Return `WriteResult` with success status and path info
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5_

  - [x] 6.3 Write property tests for workspace writing
    - **Property 8: Atomic write cleanup on partial failure**
    - **Property 11: Relative path resolution**
    - **Validates: Requirements 4.5, 7.3**

- [x] 7. LangGraph pipeline wiring and handler node
  - [x] 7.1 Implement handle_dev_task_node function
    - In `backend/app/core/dev_task.py`, implement `async def handle_dev_task_node(state: AgentState) -> AgentState`
    - Orchestrate: extract message → generate feature name → generate specs → write to workspace
    - On success: set `state["response"]` to Portuguese confirmation with feature name, path, requirement count and titles
    - On success: set `state["context"]["last_spec_created"]` to the feature name
    - On error: catch `DevTaskError` subtypes, set `state["response"]` to appropriate Portuguese error message
    - Add logging for each step
    - _Requirements: 5.4, 5.5, 5.6, 6.1, 6.2, 6.4_

  - [x] 7.2 Wire dev_task node into LangGraph state graph
    - In `backend/app/core/agent.py`, import `handle_dev_task_node` from `dev_task`
    - Add the `"dev_task"` node to the state graph
    - Add conditional edge from `route_by_intent` to `"dev_task"` node
    - Add edge from `"dev_task"` node to `store_context_node`
    - _Requirements: 5.1, 5.2, 5.3_

  - [x] 7.3 Implement follow-up context handling
    - In `handle_dev_task_node` or response logic, check if user is asking about a previously created spec
    - Use `state["context"]["last_spec_created"]` to provide context-aware responses about the spec
    - _Requirements: 6.3_

  - [x] 7.4 Write property tests for handler state
    - **Property 9: Handler state stores last_spec_created**
    - **Property 10: Confirmation response contains feature name, path, and summary**
    - **Validates: Requirements 5.4, 5.5, 6.1, 6.2**

- [x] 8. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 9. Integration tests
  - [x] 9.1 Write unit tests for dev_task module
    - Test `sanitize_feature_name` with edge cases (empty, unicode, very long strings)
    - Test `resolve_unique_name` with existing directories
    - Test `get_workspace_path` with various configurations
    - Test error handling (FeatureNameError, SpecGenerationError, WorkspaceWriteError messages in Portuguese)
    - Test `.config.kiro` schema correctness
    - _Requirements: 2.1, 2.2, 2.3, 2.4, 4.3, 7.2, 7.3_

  - [x] 9.2 Write integration tests for full pipeline
    - Test end-to-end: send dev_task message through `process_message`, verify spec files written to disk
    - Test classification fallback on LLM timeout (defaults to "conversation")
    - Test context persistence: verify `last_spec_created` stored after handler runs
    - Test two-message flow: create spec → follow-up question about it
    - _Requirements: 1.5, 5.3, 5.5, 6.3_

- [x] 10. Final checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for faster MVP
- Each task references specific requirements for traceability
- Checkpoints ensure incremental validation
- Property tests validate universal correctness properties defined in the design
- Unit tests validate specific examples and edge cases
- The implementation uses Python with the existing FastAPI/LangGraph stack
- Mock mode enables development and testing without an LLM API key
- All user-facing messages are in Portuguese (PT-BR)

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2"] },
    { "id": 1, "tasks": ["2.1", "3.1"] },
    { "id": 2, "tasks": ["2.2", "2.3", "3.2", "3.3", "5.1"] },
    { "id": 3, "tasks": ["2.4", "3.4", "5.2", "5.3", "6.1"] },
    { "id": 4, "tasks": ["5.4", "6.2"] },
    { "id": 5, "tasks": ["6.3", "7.1"] },
    { "id": 6, "tasks": ["7.2", "7.3"] },
    { "id": 7, "tasks": ["7.4"] },
    { "id": 8, "tasks": ["9.1", "9.2"] }
  ]
}
```
