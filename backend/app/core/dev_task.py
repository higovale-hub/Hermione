"""Dev Task module for Hermione-Kiro integration.

Handles dev_task intents: generates Kiro-compatible spec files
(requirements.md, design.md, tasks.md) and writes them to the workspace.
"""

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.messages import SystemMessage, HumanMessage

from app.config import settings
from app.core.llm_provider import get_dev_task_llm, is_mock_mode

logger = logging.getLogger(__name__)


# --- Error Types ---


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


# --- Data Models ---


@dataclass
class GeneratedSpecs:
    """Container for all generated spec file contents."""

    requirements_md: str
    design_md: str
    tasks_md: str
    requirement_titles: list[str] = field(default_factory=list)
    requirement_count: int = 0


@dataclass
class WriteResult:
    """Result of a workspace write operation."""

    success: bool
    feature_name: str
    spec_path: str  # e.g., ".kiro/specs/notification-endpoint/"
    error_message: str | None = None
    failed_files: list[str] | None = None


# --- Feature Name Generation ---

_FALLBACK_NAME = "feature"
_MIN_LENGTH = 3
_MAX_LENGTH = 50


def sanitize_feature_name(raw_name: str) -> str:
    """Sanitize a raw string into a valid kebab-case feature name.

    Rules:
    - Lowercase only, ASCII letters + digits + hyphens
    - No leading/trailing/consecutive hyphens
    - Length: 3-50 characters (truncates at hyphen boundary)

    Args:
        raw_name: Any raw string to sanitize.

    Returns:
        A valid feature name between 3 and 50 characters.
    """
    # Step 1: Convert to lowercase
    name = raw_name.lower()

    # Step 2: Replace any character that is not an ASCII letter, digit, or hyphen
    name = re.sub(r"[^a-z0-9-]", "-", name)

    # Step 3: Collapse consecutive hyphens into a single hyphen
    name = re.sub(r"-{2,}", "-", name)

    # Step 4: Strip leading and trailing hyphens
    name = name.strip("-")

    # Step 5: Truncate to max length at a hyphen boundary
    if len(name) > _MAX_LENGTH:
        # Cut at max length
        truncated = name[:_MAX_LENGTH]
        # Find the last hyphen to truncate at a word boundary
        last_hyphen = truncated.rfind("-")
        if last_hyphen >= _MIN_LENGTH:
            name = truncated[:last_hyphen]
        else:
            # No good hyphen boundary; just hard-truncate and strip trailing hyphens
            name = truncated.rstrip("-")

    # Step 6: If result is too short, pad with fallback
    if len(name) < _MIN_LENGTH:
        if name:
            # Pad with fallback suffix
            name = f"{name}-{_FALLBACK_NAME}"
        else:
            name = _FALLBACK_NAME

    # Final safety: ensure result still satisfies all invariants after padding
    # (strip again in case padding introduced issues - shouldn't happen with "feature")
    name = re.sub(r"-{2,}", "-", name)
    name = name.strip("-")

    # Final truncation check (padding could theoretically exceed max, but "feature" is short)
    if len(name) > _MAX_LENGTH:
        truncated = name[:_MAX_LENGTH]
        last_hyphen = truncated.rfind("-")
        if last_hyphen >= _MIN_LENGTH:
            name = truncated[:last_hyphen]
        else:
            name = truncated.rstrip("-")

    return name


# --- Feature Name Generation (LLM + Mock) ---

# Prompt for LLM-based feature name extraction
_FEATURE_NAME_PROMPT = """You are a feature name generator. Given a user's development request (in any language), produce a short kebab-case feature name in English that captures the core concept.

Rules:
- Output ONLY the kebab-case name (2-4 words separated by hyphens)
- Use lowercase ASCII letters only (no accents, no digits unless essential)
- No leading/trailing hyphens, no consecutive hyphens
- Keep it concise and descriptive (e.g., "notification-endpoint", "user-authentication", "payment-refactor")
- Do NOT include explanations, quotes, or extra text

Examples:
- "Cria um endpoint de notificações" → notification-endpoint
- "Implementa autenticação JWT no backend" → jwt-authentication
- "Refatora o módulo de pagamentos" → payment-module-refactor
- "Adiciona rota para listar usuários" → user-listing-route
- "Cria um sistema de cache com Redis" → redis-cache-system
"""

