"""Property-based tests for intent classification (mock mode).

Tests the keyword-based classification logic in classify_intent_node
when operating in mock mode (no API key configured).

Library: Hypothesis
Minimum iterations: 100 per property
"""

import pytest
from hypothesis import given, settings, assume, HealthCheck
from hypothesis import strategies as st
from unittest.mock import patch

from app.core.agent import classify_intent_node, AgentState, DEV_TASK_KEYWORDS

# Patch target: is_mock_mode is imported in app.core.agent from llm_provider.
MOCK_MODE_PATCH = "app.core.agent.is_mock_mode"


# ============================================================
# STRATEGIES
# ============================================================

# Creation verbs that should trigger dev_task classification
CREATION_VERBS = [
    "cria", "adiciona", "implementa", "refatora",
    "corrigir bug", "desenvolv", "construi",
]

# Context words to combine with creation verbs
CONTEXT_WORDS = [
    "um endpoint", "uma rota", "o módulo", "a classe",
    "a função", "o serviço", "para mim", "no projeto",
    "de autenticação", "novo", "agora", "por favor",
    "REST", "GraphQL", "o componente", "de pagamentos",
]

# Interrogative starters that should classify as conversation
INTERROGATIVE_PATTERNS = [
    "o que é", "como funciona", "qual a diferença entre",
    "explica",
]

# Programming topics for interrogative messages (no creation verbs)
PROGRAMMING_TOPICS = [
    "um endpoint REST", "uma API", "o padrão MVC",
    "programação orientada a objetos", "microserviços",
    "banco de dados relacional", "Docker", "Kubernetes",
    "Python asyncio", "FastAPI", "um middleware",
    "autenticação JWT", "websockets", "GraphQL",
]

# IoT device keywords
IOT_DEVICES = ["luz", "lâmpada", "ventilador", "dispositivo"]

# IoT action keywords
IOT_ACTIONS = ["liga", "desliga", "acende", "apaga"]


def _make_state(message: str) -> AgentState:
    """Create a minimal AgentState for testing classification."""
    return AgentState(
        messages=[{"role": "user", "content": message}],
        intent=None,
        context={},
        user_id="test-user",
        conversation_id="test-conv",
        response=None,
        person_id=None,
        person_name=None,
    )


# ============================================================
# PROPERTY TESTS
# ============================================================


