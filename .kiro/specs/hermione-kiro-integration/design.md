# Design Document: Hermione-Kiro Integration

## Overview

This feature extends the Hermione conversational AI agent to detect development-related requests (intent `dev_task`), generate structured Kiro-compatible spec files (requirements.md, design.md, tasks.md), and write them to the `.kiro/specs/` directory. When the user opens Kiro IDE, the generated specs are ready for implementation.

The integration adds a new node to the existing LangGraph pipeline, following the same architectural pattern as `handle_conversation_node` and `handle_iot_command_node`. The pipeline flow becomes:

```
identify_person → classify → route_by_intent → (conversation | iot_command | dev_task) → store → END
```

### Design Decisions

1. **Single new module (`dev_task.py`)**: All dev_task logic lives in a new module under `backend/app/core/`, keeping the existing `agent.py` minimal changes (just wiring).
2. **LLM-driven spec generation**: Uses `gpt-4o-mini` with structured prompts to produce each spec file, consistent with the existing LLM patterns.
3. **Atomic writes**: All three spec files are written together or rolled back, ensuring the workspace never contains partial specs.
4. **Mock mode support**: Keyword-based classification and template-based spec generation when no API key is configured.

---

## Architecture

### High-Level System Diagram

```mermaid
graph TD
    User[User Message] --> API[FastAPI /api/v1/chat]
    API --> Agent[Agent Core - LangGraph]
    
    subgraph LangGraph Pipeline
        IP[identify_person] --> CL[classify_intent_node]
        CL --> R{route_by_intent}
        R -->|conversation| CONV[handle_conversation_node]
        R -->|iot_command| IOT[handle_iot_command_node]
        R -->|dev_task| DEV[handle_dev_task_node]
        CONV --> ST[store_context_node]
        IOT --> ST
        DEV --> ST
        ST --> E[END]
    end
    
    DEV --> FNG[FeatureNameGenerator]
    DEV --> SG[SpecGenerator]
    DEV --> WW[WorkspaceWriter]
    
    FNG -->|kebab-case name| SG
    SG -->|markdown content| WW
    WW -->|files| FS[File System .kiro/specs/]
```

### Component Interaction Sequence

```mermaid
sequenceDiagram
    participant U as User
    participant A as Agent Core
    participant C as Classify Node
    participant D as Dev Task Handler
    participant N as FeatureNameGenerator
    participant S as SpecGenerator
    participant W as WorkspaceWriter
    participant FS as File System

    U->>A: "Cria um endpoint de notificações"
    A->>C: classify_intent_node(state)
    C-->>A: intent = "dev_task"
    A->>D: handle_dev_task_node(state)
    D->>N: generate_feature_name(message)
    N-->>D: "notification-endpoint"
    D->>S: generate_specs(message, feature_name)
    S-->>D: {requirements_md, design_md, tasks_md}
    D->>W: write_specs(feature_name, specs)
    W->>FS: mkdir + write 4 files
    FS-->>W: success
    W-->>D: write_result
    D-->>A: state[response] = confirmation
    A->>U: "Spec 'notification-endpoint' criada com sucesso!"
```

---

## Components and Interfaces

### 1. Intent Classification Extension (in `agent.py`)

**Responsibility**: Extend the existing intent classifier to recognize `dev_task` intent.

**Changes**:
- Add `"dev_task"` to `VALID_INTENTS` set
- Update `INTENT_CLASSIFICATION_PROMPT` with dev_task category and examples
- Update mock mode keyword matching in `classify_intent_node`
- Update `route_by_intent` to route `"dev_task"` to the new handler node

**Interface**:
```python
# Updated constant
VALID_INTENTS = {"iot_command", "conversation", "search", "automation", "dev_task"}

# Updated route function
def route_by_intent(state: AgentState) -> str:
    intent = state.get("intent", "conversation")
    if intent == "iot_command":
        return "iot_command"
    if intent == "dev_task":
        return "dev_task"
    return "conversation"
```

### 2. Dev Task Handler Module (`backend/app/core/dev_task.py`)

**Responsibility**: Orchestrate the dev_task pipeline — name generation, spec generation, file writing.

**Public Interface**:
```python
async def handle_dev_task_node(state: AgentState) -> AgentState:
    """LangGraph node that handles dev_task intents.
    
    Pipeline:
    1. Extract user message
    2. Generate feature name (LLM or mock)
    3. Generate spec files (LLM or mock)
    4. Write specs to workspace
    5. Update state with confirmation response
    
    On error: sets state["response"] to Portuguese error message.
    """
    ...
```

### 3. Feature Name Generator (`backend/app/core/dev_task.py`)

**Responsibility**: Derive a valid kebab-case feature name from the user's request.