# Regex patterns for mock mode noun extraction
# Matches common Portuguese creation verbs followed by nouns/phrases
_CREATION_VERB_PATTERN = re.compile(
    r"(?:cri(?:a|ar|e)|adiciona(?:r)?|implementa(?:r)?|refatora(?:r)?|desenvolv(?:er|e)|constru(?:ir|a)|configura(?:r)?)\s+(.+)",
    re.IGNORECASE,
)

# Common Portuguese stop words to filter out in mock mode
_STOP_WORDS = {
    "um", "uma", "uns", "umas", "o", "a", "os", "as", "de", "do", "da",
    "dos", "das", "no", "na", "nos", "nas", "em", "para", "por", "com",
    "que", "se", "ao", "à", "pelo", "pela", "e", "ou", "mas", "pra",
    "pro", "esse", "essa", "este", "esta", "aquele", "aquela",
}


def _mock_extract_feature_name(user_message: str) -> str:
    """Extract a feature name from user message using simple regex (mock mode).

    Grabs key nouns after creation verbs and joins them with hyphens.
    """
    msg = user_message.strip()

    # Try to match a creation verb + remaining phrase
    match = _CREATION_VERB_PATTERN.search(msg)
    if match:
        phrase = match.group(1)
    else:
        # Fallback: use the whole message
        phrase = msg

    # Split into words and filter stop words
    words = re.findall(r"[a-záéíóúâêôãõç]+", phrase.lower())
    meaningful_words = [w for w in words if w not in _STOP_WORDS and len(w) > 2]

    # Take up to 4 meaningful words
    selected = meaningful_words[:4]

    if not selected:
        return _FALLBACK_NAME

    return "-".join(selected)


async def generate_feature_name(user_message: str) -> str:
    """Generate a kebab-case feature name from the user's development request.

    Uses LLM (gpt-4o-mini) when an API key is available, otherwise falls back
    to mock mode with simple regex-based noun extraction.

    Args:
        user_message: The raw user message classified as dev_task.

    Returns:
        A valid feature name: lowercase ASCII + digits + hyphens,
        3-50 chars, no leading/trailing/consecutive hyphens.

    Raises:
        FeatureNameError: If name generation fails after retries.
    """
    from app.core.mock_llm import is_mock_mode_active

    if not user_message or not user_message.strip():
        raise FeatureNameError("Mensagem vazia não pode gerar nome de feature.")

    try:
        if is_mock_mode():
            # Mock mode: extract key nouns via regex
            raw_name = _mock_extract_feature_name(user_message)
        else:
            # Unified LLM provider (Ollama or OpenAI)
            llm = get_dev_task_llm(temperature=0.0, max_tokens=30)
            if llm is None:
                raw_name = _mock_extract_feature_name(user_message)
            else:
                messages = [
                    SystemMessage(content=_FEATURE_NAME_PROMPT),
                    HumanMessage(content=user_message),
                ]
                response = await llm.ainvoke(messages)
                raw_name = response.content.strip()

        # Always sanitize the result regardless of mode
        sanitized = sanitize_feature_name(raw_name)

        # Validate the sanitized result is not just the fallback for empty input
        if not sanitized or len(sanitized) < _MIN_LENGTH:
            raise FeatureNameError(
                "Não consegui gerar o nome do feature. Tente reformular o pedido."
            )

        return sanitized

    except FeatureNameError:
        # Re-raise FeatureNameError as-is
        raise
    except Exception as e:
        logger.error("Feature name generation failed: %s", e)
        raise FeatureNameError(
            "Não consegui gerar o nome do feature. Tente reformular o pedido."
        ) from e


async def resolve_unique_name(base_name: str, workspace_path: Path) -> str:
    """Ensure the feature name is unique within .kiro/specs/.

    If base_name directory exists, appends -2, -3, etc.
    Truncates base at hyphen boundary if suffix would exceed 50 chars.

    Args:
        base_name: A valid sanitized feature name.
        workspace_path: Absolute path to the workspace root.

    Returns:
        A unique feature name that doesn't collide with existing spec directories.
    """
    specs_dir = workspace_path / ".kiro" / "specs"

    # If the base name directory doesn't exist, return as-is
    if not (specs_dir / base_name).exists():
        return base_name

    # Directory exists, find a unique suffix
    suffix_num = 2
    while True:
        suffix = f"-{suffix_num}"
        candidate = base_name + suffix

        # Check if total length exceeds max
        if len(candidate) > _MAX_LENGTH:
            # Truncate base at a hyphen boundary so that base+suffix <= 50
            max_base_len = _MAX_LENGTH - len(suffix)
            truncated_base = base_name[:max_base_len]

            # Find last hyphen in the truncated base for clean boundary
            last_hyphen = truncated_base.rfind("-")
            if last_hyphen >= _MIN_LENGTH:
                truncated_base = truncated_base[:last_hyphen]
            else:
                # No good hyphen boundary; hard-truncate and strip trailing hyphens
                truncated_base = truncated_base.rstrip("-")

            candidate = truncated_base + suffix

        # Check if this candidate is unique
        if not (specs_dir / candidate).exists():
            return candidate

        suffix_num += 1