# Feature: hermione-kiro-integration, Property 1: Creation verb messages classify as dev_task
# Validates: Requirements 1.1, 1.3
class TestProperty1CreationVerbDevTask:
    """Property 1: For any message containing a creation verb, mock mode classifies as dev_task."""

    @given(
        verb=st.sampled_from(CREATION_VERBS),
        context=st.sampled_from(CONTEXT_WORDS),
        prefix=st.text(
            alphabet=st.characters(whitelist_categories=("L", "Zs")),
            min_size=0,
            max_size=10,
        ),
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_creation_verb_classifies_as_dev_task(self, verb, context, prefix):
        """Any message with a creation verb should classify as dev_task in mock mode.

        **Validates: Requirements 1.1, 1.3**
        """
        message = f"{prefix} {verb} {context}".strip()
        assume(len(message) > 0)

        # Ensure no IoT or domain-priority keywords are present (would override due to precedence)
        from app.core.nutrition_kb import is_nutrition_query

        msg_lower = message.lower()
        iot_keywords = ["liga", "desliga", "acende", "apaga", "brilho",
                        "dispositivo", "luz", "lâmpada", "ventilador"]
        assume(not any(kw in msg_lower for kw in iot_keywords))
        assume(not is_nutrition_query(message))

        state = _make_state(message)

        with patch(MOCK_MODE_PATCH, return_value=True):
            result = await classify_intent_node(state)

        assert result["intent"] == "dev_task", (
            f"Expected 'dev_task' for message with creation verb '{verb}', "
            f"got '{result['intent']}'. Full message: '{message}'"
        )


# Feature: hermione-kiro-integration, Property 2: Interrogative messages without creation verbs classify as conversation
# Validates: Requirements 1.4
class TestProperty2InterrogativeConversation:
    """Property 2: Interrogative messages without creation verbs classify as conversation."""

    @given(
        pattern=st.sampled_from(INTERROGATIVE_PATTERNS),
        topic=st.sampled_from(PROGRAMMING_TOPICS),
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_interrogative_without_verb_classifies_as_conversation(self, pattern, topic):
        """Interrogative messages without creation verbs should classify as conversation.

        **Validates: Requirements 1.4**
        """
        message = f"{pattern} {topic}"

        # Ensure no creation verbs are present
        msg_lower = message.lower()
        assume(not any(kw in msg_lower for kw in DEV_TASK_KEYWORDS))

        # Ensure no IoT keywords are present
        iot_keywords = ["liga", "desliga", "acende", "apaga", "brilho",
                        "dispositivo", "luz", "lâmpada", "ventilador"]
        assume(not any(kw in msg_lower for kw in iot_keywords))

        state = _make_state(message)

        with patch(MOCK_MODE_PATCH, return_value=True):
            result = await classify_intent_node(state)

        assert result["intent"] == "conversation", (
            f"Expected 'conversation' for interrogative message without creation verbs, "
            f"got '{result['intent']}'. Full message: '{message}'"
        )


# Feature: hermione-kiro-integration, Property 3: IoT keywords take precedence over dev_task
# Validates: Requirements 1.6
class TestProperty3IoTPrecedence:
    """Property 3: IoT keywords take precedence over dev_task classification."""

    @given(
        device=st.sampled_from(IOT_DEVICES),
        action=st.sampled_from(IOT_ACTIONS),
        verb=st.sampled_from(CREATION_VERBS),
        context=st.sampled_from(CONTEXT_WORDS),
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_iot_takes_precedence_over_dev_task(self, device, action, verb, context):
        """Messages with both IoT and dev keywords should classify as iot_command.

        **Validates: Requirements 1.6**
        """
        # Construct a message with both IoT keywords and a creation verb
        message = f"{action} a {device} e {verb} {context}"

        state = _make_state(message)

        with patch(MOCK_MODE_PATCH, return_value=True):
            result = await classify_intent_node(state)

        assert result["intent"] == "iot_command", (
            f"Expected 'iot_command' (IoT precedence) for message with both IoT "
            f"and dev keywords, got '{result['intent']}'. Full message: '{message}'"
        )


# Feature: hermione-kiro-integration, Property 4: Mock mode keyword classification for dev_task
# Validates: Requirements 1.7
class TestProperty4MockModeKeywordClassification:
    """Property 4: Mock mode uses keyword matching for dev_task classification."""

    @given(
        keyword=st.sampled_from(DEV_TASK_KEYWORDS),
        suffix=st.text(
            alphabet=st.characters(whitelist_categories=("L", "Zs")),
            min_size=0,
            max_size=15,
        ),
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_mock_mode_keyword_classification(self, keyword, suffix):
        """In mock mode, messages with dev_task keywords classify as dev_task.

        **Validates: Requirements 1.7**
        """
        message = f"{keyword} {suffix}".strip()
        assume(len(message) > 0)

        # Ensure no IoT or domain-priority keywords are present (would override due to precedence)
        from app.core.nutrition_kb import is_nutrition_query

        msg_lower = message.lower()
        iot_keywords = ["liga", "desliga", "acende", "apaga", "brilho",
                        "dispositivo", "luz", "lâmpada", "ventilador"]
        assume(not any(kw in msg_lower for kw in iot_keywords))
        assume(not is_nutrition_query(message))

        state = _make_state(message)

        with patch(MOCK_MODE_PATCH, return_value=True):
            result = await classify_intent_node(state)

        assert result["intent"] == "dev_task", (
            f"Expected 'dev_task' in mock mode for message containing keyword "
            f"'{keyword}', got '{result['intent']}'. Full message: '{message}'"
        )


# ============================================================
# PROPERTY 7: Spec validation detects missing required sections
# ============================================================

from app.core.dev_task import (
    validate_requirements_md,
    validate_design_md,
    validate_tasks_md,
)

# --- Sections for generating valid/invalid markdown ---

# Required sections for requirements.md
REQUIREMENTS_SECTIONS = {
    "introduction": "## Introduction\n\nThis is the introduction section.\n",
    "glossary": "## Glossary\n\n- **Term**: Definition of the term.\n",
    "requirement": "### Requirement 1: Core Feature\n\n**User Story:** As a user, I want functionality.\n\n#### Acceptance Criteria\n\n1. WHEN triggered, THE system SHALL respond.\n2. WHEN an error occurs, THE system SHALL handle it.\n",
}

# Required sections for design.md
DESIGN_SECTIONS = {
    "approach": "## Implementation Approach\n\nThe implementation follows a modular strategy.\n",
    "components": "## Component Descriptions\n\n### Module A\n\n- Responsibility: Handles requests.\n",
    "data_flow": "## Data Flow\n\n1. Request enters the system.\n2. Data is processed and returned.\n",
}

# Strategies for picking which sections to omit
_requirements_section_keys = list(REQUIREMENTS_SECTIONS.keys())
_design_section_keys = list(DESIGN_SECTIONS.keys())


def _build_requirements_md(include_sections: set[str]) -> str:
    """Build a requirements.md with only the specified sections included."""
    parts = ["# Requirements Document\n\n"]
    for key in ["introduction", "glossary", "requirement"]:
        if key in include_sections:
            parts.append(REQUIREMENTS_SECTIONS[key])
            parts.append("\n")
    return "".join(parts)


def _build_design_md(include_sections: set[str]) -> str:
    """Build a design.md with only the specified sections included."""
    parts = ["# Design Document\n\n"]
    for key in ["approach", "components", "data_flow"]:
        if key in include_sections:
            parts.append(DESIGN_SECTIONS[key])
            parts.append("\n")
    return "".join(parts)


# Feature: hermione-kiro-integration, Property 7: Spec validation detects missing required sections
# Validates: Requirements 3.1, 3.2, 3.3
class TestProperty7SpecValidationMissingSections:
    """Property 7: Spec validation detects missing required sections.

    For any markdown string that is missing at least one required section,
    the corresponding validation function SHALL return False.
    """

    @given(
        omitted=st.sampled_from(_requirements_section_keys),
        extra_text=st.text(
            alphabet=st.characters(whitelist_categories=("L", "Zs", "Nd")),
            min_size=0,
            max_size=30,
        ),
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_requirements_md_missing_section_returns_false(self, omitted, extra_text):
        """validate_requirements_md returns False when any required section is omitted.

        **Validates: Requirements 3.1**
        """
        # Include all sections EXCEPT the omitted one
        include = set(_requirements_section_keys) - {omitted}
        content = _build_requirements_md(include)
        # Optionally append extra random text (should not satisfy validators)
        content += extra_text

        result = validate_requirements_md(content)

        assert result is False, (
            f"Expected False for requirements.md missing '{omitted}' section, "
            f"but got True. Content:\n{content[:200]}"
        )

    @given(
        omitted=st.sampled_from(_design_section_keys),
        extra_text=st.text(
            alphabet=st.characters(whitelist_categories=("L", "Zs", "Nd")),
            min_size=0,
            max_size=30,
        ),
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_design_md_missing_section_returns_false(self, omitted, extra_text):
        """validate_design_md returns False when any required section is omitted.

        **Validates: Requirements 3.2**
        """
        # Include all sections EXCEPT the omitted one
        include = set(_design_section_keys) - {omitted}
        content = _build_design_md(include)
        content += extra_text

        result = validate_design_md(content)

        assert result is False, (
            f"Expected False for design.md missing '{omitted}' section, "
            f"but got True. Content:\n{content[:200]}"
        )

    @given(
        num_checkboxes=st.integers(min_value=0, max_value=1),
        task_text=st.text(
            alphabet=st.characters(whitelist_categories=("L", "Zs", "Nd")),
            min_size=1,
            max_size=30,
        ),
        extra_lines=st.integers(min_value=0, max_value=5),
    )
    @settings(max_examples=100)
    @pytest.mark.asyncio
    async def test_tasks_md_insufficient_checkboxes_returns_false(
        self, num_checkboxes, task_text, extra_lines
    ):
        """validate_tasks_md returns False when fewer than 2 checkbox items exist.

        **Validates: Requirements 3.3**
        """
        # Build tasks.md with 0 or 1 checkbox items
        lines = ["# Implementation Tasks\n\n## Tasks\n\n"]
        for i in range(num_checkboxes):
            lines.append(f"- [ ] {i + 1}. {task_text}\n")
        # Add extra non-checkbox lines to make the content more varied
        for _ in range(extra_lines):
            lines.append(f"Some other content: {task_text}\n")

        content = "".join(lines)

        result = validate_tasks_md(content)

        assert result is False, (
            f"Expected False for tasks.md with {num_checkboxes} checkbox(es), "
            f"but got True. Content:\n{content[:200]}"
        )



# ============================================================
# PROPERTY 8: Atomic write cleanup on partial failure
# ============================================================

from pathlib import Path

from app.core.dev_task import write_specs_to_workspace, GeneratedSpecs, get_workspace_path


def _make_specs(feature_name: str = "test-feature") -> GeneratedSpecs:
    """Create a minimal valid GeneratedSpecs for testing file writing."""
    return GeneratedSpecs(
        requirements_md="# Requirements Document\n\n## Introduction\n\nTest.\n",
        design_md="# Design Document\n\n## Implementation Approach\n\nTest.\n",
        tasks_md="# Tasks\n\n- [ ] 1. First task\n- [ ] 2. Second task\n",
        requirement_titles=["Core Feature"],
        requirement_count=1,
    )


# The four files written by write_specs_to_workspace in order:
_SPEC_FILES_IN_ORDER = ["requirements.md", "design.md", "tasks.md", ".config.kiro"]


# Feature: hermione-kiro-integration, Property 8: Atomic write cleanup on partial failure
# Validates: Requirements 4.5
class TestProperty8AtomicWriteCleanup:
    """Property 8: Atomic write cleanup on partial failure.

    For any set of spec files being written where the Nth file write fails
    (N ∈ {1, 2, 3, 4}), ALL previously written files (positions 1..N-1) and
    the created directory SHALL be removed, leaving the filesystem in its
    pre-write state.
    """

    @given(
        fail_at_n=st.integers(min_value=1, max_value=4),
        feature_name=st.from_regex(r"[a-z]{3,10}(-[a-z]{3,10}){0,2}", fullmatch=True),
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @pytest.mark.asyncio
    async def test_partial_failure_cleans_up_all_files(self, fail_at_n, feature_name, tmp_path):
        """When the Nth file write fails, all previously written files and the directory are cleaned up.

        **Validates: Requirements 4.5**
        """
        import uuid

        # Use a unique workspace subdirectory per example to avoid collisions
        workspace = tmp_path / uuid.uuid4().hex
        workspace.mkdir(parents=True, exist_ok=True)

        specs = _make_specs(feature_name)

        # Track how many write_text calls have occurred
        call_count = {"n": 0}
        original_write_text = Path.write_text

        def mock_write_text(self_path, content, *args, **kwargs):
            """Mock Path.write_text that fails on the Nth call within spec_dir."""
            # Only count writes that are inside our spec directory
            spec_dir = workspace / ".kiro" / "specs" / feature_name
            try:
                self_path.relative_to(spec_dir)
            except ValueError:
                # Not in our spec dir, let it pass through normally
                return original_write_text(self_path, content, *args, **kwargs)

            call_count["n"] += 1
            if call_count["n"] == fail_at_n:
                raise OSError(f"Simulated write failure on file #{fail_at_n}")
            return original_write_text(self_path, content, *args, **kwargs)

        # Run write_specs_to_workspace with the mocked write
        with patch.object(Path, "write_text", mock_write_text):
            result = await write_specs_to_workspace(feature_name, specs, workspace)

        # The write should have failed
        assert result.success is False, (
            f"Expected write to fail at file #{fail_at_n}, but it succeeded."
        )

        # Verify cleanup: no spec files should remain
        spec_dir = workspace / ".kiro" / "specs" / feature_name
        if spec_dir.exists():
            remaining_files = list(spec_dir.iterdir())
            assert len(remaining_files) == 0, (
                f"Expected spec directory to be empty after cleanup, "
                f"but found: {[f.name for f in remaining_files]}"
            )
        # If the directory doesn't exist at all, that's also valid (fully cleaned up)


# ============================================================
# PROPERTY 11: Relative path resolution
# ============================================================

# Feature: hermione-kiro-integration, Property 11: Relative path resolution
# Validates: Requirements 7.3
class TestProperty11RelativePathResolution:
    """Property 11: Relative path resolution.

    For any relative path string P set as KIRO_WORKSPACE_PATH, the
    get_workspace_path function SHALL return a path equivalent to
    Path.cwd() / P resolved to an absolute path.
    """

    @given(
        relative_parts=st.lists(
            st.from_regex(r"[a-z][a-z0-9]{0,8}", fullmatch=True),
            min_size=1,
            max_size=3,
        ),
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    def test_relative_path_resolves_against_cwd(self, relative_parts, tmp_path, monkeypatch):
        """A relative KIRO_WORKSPACE_PATH resolves to Path.cwd() / P.

        **Validates: Requirements 7.3**
        """
        import uuid

        # Use a unique workspace subdirectory per example to avoid collisions
        workspace = tmp_path / uuid.uuid4().hex
        workspace.mkdir(parents=True, exist_ok=True)

        # Build a relative path from random parts (e.g., "subdir/nested")
        relative_path = "/".join(relative_parts)

        # Create the directory so validation passes
        target_dir = workspace / relative_path
        target_dir.mkdir(parents=True, exist_ok=True)

        # Monkeypatch cwd to workspace so resolution is predictable
        monkeypatch.chdir(workspace)

        # Monkeypatch the settings to use our relative path
        monkeypatch.setattr("app.core.dev_task.settings.kiro_workspace_path", relative_path)

        # Call get_workspace_path
        result = get_workspace_path()

        # Expected: cwd / relative_path resolved to absolute
        expected = (Path.cwd() / relative_path).resolve()

        assert result == expected, (
            f"Expected get_workspace_path() to return '{expected}' "
            f"for relative path '{relative_path}', but got '{result}'"
        )
        assert result.is_absolute(), (
            f"Expected an absolute path, but got '{result}'"
        )


# ============================================================
# PROPERTY 9: Handler state stores last_spec_created
# ============================================================

from unittest.mock import AsyncMock, MagicMock
from app.core.dev_task import handle_dev_task_node, WriteResult

# Strategy for generating valid feature names (kebab-case)
valid_feature_name = st.from_regex(r"[a-z]{3,8}(-[a-z]{3,8}){0,2}", fullmatch=True)


def _make_agent_state(message: str) -> dict:
    """Create a minimal AgentState dict for handle_dev_task_node testing."""
    return {
        "messages": [{"role": "user", "content": message}],
        "intent": "dev_task",
        "context": {},
        "user_id": "test-user",
        "conversation_id": "test-conv",
        "response": None,
        "person_id": None,
        "person_name": None,
    }


# Feature: hermione-kiro-integration, Property 9: Handler state stores last_spec_created
# Validates: Requirements 5.4, 5.5
class TestProperty9HandlerStateStoresLastSpecCreated:
    """Property 9: Handler state stores last_spec_created.

    For any successful dev_task processing with a generated feature name F,
    the resulting state SHALL contain state["context"]["last_spec_created"] == F.
    """

    @given(
        feature_name=valid_feature_name,
        user_message=st.text(
            alphabet=st.characters(whitelist_categories=("L", "Zs")),
            min_size=5,
            max_size=40,
        ),
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @pytest.mark.asyncio
    async def test_last_spec_created_stored_in_context(self, feature_name, user_message):
        """After successful processing, state['context']['last_spec_created'] == feature_name.

        **Validates: Requirements 5.4, 5.5**
        """
        assume(len(user_message.strip()) > 0)

        state = _make_agent_state(user_message)

        # Mock the entire pipeline: generate_feature_name → resolve_unique_name → generate_specs → write_specs_to_workspace
        mock_specs = GeneratedSpecs(
            requirements_md="# Requirements\n\n## Introduction\n\nTest.\n",
            design_md="# Design\n\n## Implementation Approach\n\nTest.\n",
            tasks_md="# Tasks\n\n- [ ] 1. Task one\n- [ ] 2. Task two\n",
            requirement_titles=["Core Feature"],
            requirement_count=1,
        )

        mock_write_result = WriteResult(
            success=True,
            feature_name=feature_name,
            spec_path=f".kiro/specs/{feature_name}/",
        )

        with patch("app.core.dev_task.generate_feature_name", new_callable=AsyncMock, return_value=feature_name), \
             patch("app.core.dev_task.resolve_unique_name", new_callable=AsyncMock, return_value=feature_name), \
             patch("app.core.dev_task.generate_specs", new_callable=AsyncMock, return_value=mock_specs), \
             patch("app.core.dev_task.write_specs_to_workspace", new_callable=AsyncMock, return_value=mock_write_result), \
             patch("app.core.dev_task.get_workspace_path", return_value=Path("/fake/workspace")):
            result_state = await handle_dev_task_node(state)

        # Assert the context stores the feature name
        assert "context" in result_state, "State must contain 'context' key"
        assert "last_spec_created" in result_state["context"], (
            f"State['context'] must contain 'last_spec_created' after successful processing. "
            f"Context: {result_state['context']}"
        )
        assert result_state["context"]["last_spec_created"] == feature_name, (
            f"Expected state['context']['last_spec_created'] == '{feature_name}', "
            f"got '{result_state['context'].get('last_spec_created')}'"
        )


# ============================================================
# PROPERTY 10: Confirmation response contains feature name, path, and summary
# ============================================================

# Feature: hermione-kiro-integration, Property 10: Confirmation response contains feature name, path, and summary
# Validates: Requirements 6.1, 6.2
class TestProperty10ConfirmationResponseContent:
    """Property 10: Confirmation response contains feature name, path, and summary.

    For any successful spec generation producing N requirements with titles T₁..Tₙ
    and feature name F, the response message SHALL contain: the feature name F,
    the relative path .kiro/specs/{F}/, and the requirement count N.
    """

    @given(
        feature_name=valid_feature_name,
        requirement_count=st.integers(min_value=1, max_value=5),
        user_message=st.text(
            alphabet=st.characters(whitelist_categories=("L", "Zs")),
            min_size=5,
            max_size=40,
        ),
    )
    @settings(max_examples=100, suppress_health_check=[HealthCheck.function_scoped_fixture])
    @pytest.mark.asyncio
    async def test_response_contains_name_path_and_count(self, feature_name, requirement_count, user_message):
        """Response must contain the feature name, the spec path, and requirement count.

        **Validates: Requirements 6.1, 6.2**
        """
        assume(len(user_message.strip()) > 0)

        state = _make_agent_state(user_message)

        # Generate random requirement titles
        titles = [f"Requirement Title {i + 1}" for i in range(requirement_count)]

        mock_specs = GeneratedSpecs(
            requirements_md="# Requirements\n\n## Introduction\n\nTest.\n",
            design_md="# Design\n\n## Implementation Approach\n\nTest.\n",
            tasks_md="# Tasks\n\n- [ ] 1. Task one\n- [ ] 2. Task two\n",
            requirement_titles=titles,
            requirement_count=requirement_count,
        )

        mock_write_result = WriteResult(
            success=True,
            feature_name=feature_name,
            spec_path=f".kiro/specs/{feature_name}/",
        )

        with patch("app.core.dev_task.generate_feature_name", new_callable=AsyncMock, return_value=feature_name), \
             patch("app.core.dev_task.resolve_unique_name", new_callable=AsyncMock, return_value=feature_name), \
             patch("app.core.dev_task.generate_specs", new_callable=AsyncMock, return_value=mock_specs), \
             patch("app.core.dev_task.write_specs_to_workspace", new_callable=AsyncMock, return_value=mock_write_result), \
             patch("app.core.dev_task.get_workspace_path", return_value=Path("/fake/workspace")):
            result_state = await handle_dev_task_node(state)

        response = result_state.get("response", "")
        assert response is not None, "Response must not be None after successful processing"

        # Assert response contains the feature name
        assert feature_name in response, (
            f"Response must contain the feature name '{feature_name}'. "
            f"Response: '{response}'"
        )

        # Assert response contains the relative spec path
        expected_path = f".kiro/specs/{feature_name}/"
        assert expected_path in response, (
            f"Response must contain the spec path '{expected_path}'. "
            f"Response: '{response}'"
        )

        # Assert response contains the requirement count
        assert str(requirement_count) in response, (
            f"Response must contain the requirement count '{requirement_count}'. "
            f"Response: '{response}'"
        )