**Interface**:
```python
async def generate_feature_name(user_message: str) -> str:
    """Generate a kebab-case feature name from the user's development request.
    
    Args:
        user_message: The raw user message classified as dev_task.
    
    Returns:
        A valid feature name: lowercase ASCII + digits + hyphens,
        3-50 chars, no leading/trailing/consecutive hyphens.
    
    Raises:
        FeatureNameError: If name generation fails after retries.
    """
    ...

def sanitize_feature_name(raw_name: str) -> str:
    """Sanitize a raw string into a valid kebab-case feature name.
    
    Rules:
    - Lowercase only, ASCII letters + digits + hyphens
    - No leading/trailing/consecutive hyphens
    - Length: 3-50 characters (truncates at hyphen boundary)
    """
    ...

async def resolve_unique_name(base_name: str, workspace_path: Path) -> str:
    """Ensure the feature name is unique within .kiro/specs/.
    
    If base_name directory exists, appends -2, -3, etc.
    Truncates base at hyphen boundary if suffix would exceed 50 chars.
    """
    ...
```

### 4. Spec Generator (`backend/app/core/dev_task.py`)

**Responsibility**: Use LLM to produce structured markdown content for each spec file.

**Interface**:
```python
@dataclass
class GeneratedSpecs:
    """Container for generated spec file contents."""
    requirements_md: str
    design_md: str
    tasks_md: str
    requirement_titles: list[str]
    requirement_count: int

async def generate_specs(user_message: str, feature_name: str) -> GeneratedSpecs:
    """Generate Kiro-compatible spec files from a user's dev request.
    
    Uses gpt-4o-mini with structured prompts. Validates output contains
    required sections. Retries once on validation failure.
    
    Args:
        user_message: Original user message.
        feature_name: The derived kebab-case feature name.
    
    Returns:
        GeneratedSpecs with content for all three files.
    
    Raises:
        SpecGenerationError: If generation fails after retry.
    """
    ...

def validate_requirements_md(content: str) -> bool:
    """Validate that requirements.md contains required sections."""
    ...

def validate_design_md(content: str) -> bool:
    """Validate that design.md contains required sections."""
    ...

def validate_tasks_md(content: str) -> bool:
    """Validate that tasks.md contains required sections."""
    ...
```

### 5. Workspace Writer (`backend/app/core/dev_task.py`)

**Responsibility**: Atomically write spec files to the workspace filesystem.

**Interface**:
```python
@dataclass
class WriteResult:
    """Result of workspace file writing."""
    success: bool
    feature_name: str
    spec_path: str  # relative path from workspace root
    error_message: str | None = None
    failed_files: list[str] | None = None

async def write_specs_to_workspace(
    feature_name: str,
    specs: GeneratedSpecs,
    workspace_path: Path,
) -> WriteResult:
    """Atomically write all spec files to .kiro/specs/{feature_name}/.
    
    Creates directory structure, writes requirements.md, design.md,
    tasks.md, and .config.kiro. On failure, cleans up partial writes.
    
    Args:
        feature_name: Kebab-case directory name.
        specs: Generated spec content.
        workspace_path: Resolved absolute workspace root path.
    
    Returns:
        WriteResult indicating success/failure.
    """
    ...

def get_workspace_path() -> Path:
    """Resolve the workspace path from configuration.
    
    Priority:
    1. KIRO_WORKSPACE_PATH env var (absolute or resolved relative)
    2. Current working directory (fallback)
    
    Validates path exists and is writable.
    """
    ...
```

### 6. Configuration Extension (in `config.py`)

**Responsibility**: Add workspace path setting.

**Interface**:
```python
class Settings(BaseSettings):
    # ... existing fields ...
    
    # Kiro Integration
    kiro_workspace_path: str = ""
```

---

## Data Models

### AgentState Extension

The existing `AgentState` TypedDict remains unchanged in structure. The `context` dict gains a new optional key:

```python
# Inside state["context"]:
{
    "messages": [...],  # existing
    "last_spec_created": "notification-endpoint",  # NEW: last feature name
    "last_iot_command": {...},  # existing
}
```

### GeneratedSpecs Dataclass

```python
from dataclasses import dataclass, field

@dataclass
class GeneratedSpecs:
    """Container for all generated spec file contents."""
    requirements_md: str
    design_md: str
    tasks_md: str
    requirement_titles: list[str] = field(default_factory=list)
    requirement_count: int = 0
```

### WriteResult Dataclass

```python
@dataclass
class WriteResult:
    """Result of a workspace write operation."""
    success: bool
    feature_name: str
    spec_path: str  # e.g., ".kiro/specs/notification-endpoint/"
    error_message: str | None = None
    failed_files: list[str] | None = None
```