# --- Workspace Path Resolution ---


def get_workspace_path() -> Path:
    """Resolve the workspace path from configuration.

    Priority:
    1. KIRO_WORKSPACE_PATH setting (absolute or resolved relative)
    2. Current working directory (fallback)

    Validates path exists and is writable. Logs warning and falls back
    to cwd on failure.

    Returns:
        Resolved absolute Path to the workspace root.
    """
    configured_path = settings.kiro_workspace_path

    # If empty or not set, default to cwd
    if not configured_path or not configured_path.strip():
        return Path.cwd()

    workspace = Path(configured_path)

    # If relative, resolve against cwd
    if not workspace.is_absolute():
        workspace = Path.cwd() / workspace
    workspace = workspace.resolve()

    # Validate: exists and is a directory
    if not workspace.exists() or not workspace.is_dir():
        logger.warning(
            "KIRO_WORKSPACE_PATH '%s' does not exist or is not a directory. "
            "Falling back to current working directory.",
            configured_path,
        )
        return Path.cwd()

    # Validate: writable (try creating and removing a temp file)
    try:
        test_file = workspace / ".kiro_write_test"
        test_file.touch()
        test_file.unlink()
    except OSError as e:
        logger.warning(
            "KIRO_WORKSPACE_PATH '%s' is not writable (%s). "
            "Falling back to current working directory.",
            configured_path,
            e,
        )
        return Path.cwd()

    return workspace


# --- Spec Validation Functions ---


def validate_requirements_md(content: str) -> bool:
    """Validate that requirements.md contains required sections.

    Checks for:
    - Introduction section (## Introduction or # Introduction)
    - Glossary section (## Glossary or # Glossary)
    - At least one Requirement section (### Requirement or ## Requirement)
    - At least one numbered acceptance criterion (e.g., "1.", "2.")

    Args:
        content: The full text content of requirements.md.

    Returns:
        True if all required sections are present, False otherwise.
    """
    # Check for Introduction section
    has_introduction = bool(re.search(r"^#{1,2}\s+Introduction", content, re.MULTILINE | re.IGNORECASE))

    # Check for Glossary section
    has_glossary = bool(re.search(r"^#{1,2}\s+Glossary", content, re.MULTILINE | re.IGNORECASE))

    # Check for at least one Requirement section
    has_requirement = bool(re.search(r"^#{2,3}\s+Requirement", content, re.MULTILINE | re.IGNORECASE))

    # Check for at least one numbered acceptance criterion
    has_criteria = bool(re.search(r"^\s*\d+\.\s+", content, re.MULTILINE))

    return has_introduction and has_glossary and has_requirement and has_criteria


def validate_design_md(content: str) -> bool:
    """Validate that design.md contains required sections.

    Checks for section headings related to (case-insensitive):
    - Implementation approach
    - Component descriptions
    - Data flow

    Args:
        content: The full text content of design.md.

    Returns:
        True if all required sections are present, False otherwise.
    """
    # Check for implementation approach section
    has_approach = bool(re.search(r"^#+\s+.*implementation\s+approach", content, re.MULTILINE | re.IGNORECASE))

    # Check for component descriptions section
    has_components = bool(re.search(r"^#+\s+.*component\s+descriptions?", content, re.MULTILINE | re.IGNORECASE))

    # Check for data flow section
    has_data_flow = bool(re.search(r"^#+\s+.*data\s+flow", content, re.MULTILINE | re.IGNORECASE))

    return has_approach and has_components and has_data_flow


def validate_tasks_md(content: str) -> bool:
    """Validate that tasks.md contains required task items.

    Checks for at least 2 lines containing the markdown checkbox
    pattern `- [ ]`.

    Args:
        content: The full text content of tasks.md.

    Returns:
        True if at least 2 checkbox items are found, False otherwise.
    """
    checkbox_matches = re.findall(r"^\s*- \[ \]", content, re.MULTILINE)
    return len(checkbox_matches) >= 2


# --- Spec Generation Prompts ---

_REQUIREMENTS_PROMPT = """You are a Kiro IDE spec generator. Generate a requirements.md file for the given feature request.

The output MUST follow this EXACT structure:
1. Start with `# Requirements Document`
2. Include `## Introduction` section with a paragraph describing the feature
3. Include `## Glossary` section with relevant terms as bullet points
4. Include `## Requirements` section containing at least one requirement block:
   - Each requirement starts with `### Requirement N: <title>`
   - Contains a `**User Story:**` line
   - Contains `#### Acceptance Criteria` with numbered items (1., 2., etc.)
   - Acceptance criteria MUST use EARS pattern (WHEN/THE/SHALL/IF/THEN format)

Rules:
- Write ALL content in the SAME LANGUAGE as the user's request
- If the feature interacts with Agent_Core, Hermione_Backend, or MQTT_Manager, reference those component names explicitly
- Generate between 1 and 15 acceptance criteria per requirement
- Be specific and technical in the acceptance criteria

Feature name: {feature_name}
"""

_DESIGN_PROMPT = """You are a Kiro IDE spec generator. Generate a design.md file for the given feature request.

The output MUST follow this EXACT structure:
1. Start with `# Design Document`
2. Include `## Implementation Approach` section describing the overall strategy
3. Include `## Component Descriptions` section listing involved modules/components
4. Include `## Data Flow` section describing how data moves between components

Rules:
- Write ALL content in the SAME LANGUAGE as the user's request
- If the feature interacts with Agent_Core, Hermione_Backend, or MQTT_Manager, reference those component names and describe integration points
- Be specific about implementation details, libraries, and architectural patterns
- Include code examples or interface definitions where helpful

Feature name: {feature_name}
"""

_TASKS_PROMPT = """You are a Kiro IDE spec generator. Generate a tasks.md file for the given feature request.

The output MUST follow this EXACT structure:
1. Start with `# Implementation Tasks`
2. List implementation tasks as ordered markdown checkboxes
3. Each task starts with `- [ ]` followed by a description

Rules:
- Write ALL content in the SAME LANGUAGE as the user's request
- Generate between 2 and 30 tasks
- Tasks should be ordered logically (setup -> implementation -> testing)
- Each task should be specific and actionable
- Group related tasks when it makes sense

Feature name: {feature_name}
"""

# Timeout for LLM calls in seconds
_LLM_TIMEOUT_SECONDS = 30


# --- Spec Generation ---


async def _call_llm_for_spec(
    system_prompt: str,
    user_message: str,
    feature_name: str,
) -> str:
    """Call unified LLM provider (Ollama/OpenAI) to generate a spec file content.

    Args:
        system_prompt: The system prompt template for this file type.
        user_message: The user's original development request.
        feature_name: The kebab-case feature name.

    Returns:
        Generated markdown content.

    Raises:
        Exception: If the LLM call fails or times out.
    """
    import asyncio

    llm = get_dev_task_llm(temperature=0.7, max_tokens=4000)
    if llm is None:
        raise SpecGenerationError("Nenhum provedor LLM configurado para gerar specs.")

    formatted_prompt = system_prompt.format(feature_name=feature_name)

    messages = [
        SystemMessage(content=formatted_prompt),
        HumanMessage(content=user_message),
    ]

    response = await asyncio.wait_for(
        llm.ainvoke(messages),
        timeout=_LLM_TIMEOUT_SECONDS,
    )
    return response.content.strip()


def _extract_requirement_titles(requirements_content: str) -> list[str]:
    """Extract requirement titles from requirements.md content.

    Looks for patterns like `### Requirement N: Title` or `### Requirement N - Title`.

    Args:
        requirements_content: The full text of requirements.md.

    Returns:
        List of requirement title strings.
    """
    pattern = r"^#{2,3}\s+Requirement\s+\d+[:\-\u2013\u2014]\s*(.+)$"
    matches = re.findall(pattern, requirements_content, re.MULTILINE | re.IGNORECASE)
    return [title.strip() for title in matches]