### .config.kiro File Schema

```json
{
    "specType": "feature",
    "workflowType": "requirements-first",
    "featureName": "notification-endpoint",
    "createdAt": "2024-01-15T10:30:00Z"
}
```

### Intent Classification Prompt Extension

New section added to `INTENT_CLASSIFICATION_PROMPT`:

```
- dev_task: Pedidos para criar, implementar, desenvolver, refatorar ou corrigir funcionalidades de software (endpoints, APIs, rotas, serviços, componentes, módulos, classes, funções, autenticação, middleware, banco de dados, migrations).
```

Priority rule: IoT commands take precedence when both IoT and dev keywords are present.

### Mock Mode Dev Task Keywords

```python
DEV_TASK_KEYWORDS = [
    "criar", "adicionar", "implementar", "refatorar",
    "corrigir bug", "desenvolver", "construir",
    "configurar endpoint", "criar rota", "criar api",
    "endpoint", "api", "rota", "serviço", "componente",
    "módulo", "classe", "função", "middleware",
    "banco de dados", "migration",
]
```

### Error Types

```python
class DevTaskError(Exception):
    """Base error for dev_task processing."""
    pass

class FeatureNameError(DevTaskError):
    """Error generating feature name."""
    pass

class SpecGenerationError(DevTaskError):
    """Error generating spec content."""
    pass

class WorkspaceWriteError(DevTaskError):
    """Error writing to workspace filesystem."""
    pass
```

---


## Correctness Properties

*A property is a characteristic or behavior that should hold true across all valid executions of a system—essentially, a formal statement about what the system should do. Properties serve as the bridge between human-readable specifications and machine-verifiable correctness guarantees.*

### Property 1: Creation verb messages classify as dev_task

*For any* user message that contains at least one software creation verb (from the defined list: criar, adicionar, implementar, refatorar, corrigir bug, desenvolver, construir), the intent classifier SHALL return "dev_task" — regardless of whether a software artifact noun is present.

**Validates: Requirements 1.1, 1.3**

### Property 2: Interrogative messages without creation verbs classify as conversation

*For any* user message that contains an interrogative pattern (o que é, como funciona, qual a diferença, explica) and does NOT contain any software creation verb, the intent classifier SHALL return "conversation".

**Validates: Requirements 1.4**

### Property 3: IoT keywords take precedence over dev_task

*For any* user message that contains both an IoT device keyword with an IoT action verb AND a software creation verb, the intent classifier SHALL return "iot_command" rather than "dev_task".

**Validates: Requirements 1.6**

### Property 4: Mock mode keyword classification for dev_task

*For any* user message containing at least one dev_task keyword, when operating in mock mode (no API key), the intent classifier SHALL return "dev_task" using keyword matching alone.

**Validates: Requirements 1.7**

### Property 5: Feature name sanitization invariant

*For any* arbitrary input string, the `sanitize_feature_name` function SHALL produce output that satisfies ALL of:
- Contains only lowercase ASCII letters (`a-z`), digits (`0-9`), and hyphens (`-`)
- Has no leading hyphen, no trailing hyphen, and no consecutive hyphens
- Has length between 3 and 50 characters (inclusive)

**Validates: Requirements 2.1, 2.2, 2.3**

### Property 6: Unique name suffix resolution

*For any* base feature name and any number N of pre-existing directories with that name (and suffixes -2 through -N), the `resolve_unique_name` function SHALL produce a name with suffix `-(N+1)` that does not collide with any existing directory, and the result SHALL still satisfy the 50-character maximum length constraint.

**Validates: Requirements 2.4, 2.5**

### Property 7: Spec validation detects missing required sections

*For any* markdown string that is missing at least one required section (Introduction/Glossary/Requirement for requirements.md; implementation approach/component descriptions/data flow for design.md; checkbox items for tasks.md), the corresponding validation function SHALL return `False`.

**Validates: Requirements 3.1, 3.2, 3.3**

### Property 8: Atomic write cleanup on partial failure

*For any* set of spec files being written where the Nth file write fails (N ∈ {1, 2, 3}), ALL previously written files (positions 1..N-1) and the created directory SHALL be removed, leaving the filesystem in its pre-write state.

**Validates: Requirements 4.5**

### Property 9: Handler state stores last_spec_created

*For any* successful dev_task processing with a generated feature name F, the resulting state SHALL contain `state["context"]["last_spec_created"] == F`.

**Validates: Requirements 5.4, 5.5**

### Property 10: Confirmation response contains feature name, path, and summary

*For any* successful spec generation producing N requirements with titles T₁..Tₙ and feature name F, the response message SHALL contain: the feature name F, the relative path `.kiro/specs/{F}/`, and the requirement count N.