async def _generate_specs_mock(user_message: str, feature_name: str) -> GeneratedSpecs:
    """Generate spec files using pre-defined templates (mock mode, no LLM).

    Produces valid requirements.md, design.md, and tasks.md content by filling
    markdown templates with the user's message and feature name.

    Args:
        user_message: The original user request.
        feature_name: The kebab-case feature name.

    Returns:
        GeneratedSpecs with all three file contents and metadata.
    """
    # Derive a human-readable title from the feature name
    feature_title = feature_name.replace("-", " ").title()

    # --- requirements.md template ---
    requirements_md = (
        "# Requirements Document\n\n"
        "## Introduction\n\n"
        f"This document specifies the requirements for {feature_title} "
        f"(feature: {feature_name}). "
        f"The feature was requested to address the following need: {user_message}\n\n"
        "## Glossary\n\n"
        f"- **{feature_title}**: The feature described in this specification "
        f"({feature_name}), "
        "implementing the functionality requested by the user.\n"
        "- **User**: The person interacting with the system who initiated this "
        "development request.\n\n"
        "## Requirements\n\n"
        f"### Requirement 1: {feature_title} Core Functionality\n\n"
        f"**User Story:** As a user, I want {user_message.lower().rstrip('.')}, "
        "so that the system provides this capability.\n\n"
        "#### Acceptance Criteria\n\n"
        f"1. WHEN the user triggers {feature_title}, THEN the system SHALL "
        "execute the requested functionality successfully.\n"
        "2. WHEN the operation completes, THEN the system SHALL provide "
        "appropriate feedback to the user.\n"
        "3. WHEN an error occurs during execution, THEN the system SHALL "
        "display a descriptive error message without crashing.\n\n"
        f"### Requirement 2: {feature_title} Configuration\n\n"
        f"**User Story:** As a developer, I want {feature_title} to be "
        "configurable, so that it can be adapted to different environments.\n\n"
        "#### Acceptance Criteria\n\n"
        "1. WHEN the feature is deployed, THEN it SHALL use environment-based "
        "configuration following the project patterns.\n"
        "2. WHEN configuration is missing or invalid, THEN the system SHALL "
        "use sensible defaults.\n"
    )

    # --- design.md template ---
    design_md = (
        f"# Design Document: {feature_title}\n\n"
        "## Overview\n\n"
        f"This document describes the design for implementing {feature_title} "
        f"({feature_name}), "
        f"based on the user request: {user_message}\n\n"
        "## Implementation Approach\n\n"
        "The implementation follows the existing project architecture and "
        "conventions. The feature will be built incrementally, starting with "
        "the core logic and then adding integration points.\n\n"
        "### Strategy\n\n"
        "1. Implement the core functionality as a self-contained module.\n"
        "2. Integrate with the existing system through well-defined interfaces.\n"
        "3. Add appropriate error handling and logging.\n"
        "4. Ensure the implementation is testable and maintainable.\n\n"
        "## Component Descriptions\n\n"
        f"### {feature_title} Module\n\n"
        f"- **Responsibility**: Implements the main logic for {feature_title}.\n"
        f"- **Location**: Module `{feature_name}` within the existing project "
        "structure.\n"
        "- **Dependencies**: Uses existing project utilities and configuration "
        "patterns.\n\n"
        "### Integration Layer\n\n"
        f"- **Responsibility**: Connects {feature_title} to the rest of the "
        "system.\n"
        "- **Interface**: Exposes functions or endpoints that existing "
        "components can call.\n"
        "- **Error Handling**: Catches and logs errors, returning user-friendly "
        "messages.\n\n"
        "## Data Flow\n\n"
        f"1. The user initiates a request related to {feature_title}.\n"
        "2. The request is routed to the appropriate handler module.\n"
        "3. The handler processes the request using the core logic.\n"
        "4. Results are formatted and returned to the user.\n"
        "5. Any errors are caught, logged, and communicated back as "
        "descriptive messages.\n"
    )

    # --- tasks.md template ---
    tasks_md = (
        f"# Implementation Plan: {feature_title}\n\n"
        "## Overview\n\n"
        f"This plan implements {feature_title} ({feature_name}) based on the "
        f"user request: {user_message}\n\n"
        "## Tasks\n\n"
        f"- [ ] 1. Set up the module structure and configuration for "
        f"{feature_name}\n"
        f"- [ ] 2. Implement core logic for {feature_name}\n"
        "- [ ] 3. Add integration with existing system components\n"
        "- [ ] 4. Implement error handling and logging\n"
        "- [ ] 5. Write tests to validate the functionality\n"
    )

    # Extract requirement titles from the generated content
    requirement_titles = _extract_requirement_titles(requirements_md)

    return GeneratedSpecs(
        requirements_md=requirements_md,
        design_md=design_md,
        tasks_md=tasks_md,
        requirement_titles=requirement_titles,
        requirement_count=len(requirement_titles),
    )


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
    from app.core.mock_llm import is_mock_mode_active

    # Check mock mode first - delegate to mock generation
    if is_mock_mode_active():
        return await _generate_specs_mock(user_message, feature_name)

    # Define file generation configs: (prompt, validator, file_label)
    file_configs = [
        (_REQUIREMENTS_PROMPT, validate_requirements_md, "requirements.md"),
        (_DESIGN_PROMPT, validate_design_md, "design.md"),
        (_TASKS_PROMPT, validate_tasks_md, "tasks.md"),
    ]

    generated_contents: dict[str, str] = {}

    try:
        for prompt_template, validator, file_label in file_configs:
            content = None
            last_error = None

            # Try up to 2 attempts (initial + 1 retry on validation failure)
            for attempt in range(2):
                try:
                    content = await _call_llm_for_spec(
                        prompt_template, user_message, feature_name
                    )

                    if validator(content):
                        # Validation passed
                        break
                    else:
                        last_error = f"Validação falhou para {file_label}"
                        logger.warning(
                            "Validation failed for %s (attempt %d/2)",
                            file_label,
                            attempt + 1,
                        )
                        content = None  # Reset for retry

                except Exception as e:
                    last_error = str(e)
                    logger.warning(
                        "LLM call failed for %s (attempt %d/2): %s",
                        file_label,
                        attempt + 1,
                        e,
                    )
                    content = None  # Reset for retry

            # If after 2 attempts we still don't have valid content, raise error
            if content is None:
                raise SpecGenerationError(
                    f"Falha ao gerar os arquivos de spec. "
                    f"Motivo: geração incompleta após nova tentativa - "
                    f"{file_label}: {last_error}"
                )

            generated_contents[file_label] = content

        # Extract requirement titles from the generated requirements.md
        requirement_titles = _extract_requirement_titles(
            generated_contents["requirements.md"]
        )

        return GeneratedSpecs(
            requirements_md=generated_contents["requirements.md"],
            design_md=generated_contents["design.md"],
            tasks_md=generated_contents["tasks.md"],
            requirement_titles=requirement_titles,
            requirement_count=len(requirement_titles) if requirement_titles else 1,
        )

    except SpecGenerationError:
        # Re-raise SpecGenerationError as-is
        raise
    except Exception as e:
        logger.error("Spec generation failed unexpectedly: %s", e)
        raise SpecGenerationError(
            f"Falha ao gerar os arquivos de spec. Motivo: {e}"
        ) from e