**Validates: Requirements 6.1, 6.2**

### Property 11: Relative path resolution

*For any* relative path string P set as `KIRO_WORKSPACE_PATH`, the `get_workspace_path` function SHALL return a path equivalent to `Path.cwd() / P` resolved to an absolute path.

**Validates: Requirements 7.3**

---

## Error Handling

### Error Hierarchy

All dev_task errors inherit from `DevTaskError` and are caught at the handler node level:

| Error Type | Trigger | User-Facing Message (PT-BR) |
|---|---|---|
| `FeatureNameError` | LLM fails to produce a valid name | "Não consegui gerar o nome do feature. Tente reformular o pedido." |
| `SpecGenerationError` | LLM fails or output invalid after retry | "Falha ao gerar os arquivos de spec. Motivo: {reason}" |
| `WorkspaceWriteError` | File system error (permission, disk, path) | "Erro ao gravar os arquivos no workspace. {details}" |
| Unexpected Exception | Any unhandled error | "Ocorreu um erro inesperado ao processar sua solicitação de desenvolvimento." |

### Error Flow

```mermaid
graph TD
    H[handle_dev_task_node] --> TRY{try block}
    TRY -->|FeatureNameError| ERR1[Set response = name error msg]
    TRY -->|SpecGenerationError| ERR2[Set response = generation error msg]
    TRY -->|WorkspaceWriteError| ERR3[Set response = write error msg]
    TRY -->|Exception| ERR4[Set response = generic error msg]
    ERR1 --> LOG[Log error details]
    ERR2 --> LOG
    ERR3 --> LOG
    ERR4 --> LOG
    LOG --> RET[Return state to store node]
```

### Retry Strategy

- **Feature name generation**: No retry (fast, deterministic post-processing)
- **Spec content generation**: One retry on validation failure (requirement 3.7)
- **File writing**: No retry (filesystem errors are usually persistent)

### Timeout Handling

- Intent classification LLM call: 5-second timeout → fallback to "conversation" (requirement 1.5)
- Spec generation LLM call: 30-second timeout → `SpecGenerationError`
- File I/O operations: OS-level timeouts apply (no custom timeout needed)

---

## Testing Strategy

### Unit Tests (Example-Based)

| Category | Tests |
|---|---|
| Classification fallback | LLM error/timeout defaults to "conversation" |
| Route function | `route_by_intent` with each intent value |
| Graph structure | Verify dev_task node and edges exist |
| Workspace path config | Empty → cwd, relative → resolved, invalid → fallback |
| Error messages | Portuguese error text for each error type |
| Retry logic | Validation fail → retry once → error on second failure |
| .config.kiro | Correct JSON schema written |
| Follow-up handling | Context-based response to spec questions |

### Property-Based Tests (PBT)

**Library**: [Hypothesis](https://hypothesis.readthedocs.io/) (Python PBT library)

**Configuration**: Each property test runs a minimum of 100 iterations.

**Tag format**: Each test includes a comment: `# Feature: hermione-kiro-integration, Property {N}: {title}`

| Property | Test Focus | Generator Strategy |
|---|---|---|
| Property 1 | Classification with creation verbs | Generate messages by combining random verbs from list + random context words |
| Property 2 | Interrogative patterns → conversation | Generate questions with interrogative starters + programming topic words, no creation verbs |
| Property 3 | IoT precedence | Generate messages with IoT device+action + dev creation verbs |
| Property 4 | Mock mode classification | Generate messages with dev keywords, force mock mode |
| Property 5 | Feature name sanitization | Generate arbitrary unicode strings (including empty, very long, special chars) |
| Property 6 | Unique name resolution | Generate base names + random N (0-20) existing directories |
| Property 7 | Spec validation | Generate markdown with randomly omitted sections |
| Property 8 | Atomic write cleanup | Generate specs, mock Nth file write to fail (N chosen randomly) |
| Property 9 | State context update | Generate random feature names, verify context after handler |
| Property 10 | Response format | Generate specs with random requirement counts/titles |
| Property 11 | Relative path resolution | Generate random relative path strings |

### Integration Tests

| Test | Scope |
|---|---|
| Full pipeline end-to-end | Send dev_task message through `process_message`, verify files on disk |
| Real LLM spec generation | With API key, verify generated content quality (manual/CI) |
| Context persistence | Verify Redis/PostgreSQL store spec metadata after handler |
| Follow-up conversation | Two-message flow: create spec → ask about it |

### Test Directory Structure

```
backend/tests/
├── core/
│   ├── test_dev_task.py          # Unit tests for dev_task module
│   ├── test_dev_task_props.py    # Property-based tests (Hypothesis)
│   └── test_agent_integration.py # End-to-end pipeline tests
```