# --- Workspace File Writing ---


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
    spec_dir = workspace_path / ".kiro" / "specs" / feature_name
    relative_spec_path = f".kiro/specs/{feature_name}/"

    # Build .config.kiro content
    config_data = {
        "specType": "feature",
        "workflowType": "requirements-first",
        "featureName": feature_name,
        "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    config_content = json.dumps(config_data, indent=2, ensure_ascii=False)

    # Define files to write in order
    files_to_write = [
        ("requirements.md", specs.requirements_md),
        ("design.md", specs.design_md),
        ("tasks.md", specs.tasks_md),
        (".config.kiro", config_content),
    ]

    written_files: list[Path] = []
    directory_created = False

    try:
        # Create directory structure
        spec_dir.mkdir(parents=True, exist_ok=True)
        directory_created = True

        # Write each file, tracking progress for atomic cleanup
        for filename, content in files_to_write:
            file_path = spec_dir / filename
            try:
                file_path.write_text(content, encoding="utf-8")
                written_files.append(file_path)
            except OSError as write_err:
                # Cleanup previously written files
                _cleanup_partial_writes(written_files, spec_dir)
                logger.error(
                    "Failed to write %s for feature '%s': %s",
                    filename,
                    feature_name,
                    write_err,
                )
                return WriteResult(
                    success=False,
                    feature_name=feature_name,
                    spec_path=relative_spec_path,
                    error_message=(
                        f"Erro ao gravar os arquivos no workspace. "
                        f"Não foi possível escrever {filename}: {write_err}"
                    ),
                    failed_files=[filename],
                )

        # All files written successfully
        logger.info(
            "Spec files written successfully for feature '%s' at %s",
            feature_name,
            spec_dir,
        )
        return WriteResult(
            success=True,
            feature_name=feature_name,
            spec_path=relative_spec_path,
        )

    except OSError as dir_err:
        # Directory creation failed
        if directory_created:
            _cleanup_partial_writes(written_files, spec_dir)
        logger.error(
            "Failed to create spec directory for feature '%s': %s",
            feature_name,
            dir_err,
        )
        return WriteResult(
            success=False,
            feature_name=feature_name,
            spec_path=relative_spec_path,
            error_message=(
                f"Erro ao gravar os arquivos no workspace. "
                f"Não foi possível criar o diretório: {dir_err}"
            ),
        )


def _cleanup_partial_writes(written_files: list[Path], spec_dir: Path) -> None:
    """Remove previously written files and the directory if empty.

    Best-effort cleanup: logs warnings on failure but does not raise.

    Args:
        written_files: List of file paths that were successfully written.
        spec_dir: The spec directory to remove if empty after cleanup.
    """
    for file_path in written_files:
        try:
            if file_path.exists():
                file_path.unlink()
        except OSError as e:
            logger.warning("Cleanup failed for %s: %s", file_path, e)

    # Try to remove the directory if it's now empty
    try:
        if spec_dir.exists() and not any(spec_dir.iterdir()):
            spec_dir.rmdir()
    except OSError as e:
        logger.warning("Failed to remove empty directory %s: %s", spec_dir, e)


# --- Follow-up Detection ---

# Patterns indicating the user is asking about a previously created spec
_FOLLOWUP_PATTERNS = [
    # Portuguese patterns
    r"\b(?:como\s+ficou|onde\s+ficou|mostre|mostra|exib[ea]|quais?\s+requisitos|quais?\s+requirements)",
    r"\b(?:a\s+spec|o\s+spec|a\s+última\s+spec|o\s+último\s+spec|da\s+spec|do\s+spec)",
    r"\b(?:quais?\s+tarefas|quais?\s+tasks|quantos?\s+requisitos|quantas?\s+tarefas)",
    r"\b(?:caminho|path|diretório|pasta)\s+(?:da|do|d[eo]ss?a?)\s+spec",
    r"\b(?:me\s+fale?\s+sobre|detalhes?\s+(?:da|do))\s+(?:spec|feature)",
    r"\b(?:requisitos?\s+gerados?|requisitos?\s+criados?|spec\s+criada?|spec\s+gerada?)",
    # English patterns
    r"\b(?:show\s+(?:me\s+)?(?:the\s+)?spec|what\s+was\s+created|where\s+is\s+(?:the\s+)?spec)",
    r"\b(?:the\s+last\s+spec|previous\s+spec|about\s+the\s+spec)",
]

_FOLLOWUP_COMPILED = [re.compile(p, re.IGNORECASE) for p in _FOLLOWUP_PATTERNS]


def is_followup_about_spec(message: str) -> bool:
    """Detect if a message is a follow-up question about a previously created spec.

    Looks for patterns indicating the user wants information about the last
    generated spec rather than creating a new one.

    Args:
        message: The user's message text.

    Returns:
        True if the message appears to be asking about a previous spec.
    """
    if not message or not message.strip():
        return False

    for pattern in _FOLLOWUP_COMPILED:
        if pattern.search(message):
            return True

    return False


def _build_followup_response(feature_name: str, workspace_path: Path) -> str:
    """Build a context-aware response about a previously created spec.

    Reads the spec directory to gather information and returns a summary.

    Args:
        feature_name: The feature name stored in last_spec_created.
        workspace_path: The resolved workspace path.

    Returns:
        A Portuguese response summarizing the spec information.
    """
    spec_dir = workspace_path / ".kiro" / "specs" / feature_name
    relative_path = f".kiro/specs/{feature_name}/"

    if not spec_dir.exists():
        return (
            f"A última spec criada foi '{feature_name}' "
            f"(caminho: {relative_path}), mas o diretório não foi encontrado no workspace atual."
        )

    # Check which files exist
    files_present = []
    for filename in ["requirements.md", "design.md", "tasks.md", ".config.kiro"]:
        if (spec_dir / filename).exists():
            files_present.append(filename)

    # Try to read requirements.md for extra detail
    requirement_info = ""
    req_path = spec_dir / "requirements.md"
    if req_path.exists():
        try:
            content = req_path.read_text(encoding="utf-8")
            titles = _extract_requirement_titles(content)
            if titles:
                titles_list = ", ".join(titles)
                requirement_info = (
                    f"\n📋 Requisitos ({len(titles)}): {titles_list}"
                )
        except OSError:
            pass

    files_list = ", ".join(files_present) if files_present else "nenhum arquivo encontrado"

    response = (
        f"📂 Última spec criada: **{feature_name}**\n"
        f"📁 Caminho: {relative_path}\n"
        f"📄 Arquivos: {files_list}"
    )

    if requirement_info:
        response += requirement_info

    return response


# --- LangGraph Node: Dev Task Handler ---

# Use TYPE_CHECKING to avoid circular import with agent.py
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.core.agent import AgentState


async def handle_dev_task_node(state: "AgentState") -> "AgentState":
    """LangGraph node that handles dev_task intents.

    Pipeline:
    1. Extract user message from state["messages"]
    2. Generate feature name (LLM or mock)
    3. Resolve unique name in workspace
    4. Generate spec files (LLM or mock)
    5. Write specs to workspace
    6. Update state with Portuguese confirmation response

    On error: sets state["response"] to Portuguese error message.
    Always returns state (even on error) so the graph passes it to store node.

    Requirements: 5.4, 5.5, 5.6, 6.1, 6.2, 6.4
    """
    try:
        # Step 1: Extract the latest user message
        messages = state.get("messages", [])
        if not messages:
            state["response"] = (
                "Ocorreu um erro inesperado ao processar sua solicitação de desenvolvimento."
            )
            return state

        latest_message = messages[-1]
        if isinstance(latest_message, dict):
            user_message = latest_message.get("content", "")
        else:
            user_message = str(latest_message)

        if not user_message.strip():
            state["response"] = (
                "Ocorreu um erro inesperado ao processar sua solicitação de desenvolvimento."
            )
            return state

        logger.info("Dev task handler started for message: '%.80s...'", user_message)

        # Step 1.5: Check for follow-up question about a previously created spec
        # (Requirement 6.3)
        context = state.get("context") or {}
        last_spec = context.get("last_spec_created")
        if last_spec and is_followup_about_spec(user_message):
            logger.info(
                "Follow-up question detected about spec '%s'", last_spec
            )
            workspace_path = get_workspace_path()
            state["response"] = _build_followup_response(last_spec, workspace_path)
            return state

        # Step 2: Generate feature name
        logger.info("Generating feature name...")
        feature_name = await generate_feature_name(user_message)
        logger.info("Feature name generated: '%s'", feature_name)

        # Step 3: Get workspace path and resolve unique name
        workspace_path = get_workspace_path()
        logger.info("Workspace path resolved: %s", workspace_path)

        resolved_name = await resolve_unique_name(feature_name, workspace_path)
        if resolved_name != feature_name:
            logger.info(
                "Feature name resolved to unique: '%s' → '%s'",
                feature_name,
                resolved_name,
            )
            feature_name = resolved_name

        # Step 4: Generate spec files
        logger.info("Generating spec files for feature '%s'...", feature_name)
        specs = await generate_specs(user_message, feature_name)
        logger.info(
            "Spec files generated: %d requirement(s)", specs.requirement_count
        )

        # Step 5: Write specs to workspace
        logger.info("Writing spec files to workspace...")
        write_result = await write_specs_to_workspace(
            feature_name, specs, workspace_path
        )

        # Step 6: Handle write result
        if not write_result.success:
            raise WorkspaceWriteError(
                write_result.error_message or "Erro desconhecido ao gravar arquivos."
            )

        logger.info(
            "Spec '%s' written successfully at %s",
            feature_name,
            write_result.spec_path,
        )

        # Build confirmation response (Requirement 6.1, 6.2)
        titles_text = ", ".join(specs.requirement_titles) if specs.requirement_titles else "Funcionalidade principal"
        confirmation = (
            f"✅ Spec '{feature_name}' criada com sucesso!\n"
            f"📁 Caminho: {write_result.spec_path}\n"
            f"📋 {specs.requirement_count} requisito(s): {titles_text}"
        )
        state["response"] = confirmation

        # Store last_spec_created in context (Requirement 5.5)
        if "context" not in state or state["context"] is None:
            state["context"] = {}
        state["context"]["last_spec_created"] = feature_name

        logger.info("Dev task completed successfully for feature '%s'", feature_name)

    except FeatureNameError as e:
        logger.error("Feature name generation error: %s", e)
        state["response"] = "Não consegui gerar o nome do feature. Tente reformular o pedido."

    except SpecGenerationError as e:
        logger.error("Spec generation error: %s", e)
        state["response"] = f"Falha ao gerar os arquivos de spec. Motivo: {e}"

    except WorkspaceWriteError as e:
        logger.error("Workspace write error: %s", e)
        state["response"] = f"Erro ao gravar os arquivos no workspace. {e}"

    except Exception as e:
        logger.error("Unexpected error in dev task handler: %s", e, exc_info=True)
        state["response"] = (
            "Ocorreu um erro inesperado ao processar sua solicitação de desenvolvimento."
        )

    return state
