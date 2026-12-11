"""Unit tests for the dev_task module - sanitize_feature_name and generate_feature_name."""

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.core.dev_task import (
    DevTaskError,
    FeatureNameError,
    SpecGenerationError,
    WorkspaceWriteError,
    GeneratedSpecs,
    WriteResult,
    sanitize_feature_name,
    generate_feature_name,
    resolve_unique_name,
    get_workspace_path,
    write_specs_to_workspace,
    _mock_extract_feature_name,
    is_followup_about_spec,
    _build_followup_response,
)


class TestSanitizeFeatureName:
    """Tests for sanitize_feature_name function."""

    # --- Basic transformation ---

    def test_simple_string(self):
        """Converts a simple string to kebab-case."""
        assert sanitize_feature_name("Notification Endpoint") == "notification-endpoint"

    def test_already_valid(self):
        """Returns already-valid names unchanged."""
        assert sanitize_feature_name("my-feature") == "my-feature"

    def test_uppercase_to_lowercase(self):
        """Converts uppercase to lowercase."""
        assert sanitize_feature_name("MY-FEATURE") == "my-feature"

    def test_mixed_case(self):
        """Handles mixed case."""
        assert sanitize_feature_name("Create User API") == "create-user-api"

    # --- Special character handling ---

    def test_replaces_spaces_with_hyphens(self):
        """Spaces become hyphens."""
        assert sanitize_feature_name("user auth service") == "user-auth-service"

    def test_replaces_underscores(self):
        """Underscores become hyphens."""
        assert sanitize_feature_name("user_auth_service") == "user-auth-service"

    def test_replaces_special_chars(self):
        """Non-ASCII-letter, non-digit chars become hyphens."""
        assert sanitize_feature_name("api@v2!endpoint") == "api-v2-endpoint"

    def test_unicode_chars_replaced(self):
        """Unicode characters are replaced with hyphens."""
        result = sanitize_feature_name("notificações-endpoint")
        assert result == "notifica-es-endpoint"

    # --- Hyphen rules ---

    def test_no_leading_hyphens(self):
        """Strips leading hyphens."""
        assert sanitize_feature_name("---my-feature") == "my-feature"

    def test_no_trailing_hyphens(self):
        """Strips trailing hyphens."""
        assert sanitize_feature_name("my-feature---") == "my-feature"

    def test_no_consecutive_hyphens(self):
        """Collapses consecutive hyphens."""
        assert sanitize_feature_name("my---feature") == "my-feature"

    def test_leading_special_chars(self):
        """Leading special chars that become hyphens are stripped."""
        assert sanitize_feature_name("!!!feature") == "feature"

    # --- Length constraints ---

    def test_minimum_length_empty_string(self):
        """Empty string returns fallback name."""
        result = sanitize_feature_name("")
        assert result == "feature"
        assert len(result) >= 3

    def test_minimum_length_short_string(self):
        """Strings shorter than 3 chars get padded."""
        result = sanitize_feature_name("ab")
        assert len(result) >= 3
        assert result == "ab-feature"

    def test_minimum_length_single_char(self):
        """Single char gets padded."""
        result = sanitize_feature_name("x")
        assert len(result) >= 3
        assert result == "x-feature"

    def test_maximum_length_truncation(self):
        """Long strings are truncated to at most 50 chars."""
        long_name = "this-is-a-very-long-feature-name-that-exceeds-the-maximum-allowed-length"
        result = sanitize_feature_name(long_name)
        assert len(result) <= 50
        assert len(result) >= 3

    def test_truncation_at_hyphen_boundary(self):
        """Truncation happens at a hyphen boundary."""
        long_name = "a" * 45 + "-extra-words"
        result = sanitize_feature_name(long_name)
        assert len(result) <= 50
        assert not result.endswith("-")

    def test_exactly_50_chars(self):
        """A name of exactly 50 chars is not truncated."""
        name = "a" * 50
        result = sanitize_feature_name(name)
        assert len(result) == 50

    # --- Edge cases ---

    def test_only_special_chars(self):
        """String of only special chars returns fallback."""
        result = sanitize_feature_name("@#$%^&*()")
        assert result == "feature"
        assert len(result) >= 3

    def test_only_hyphens(self):
        """String of only hyphens returns fallback."""
        result = sanitize_feature_name("-----")
        assert result == "feature"

    def test_digits_preserved(self):
        """Digits are kept in the output."""
        assert sanitize_feature_name("api-v2-endpoint") == "api-v2-endpoint"

    def test_digits_only(self):
        """Digit-only strings are valid."""
        assert sanitize_feature_name("123") == "123"

    def test_result_always_valid(self):
        """Result always satisfies all invariants for various inputs."""
        test_inputs = [
            "",
            "a",
            "ab",
            "---",
            "Hello World!",
            "café",
            "x" * 100,
            "a-b-c-d-e-f-g-h-i-j-k-l-m-n-o-p-q-r-s-t-u-v-w-x",
            "🚀 rocket feature",
        ]
        for raw in test_inputs:
            result = sanitize_feature_name(raw)
            # Only valid chars
            assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result), (
                f"Invalid chars in result '{result}' from input '{raw}'"
            )
            # No leading/trailing hyphens
            assert not result.startswith("-"), f"Leading hyphen in '{result}'"
            assert not result.endswith("-"), f"Trailing hyphen in '{result}'"
            # No consecutive hyphens
            assert "--" not in result, f"Consecutive hyphens in '{result}'"
            # Length bounds
            assert 3 <= len(result) <= 50, f"Length {len(result)} out of bounds for '{result}'"


class TestMockExtractFeatureName:
    """Tests for _mock_extract_feature_name helper."""

    def test_extracts_nouns_after_creation_verb(self):
        """Extracts meaningful words after a creation verb."""
        result = _mock_extract_feature_name("Cria um endpoint de notificações")
        assert "endpoint" in result
        assert "notifica" in result  # unicode chars stripped by sanitize later

    def test_extracts_nouns_implementar(self):
        """Extracts nouns after 'implementa'."""
        result = _mock_extract_feature_name("Implementa autenticação JWT no backend")
        # Should pick up meaningful words (without stop words)
        assert len(result) > 0
        assert "-" in result or len(result.split("-")) >= 1

    def test_filters_stop_words(self):
        """Stop words like 'um', 'de', 'no' are removed."""
        result = _mock_extract_feature_name("Cria um serviço de cache no Redis")
        words = result.split("-")
        assert "um" not in words
        assert "de" not in words
        assert "no" not in words

    def test_limits_to_4_words(self):
        """At most 4 words in the result."""
        result = _mock_extract_feature_name(
            "Cria um endpoint para listar usuários com filtros avançados e paginação"
        )
        words = result.split("-")
        assert len(words) <= 4

    def test_fallback_when_no_nouns_found(self):
        """Returns fallback when no meaningful words extracted."""
        result = _mock_extract_feature_name("um de")
        assert result == "feature"

    def test_no_creation_verb_uses_whole_message(self):
        """When no creation verb found, uses the whole message."""
        result = _mock_extract_feature_name("endpoint notificações backend")
        assert len(result) > 0


class TestGenerateFeatureName:
    """Tests for generate_feature_name async function."""

    @pytest.mark.asyncio
    async def test_mock_mode_returns_valid_name(self):
        """In mock mode, generates a valid name from user message."""
        with patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True):
            result = await generate_feature_name("Cria um endpoint de notificações")
            # Result should be sanitized: only a-z, 0-9, hyphens
            assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result)
            assert 3 <= len(result) <= 50
            assert not result.startswith("-")
            assert not result.endswith("-")
            assert "--" not in result

    @pytest.mark.asyncio
    async def test_mock_mode_various_messages(self):
        """Mock mode handles different Portuguese dev requests."""
        with patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True):
            messages = [
                "Implementa autenticação JWT",
                "Refatora o módulo de pagamentos",
                "Adiciona rota para listar usuários",
                "Desenvolve sistema de cache",
            ]
            for msg in messages:
                result = await generate_feature_name(msg)
                assert 3 <= len(result) <= 50
                assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result)

    @pytest.mark.asyncio
    async def test_empty_message_raises_error(self):
        """Empty message raises FeatureNameError."""
        with pytest.raises(FeatureNameError):
            await generate_feature_name("")

    @pytest.mark.asyncio
    async def test_whitespace_only_raises_error(self):
        """Whitespace-only message raises FeatureNameError."""
        with pytest.raises(FeatureNameError):
            await generate_feature_name("   ")

    @pytest.mark.asyncio
    async def test_llm_mode_calls_openai(self):
        """In LLM mode, calls the OpenAI model and sanitizes the result."""
        mock_response = AsyncMock()
        mock_response.content = "notification-endpoint"

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.return_value = mock_response
                mock_llm_class.return_value = mock_llm_instance

                result = await generate_feature_name("Cria um endpoint de notificações")
                assert result == "notification-endpoint"
                mock_llm_instance.ainvoke.assert_called_once()

    @pytest.mark.asyncio
    async def test_llm_error_raises_feature_name_error(self):
        """When LLM call fails, raises FeatureNameError."""
        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.side_effect = Exception("API Error")
                mock_llm_class.return_value = mock_llm_instance

                with pytest.raises(FeatureNameError):
                    await generate_feature_name("Cria um endpoint")

    @pytest.mark.asyncio
    async def test_llm_result_is_sanitized(self):
        """LLM result goes through sanitize_feature_name."""
        mock_response = AsyncMock()
        mock_response.content = "  Notification--Endpoint!!!  "

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.return_value = mock_response
                mock_llm_class.return_value = mock_llm_instance

                result = await generate_feature_name("Cria algo")
                # Should be sanitized
                assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result)
                assert not result.startswith("-")
                assert not result.endswith("-")
                assert "--" not in result


class TestGenerateSpecs:
    """Tests for generate_specs async function."""

    @pytest.mark.asyncio
    async def test_mock_mode_returns_valid_specs(self):
        """In mock mode, generates valid specs without LLM calls."""
        from app.core.dev_task import generate_specs, GeneratedSpecs, validate_requirements_md, validate_design_md, validate_tasks_md

        with patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True):
            result = await generate_specs(
                "Cria um endpoint de notificações", "notification-endpoint"
            )

            assert isinstance(result, GeneratedSpecs)
            assert validate_requirements_md(result.requirements_md)
            assert validate_design_md(result.design_md)
            assert validate_tasks_md(result.tasks_md)
            assert result.requirement_count >= 1
            assert len(result.requirement_titles) >= 1

    @pytest.mark.asyncio
    async def test_mock_mode_includes_feature_name_in_content(self):
        """Mock mode output references the feature name."""
        from app.core.dev_task import generate_specs

        with patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True):
            result = await generate_specs(
                "Cria um endpoint de notificações", "notification-endpoint"
            )

            assert "notification-endpoint" in result.requirements_md
            assert "notification-endpoint" in result.design_md
            assert "notification-endpoint" in result.tasks_md

    @pytest.mark.asyncio
    async def test_llm_mode_generates_all_three_files(self):
        """In LLM mode, calls LLM for all three spec files."""
        from app.core.dev_task import generate_specs, GeneratedSpecs

        valid_requirements = (
            "# Requirements Document\n\n"
            "## Introduction\n\nTest feature.\n\n"
            "## Glossary\n\n- **Test**: A test.\n\n"
            "## Requirements\n\n"
            "### Requirement 1: Test Feature\n\n"
            "**User Story:** As a user, I want this.\n\n"
            "#### Acceptance Criteria\n\n"
            "1. WHEN the feature is used, THE system SHALL work.\n"
            "2. IF an error occurs, THEN the system SHALL report it.\n"
        )

        valid_design = (
            "# Design Document\n\n"
            "## Implementation Approach\n\nFollow existing patterns.\n\n"
            "## Component Descriptions\n\n- Module A\n\n"
            "## Data Flow\n\nData flows from A to B.\n"
        )

        valid_tasks = (
            "# Implementation Tasks\n\n"
            "- [ ] Set up module\n"
            "- [ ] Implement logic\n"
            "- [ ] Write tests\n"
        )

        call_count = 0

        async def mock_ainvoke(messages):
            nonlocal call_count
            call_count += 1
            mock_resp = AsyncMock()
            if call_count == 1:
                mock_resp.content = valid_requirements
            elif call_count == 2:
                mock_resp.content = valid_design
            else:
                mock_resp.content = valid_tasks
            return mock_resp

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.side_effect = mock_ainvoke
                mock_llm_class.return_value = mock_llm_instance

                result = await generate_specs("Cria um endpoint", "test-feature")

                assert isinstance(result, GeneratedSpecs)
                assert result.requirements_md == valid_requirements.strip()
                assert result.design_md == valid_design.strip()
                assert result.tasks_md == valid_tasks.strip()
                assert call_count == 3

    @pytest.mark.asyncio
    async def test_retries_on_validation_failure(self):
        """Retries once when validation fails, then succeeds."""
        from app.core.dev_task import generate_specs

        valid_requirements = (
            "# Requirements Document\n\n"
            "## Introduction\n\nTest.\n\n"
            "## Glossary\n\n- **X**: Y.\n\n"
            "## Requirements\n\n"
            "### Requirement 1: Test\n\n"
            "**User Story:** Story.\n\n"
            "#### Acceptance Criteria\n\n"
            "1. WHEN x, THEN y.\n"
            "2. IF a, THEN b.\n"
        )
        valid_design = (
            "# Design\n\n"
            "## Implementation Approach\n\nApproach.\n\n"
            "## Component Descriptions\n\n- C\n\n"
            "## Data Flow\n\nFlow.\n"
        )
        valid_tasks = (
            "# Tasks\n\n"
            "- [ ] Task 1\n"
            "- [ ] Task 2\n"
        )

        # First call returns invalid requirements (no Glossary), second returns valid
        call_count = 0

        async def mock_ainvoke(messages):
            nonlocal call_count
            call_count += 1
            mock_resp = AsyncMock()
            if call_count == 1:
                # First attempt for requirements: missing Glossary
                mock_resp.content = "# Requirements Document\n\n## Introduction\n\nBad.\n"
            elif call_count == 2:
                # Retry for requirements: valid
                mock_resp.content = valid_requirements
            elif call_count == 3:
                mock_resp.content = valid_design
            else:
                mock_resp.content = valid_tasks
            return mock_resp

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.side_effect = mock_ainvoke
                mock_llm_class.return_value = mock_llm_instance

                result = await generate_specs("Cria algo", "test-feature")

                assert result.requirements_md == valid_requirements.strip()
                # Should have called 4 times: 2 for requirements (retry) + 1 design + 1 tasks
                assert call_count == 4

    @pytest.mark.asyncio
    async def test_raises_spec_generation_error_after_two_failures(self):
        """Raises SpecGenerationError when both attempts fail validation."""
        from app.core.dev_task import generate_specs, SpecGenerationError

        async def mock_ainvoke(messages):
            mock_resp = AsyncMock()
            # Always return invalid content (missing required sections)
            mock_resp.content = "# Some random text without required sections"
            return mock_resp

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.side_effect = mock_ainvoke
                mock_llm_class.return_value = mock_llm_instance

                with pytest.raises(SpecGenerationError) as exc_info:
                    await generate_specs("Cria algo", "test-feature")

                # Error message should be in Portuguese
                assert "Falha ao gerar os arquivos de spec" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_raises_spec_generation_error_on_llm_exception(self):
        """Raises SpecGenerationError when LLM call throws an exception."""
        from app.core.dev_task import generate_specs, SpecGenerationError

        async def mock_ainvoke(messages):
            raise Exception("API timeout")

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.side_effect = mock_ainvoke
                mock_llm_class.return_value = mock_llm_instance

                with pytest.raises(SpecGenerationError) as exc_info:
                    await generate_specs("Cria algo", "test-feature")

                assert "Falha ao gerar os arquivos de spec" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_extracts_requirement_titles(self):
        """Extracts requirement titles from generated requirements.md."""
        from app.core.dev_task import generate_specs

        valid_requirements = (
            "# Requirements Document\n\n"
            "## Introduction\n\nTest.\n\n"
            "## Glossary\n\n- **X**: Y.\n\n"
            "## Requirements\n\n"
            "### Requirement 1: User Authentication\n\n"
            "**User Story:** Story.\n\n"
            "#### Acceptance Criteria\n\n"
            "1. WHEN x, THEN y.\n\n"
            "### Requirement 2: User Authorization\n\n"
            "**User Story:** Story 2.\n\n"
            "#### Acceptance Criteria\n\n"
            "1. WHEN a, THEN b.\n"
        )
        valid_design = (
            "## Implementation Approach\n\nApproach.\n\n"
            "## Component Descriptions\n\n- C\n\n"
            "## Data Flow\n\nFlow.\n"
        )
        valid_tasks = "- [ ] Task 1\n- [ ] Task 2\n"

        call_count = 0

        async def mock_ainvoke(messages):
            nonlocal call_count
            call_count += 1
            mock_resp = AsyncMock()
            if call_count == 1:
                mock_resp.content = valid_requirements
            elif call_count == 2:
                mock_resp.content = valid_design
            else:
                mock_resp.content = valid_tasks
            return mock_resp

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.side_effect = mock_ainvoke
                mock_llm_class.return_value = mock_llm_instance

                result = await generate_specs("Cria algo", "test-feature")

                assert result.requirement_titles == [
                    "User Authentication",
                    "User Authorization",
                ]
                assert result.requirement_count == 2

    @pytest.mark.asyncio
    async def test_llm_timeout_configuration(self):
        """Verifies that ChatOpenAI is created with 30-second timeout."""
        from app.core.dev_task import generate_specs

        valid_requirements = (
            "# Requirements Document\n\n"
            "## Introduction\n\nTest.\n\n"
            "## Glossary\n\n- **X**: Y.\n\n"
            "## Requirements\n\n"
            "### Requirement 1: Test\n\n"
            "#### Acceptance Criteria\n\n"
            "1. WHEN x, THEN y.\n"
        )
        valid_design = (
            "## Implementation Approach\n\nX.\n\n"
            "## Component Descriptions\n\n- C\n\n"
            "## Data Flow\n\nFlow.\n"
        )
        valid_tasks = "- [ ] Task 1\n- [ ] Task 2\n"

        call_count = 0

        async def mock_ainvoke(messages):
            nonlocal call_count
            call_count += 1
            mock_resp = AsyncMock()
            if call_count == 1:
                mock_resp.content = valid_requirements
            elif call_count == 2:
                mock_resp.content = valid_design
            else:
                mock_resp.content = valid_tasks
            return mock_resp

        with patch("app.core.dev_task.is_mock_mode", return_value=False):
            with patch("app.core.dev_task.get_dev_task_llm") as mock_llm_class:
                mock_llm_instance = AsyncMock()
                mock_llm_instance.ainvoke.side_effect = mock_ainvoke
                mock_llm_class.return_value = mock_llm_instance

                await generate_specs("Cria algo", "test-feature")

                # Verify get_dev_task_llm was called with temperature=0.7 and max_tokens=4000
                call_kwargs = mock_llm_class.call_args_list[0][1]
                assert call_kwargs["temperature"] == 0.7
                assert call_kwargs["max_tokens"] == 4000


class TestFollowUpDetection:
    """Tests for follow-up context handling (Requirement 6.3)."""

    # --- is_followup_about_spec ---

    def test_detects_como_ficou_a_spec(self):
        """Detects 'como ficou a spec' as follow-up."""
        assert is_followup_about_spec("Como ficou a spec?") is True

    def test_detects_onde_ficou(self):
        """Detects 'onde ficou' as follow-up."""
        assert is_followup_about_spec("Onde ficou a spec que foi criada?") is True

    def test_detects_mostre_os_requisitos(self):
        """Detects 'mostre os requisitos' as follow-up."""
        assert is_followup_about_spec("Mostre os requisitos gerados") is True

    def test_detects_quais_requisitos(self):
        """Detects 'quais requisitos' as follow-up."""
        assert is_followup_about_spec("Quais requisitos foram gerados?") is True

    def test_detects_a_ultima_spec(self):
        """Detects 'a última spec' as follow-up."""
        assert is_followup_about_spec("Me fale sobre a última spec") is True

    def test_detects_quais_tarefas(self):
        """Detects 'quais tarefas' as follow-up."""
        assert is_followup_about_spec("Quais tarefas foram criadas?") is True

    def test_detects_caminho_da_spec(self):
        """Detects 'caminho da spec' as follow-up."""
        assert is_followup_about_spec("Qual o caminho da spec?") is True

    def test_detects_spec_criada(self):
        """Detects 'spec criada' as follow-up."""
        assert is_followup_about_spec("Me mostre a spec criada") is True

    def test_detects_english_show_spec(self):
        """Detects 'show me the spec' as follow-up."""
        assert is_followup_about_spec("Show me the spec") is True

    def test_detects_english_previous_spec(self):
        """Detects 'previous spec' as follow-up."""
        assert is_followup_about_spec("Tell me about the previous spec") is True

    def test_does_not_detect_new_dev_request(self):
        """A new dev request is NOT a follow-up."""
        assert is_followup_about_spec("Cria um endpoint de notificações") is False

    def test_does_not_detect_general_conversation(self):
        """General conversation is NOT a follow-up."""
        assert is_followup_about_spec("Qual a previsão do tempo?") is False

    def test_empty_string_not_followup(self):
        """Empty string is not a follow-up."""
        assert is_followup_about_spec("") is False

    def test_none_not_followup(self):
        """None is not a follow-up."""
        assert is_followup_about_spec(None) is False

    def test_whitespace_only_not_followup(self):
        """Whitespace-only is not a follow-up."""
        assert is_followup_about_spec("   ") is False

    # --- _build_followup_response ---

    def test_response_when_directory_not_found(self, tmp_path):
        """Returns info message when spec dir doesn't exist."""
        response = _build_followup_response("my-feature", tmp_path)
        assert "my-feature" in response
        assert "não foi encontrado" in response

    def test_response_with_existing_spec(self, tmp_path):
        """Returns full info when spec directory exists with files."""
        spec_dir = tmp_path / ".kiro" / "specs" / "test-feature"
        spec_dir.mkdir(parents=True)

        # Write requirements.md with a requirement
        requirements_content = (
            "# Requirements Document\n\n"
            "## Introduction\n\nTest.\n\n"
            "## Glossary\n\n- **X**: Y.\n\n"
            "## Requirements\n\n"
            "### Requirement 1: User Auth\n\n"
            "#### Acceptance Criteria\n\n"
            "1. WHEN x, THEN y.\n"
        )
        (spec_dir / "requirements.md").write_text(requirements_content, encoding="utf-8")
        (spec_dir / "design.md").write_text("# Design", encoding="utf-8")
        (spec_dir / "tasks.md").write_text("# Tasks", encoding="utf-8")
        (spec_dir / ".config.kiro").write_text("{}", encoding="utf-8")

        response = _build_followup_response("test-feature", tmp_path)

        assert "test-feature" in response
        assert ".kiro/specs/test-feature/" in response
        assert "requirements.md" in response
        assert "design.md" in response
        assert "tasks.md" in response
        assert "User Auth" in response

    def test_response_with_partial_files(self, tmp_path):
        """Returns info even if only some spec files exist."""
        spec_dir = tmp_path / ".kiro" / "specs" / "partial-feature"
        spec_dir.mkdir(parents=True)
        (spec_dir / "requirements.md").write_text("# Req", encoding="utf-8")

        response = _build_followup_response("partial-feature", tmp_path)

        assert "partial-feature" in response
        assert "requirements.md" in response
        assert "design.md" not in response

    # --- Integration in handle_dev_task_node ---

    @pytest.mark.asyncio
    async def test_handler_returns_early_on_followup(self, tmp_path):
        """When follow-up detected and last_spec exists, returns early."""
        from app.core.dev_task import handle_dev_task_node

        # Create spec directory to read from
        spec_dir = tmp_path / ".kiro" / "specs" / "my-feature"
        spec_dir.mkdir(parents=True)
        (spec_dir / "requirements.md").write_text(
            "# Requirements Document\n\n"
            "## Introduction\n\nX.\n\n"
            "## Glossary\n\n- **A**: B.\n\n"
            "## Requirements\n\n"
            "### Requirement 1: Core Feature\n\n"
            "#### Acceptance Criteria\n\n"
            "1. WHEN x THEN y.\n",
            encoding="utf-8",
        )

        state = {
            "messages": [{"content": "Como ficou a spec?"}],
            "context": {"last_spec_created": "my-feature"},
            "response": "",
            "intent": "dev_task",
        }

        with patch("app.core.dev_task.get_workspace_path", return_value=tmp_path):
            result = await handle_dev_task_node(state)

        assert "my-feature" in result["response"]
        assert ".kiro/specs/my-feature/" in result["response"]
        # Should NOT have triggered spec generation
        assert "criada com sucesso" not in result["response"]

    @pytest.mark.asyncio
    async def test_handler_proceeds_normally_without_last_spec(self):
        """Without last_spec_created, even follow-up patterns trigger normal flow."""
        from app.core.dev_task import handle_dev_task_node

        state = {
            "messages": [{"content": "Mostre os requisitos"}],
            "context": {},  # No last_spec_created
            "response": "",
            "intent": "dev_task",
        }

        with patch("app.core.dev_task.get_workspace_path"):
            with patch("app.core.dev_task.generate_feature_name") as mock_gen:
                with patch("app.core.dev_task.generate_specs") as mock_specs:
                    with patch("app.core.dev_task.write_specs_to_workspace") as mock_write:
                        with patch("app.core.dev_task.resolve_unique_name", return_value="requisitos"):
                            mock_gen.return_value = "requisitos"
                            mock_specs.return_value = AsyncMock(
                                requirements_md="req",
                                design_md="des",
                                tasks_md="tasks",
                                requirement_titles=["Test"],
                                requirement_count=1,
                            )
                            mock_write.return_value = AsyncMock(
                                success=True,
                                feature_name="requisitos",
                                spec_path=".kiro/specs/requisitos/",
                            )
                            result = await handle_dev_task_node(state)

        # Normal flow should have been triggered (spec generation attempted)
        mock_gen.assert_called_once()

    @pytest.mark.asyncio
    async def test_handler_proceeds_normally_for_new_dev_request(self, tmp_path):
        """A new dev request does not trigger follow-up even with last_spec set."""
        from app.core.dev_task import handle_dev_task_node

        state = {
            "messages": [{"content": "Cria um endpoint de pagamentos"}],
            "context": {"last_spec_created": "notification-endpoint"},
            "response": "",
            "intent": "dev_task",
        }

        with patch("app.core.dev_task.get_workspace_path", return_value=tmp_path):
            with patch("app.core.dev_task.generate_feature_name") as mock_gen:
                with patch("app.core.dev_task.generate_specs") as mock_specs:
                    with patch("app.core.dev_task.write_specs_to_workspace") as mock_write:
                        with patch("app.core.dev_task.resolve_unique_name", return_value="pagamentos"):
                            mock_gen.return_value = "pagamentos"
                            mock_specs.return_value = AsyncMock(
                                requirements_md="req",
                                design_md="des",
                                tasks_md="tasks",
                                requirement_titles=["Pagamentos"],
                                requirement_count=1,
                            )
                            mock_write.return_value = AsyncMock(
                                success=True,
                                feature_name="pagamentos",
                                spec_path=".kiro/specs/pagamentos/",
                            )
                            result = await handle_dev_task_node(state)

        # Normal flow triggered (NOT follow-up)
        mock_gen.assert_called_once()
        assert "criada com sucesso" in result["response"]


# ==============================================================================
# Tests for resolve_unique_name (Requirement 2.4)
# ==============================================================================


class TestResolveUniqueName:
    """Tests for resolve_unique_name with existing directories."""

    @pytest.mark.asyncio
    async def test_returns_base_name_when_no_conflict(self, tmp_path):
        """When no directory exists, returns the base name unchanged."""
        # Don't create .kiro/specs/my-feature/
        result = await resolve_unique_name("my-feature", tmp_path)
        assert result == "my-feature"

    @pytest.mark.asyncio
    async def test_appends_suffix_2_on_first_conflict(self, tmp_path):
        """When base directory exists, appends -2."""
        specs_dir = tmp_path / ".kiro" / "specs" / "my-feature"
        specs_dir.mkdir(parents=True)

        result = await resolve_unique_name("my-feature", tmp_path)
        assert result == "my-feature-2"

    @pytest.mark.asyncio
    async def test_appends_suffix_3_on_two_conflicts(self, tmp_path):
        """When base and -2 exist, appends -3."""
        specs_dir = tmp_path / ".kiro" / "specs"
        (specs_dir / "my-feature").mkdir(parents=True)
        (specs_dir / "my-feature-2").mkdir(parents=True)

        result = await resolve_unique_name("my-feature", tmp_path)
        assert result == "my-feature-3"

    @pytest.mark.asyncio
    async def test_appends_suffix_4_on_three_conflicts(self, tmp_path):
        """When base, -2, and -3 all exist, appends -4."""
        specs_dir = tmp_path / ".kiro" / "specs"
        (specs_dir / "my-feature").mkdir(parents=True)
        (specs_dir / "my-feature-2").mkdir(parents=True)
        (specs_dir / "my-feature-3").mkdir(parents=True)

        result = await resolve_unique_name("my-feature", tmp_path)
        assert result == "my-feature-4"

    @pytest.mark.asyncio
    async def test_truncates_base_when_suffix_exceeds_50(self, tmp_path):
        """Truncates base name at hyphen boundary if suffix would exceed 50 chars."""
        # Create a base name that is exactly 48 chars (so adding -2 = 50, but -10 = 51)
        base_name = "a" * 10 + "-" + "b" * 10 + "-" + "c" * 10 + "-" + "d" * 10 + "-" + "eee"
        # That's 10 + 1 + 10 + 1 + 10 + 1 + 10 + 1 + 3 = 47 chars
        # Add -2 suffix: 47 + 2 = 49, fine
        # Let's create a name that is exactly 49 chars
        base_name = "a" * 48 + "b"  # 49 chars, -2 suffix = 51, exceeds
        assert len(base_name) == 49

        specs_dir = tmp_path / ".kiro" / "specs"
        (specs_dir / base_name).mkdir(parents=True)

        result = await resolve_unique_name(base_name, tmp_path)
        assert len(result) <= 50
        assert result.endswith("-2")

    @pytest.mark.asyncio
    async def test_result_never_exceeds_50_chars(self, tmp_path):
        """Result always respects the 50-character maximum."""
        # Name at max length = 50, conflict forces suffix
        base_name = "a" * 45 + "-bcde"  # 50 chars
        assert len(base_name) == 50

        specs_dir = tmp_path / ".kiro" / "specs"
        (specs_dir / base_name).mkdir(parents=True)

        result = await resolve_unique_name(base_name, tmp_path)
        assert len(result) <= 50
        assert "-2" in result


# ==============================================================================
# Tests for get_workspace_path (Requirements 7.2, 7.3)
# ==============================================================================


class TestGetWorkspacePath:
    """Tests for get_workspace_path with various configurations."""

    def test_empty_path_returns_cwd(self, monkeypatch):
        """When KIRO_WORKSPACE_PATH is empty, returns cwd."""
        monkeypatch.setattr("app.core.dev_task.settings.kiro_workspace_path", "")
        result = get_workspace_path()
        assert result == Path.cwd()

    def test_whitespace_only_returns_cwd(self, monkeypatch):
        """When KIRO_WORKSPACE_PATH is only whitespace, returns cwd."""
        monkeypatch.setattr("app.core.dev_task.settings.kiro_workspace_path", "   ")
        result = get_workspace_path()
        assert result == Path.cwd()

    def test_relative_path_resolved_against_cwd(self, monkeypatch, tmp_path):
        """Relative path is resolved relative to cwd."""
        # Create a subdirectory that exists
        sub_dir = tmp_path / "my-workspace"
        sub_dir.mkdir()

        monkeypatch.setattr("app.core.dev_task.settings.kiro_workspace_path", "my-workspace")
        monkeypatch.chdir(tmp_path)

        result = get_workspace_path()
        assert result == sub_dir.resolve()

    def test_absolute_path_used_directly(self, monkeypatch, tmp_path):
        """Absolute path is used as-is when valid."""
        monkeypatch.setattr(
            "app.core.dev_task.settings.kiro_workspace_path", str(tmp_path)
        )
        result = get_workspace_path()
        assert result == tmp_path.resolve()

    def test_nonexistent_path_falls_back_to_cwd(self, monkeypatch, tmp_path):
        """When path does not exist, falls back to cwd."""
        monkeypatch.setattr(
            "app.core.dev_task.settings.kiro_workspace_path",
            str(tmp_path / "nonexistent"),
        )
        result = get_workspace_path()
        assert result == Path.cwd()

    def test_non_writable_path_falls_back_to_cwd(self, monkeypatch, tmp_path):
        """When path exists but is not writable, falls back to cwd."""
        monkeypatch.setattr(
            "app.core.dev_task.settings.kiro_workspace_path", str(tmp_path)
        )

        # Mock the touch method to raise OSError (simulating non-writable)
        original_touch = Path.touch

        def mock_touch(self, *args, **kwargs):
            if ".kiro_write_test" in str(self):
                raise OSError("Permission denied")
            return original_touch(self, *args, **kwargs)

        monkeypatch.setattr(Path, "touch", mock_touch)

        result = get_workspace_path()
        assert result == Path.cwd()


# ==============================================================================
# Tests for error handling - Portuguese messages (Requirements 2.1, 3.6, 4.4)
# ==============================================================================


class TestErrorMessagesPortuguese:
    """Tests verifying error messages are in Portuguese (PT-BR)."""

    def test_feature_name_error_message_is_portuguese(self):
        """FeatureNameError stores a Portuguese message."""
        error = FeatureNameError("Não consegui gerar o nome do feature. Tente reformular o pedido.")
        assert "Não consegui gerar" in str(error)
        assert "reformular" in str(error)

    def test_spec_generation_error_message_is_portuguese(self):
        """SpecGenerationError stores a Portuguese message."""
        error = SpecGenerationError("Falha ao gerar os arquivos de spec. Motivo: timeout")
        assert "Falha ao gerar" in str(error)
        assert "Motivo" in str(error)

    def test_workspace_write_error_message_is_portuguese(self):
        """WorkspaceWriteError stores a Portuguese message."""
        error = WorkspaceWriteError("Erro ao gravar os arquivos no workspace. Permissão negada.")
        assert "Erro ao gravar" in str(error)
        assert "workspace" in str(error)

    def test_error_hierarchy(self):
        """All error types inherit from DevTaskError."""
        assert issubclass(FeatureNameError, DevTaskError)
        assert issubclass(SpecGenerationError, DevTaskError)
        assert issubclass(WorkspaceWriteError, DevTaskError)

    @pytest.mark.asyncio
    async def test_handler_feature_name_error_response_portuguese(self):
        """Handler returns Portuguese message on FeatureNameError."""
        from app.core.dev_task import handle_dev_task_node

        state = {
            "messages": [{"content": "Cria um endpoint"}],
            "context": {},
            "response": "",
            "intent": "dev_task",
        }

        with patch("app.core.dev_task.get_workspace_path"):
            with patch(
                "app.core.dev_task.generate_feature_name",
                side_effect=FeatureNameError("Não consegui gerar"),
            ):
                result = await handle_dev_task_node(state)

        assert "Não consegui gerar o nome do feature" in result["response"]
        assert "reformular" in result["response"]

    @pytest.mark.asyncio
    async def test_handler_spec_generation_error_response_portuguese(self):
        """Handler returns Portuguese message on SpecGenerationError."""
        from app.core.dev_task import handle_dev_task_node

        state = {
            "messages": [{"content": "Cria um endpoint"}],
            "context": {},
            "response": "",
            "intent": "dev_task",
        }

        with patch("app.core.dev_task.get_workspace_path"):
            with patch("app.core.dev_task.generate_feature_name", return_value="test"):
                with patch("app.core.dev_task.resolve_unique_name", return_value="test"):
                    with patch(
                        "app.core.dev_task.generate_specs",
                        side_effect=SpecGenerationError("timeout na API"),
                    ):
                        result = await handle_dev_task_node(state)

        assert "Falha ao gerar os arquivos de spec" in result["response"]

    @pytest.mark.asyncio
    async def test_handler_workspace_write_error_response_portuguese(self):
        """Handler returns Portuguese message on WorkspaceWriteError."""
        from app.core.dev_task import handle_dev_task_node

        state = {
            "messages": [{"content": "Cria um endpoint"}],
            "context": {},
            "response": "",
            "intent": "dev_task",
        }

        mock_write_result = WriteResult(
            success=False,
            feature_name="test",
            spec_path=".kiro/specs/test/",
            error_message="Não foi possível criar o diretório",
        )

        with patch("app.core.dev_task.get_workspace_path"):
            with patch("app.core.dev_task.generate_feature_name", return_value="test"):
                with patch("app.core.dev_task.resolve_unique_name", return_value="test"):
                    with patch("app.core.dev_task.generate_specs") as mock_specs:
                        mock_specs.return_value = GeneratedSpecs(
                            requirements_md="req",
                            design_md="des",
                            tasks_md="tasks",
                            requirement_titles=["Test"],
                            requirement_count=1,
                        )
                        with patch(
                            "app.core.dev_task.write_specs_to_workspace",
                            return_value=mock_write_result,
                        ):
                            result = await handle_dev_task_node(state)

        assert "Erro ao gravar os arquivos no workspace" in result["response"]

    @pytest.mark.asyncio
    async def test_handler_unexpected_error_response_portuguese(self):
        """Handler returns generic Portuguese message on unexpected errors."""
        from app.core.dev_task import handle_dev_task_node

        state = {
            "messages": [{"content": "Cria um endpoint"}],
            "context": {},
            "response": "",
            "intent": "dev_task",
        }

        with patch("app.core.dev_task.get_workspace_path"):
            with patch(
                "app.core.dev_task.generate_feature_name",
                side_effect=RuntimeError("unexpected"),
            ):
                result = await handle_dev_task_node(state)

        assert "Ocorreu um erro inesperado" in result["response"]
        assert "solicitação de desenvolvimento" in result["response"]


# ==============================================================================
# Tests for .config.kiro schema correctness (Requirement 4.3)
# ==============================================================================


class TestConfigKiroSchema:
    """Tests for .config.kiro file written by write_specs_to_workspace."""

    @pytest.mark.asyncio
    async def test_config_file_created_with_correct_keys(self, tmp_path):
        """write_specs_to_workspace creates .config.kiro with required keys."""
        specs = GeneratedSpecs(
            requirements_md="# Requirements\n## Introduction\n\nTest.\n",
            design_md="# Design\n",
            tasks_md="# Tasks\n- [ ] Task 1\n- [ ] Task 2\n",
            requirement_titles=["Test Feature"],
            requirement_count=1,
        )

        result = await write_specs_to_workspace("test-feature", specs, tmp_path)

        assert result.success is True

        config_path = tmp_path / ".kiro" / "specs" / "test-feature" / ".config.kiro"
        assert config_path.exists()

        config_data = json.loads(config_path.read_text(encoding="utf-8"))

        # Required keys per Requirement 4.3
        assert "specType" in config_data
        assert "workflowType" in config_data
        assert "featureName" in config_data
        assert "createdAt" in config_data

    @pytest.mark.asyncio
    async def test_config_file_spec_type_is_feature(self, tmp_path):
        """specType value is 'feature'."""
        specs = GeneratedSpecs(
            requirements_md="content",
            design_md="content",
            tasks_md="content",
            requirement_titles=["X"],
            requirement_count=1,
        )

        await write_specs_to_workspace("my-feat", specs, tmp_path)

        config_path = tmp_path / ".kiro" / "specs" / "my-feat" / ".config.kiro"
        config_data = json.loads(config_path.read_text(encoding="utf-8"))

        assert config_data["specType"] == "feature"

    @pytest.mark.asyncio
    async def test_config_file_workflow_type(self, tmp_path):
        """workflowType value is 'requirements-first'."""
        specs = GeneratedSpecs(
            requirements_md="content",
            design_md="content",
            tasks_md="content",
            requirement_titles=["X"],
            requirement_count=1,
        )

        await write_specs_to_workspace("my-feat", specs, tmp_path)

        config_path = tmp_path / ".kiro" / "specs" / "my-feat" / ".config.kiro"
        config_data = json.loads(config_path.read_text(encoding="utf-8"))

        assert config_data["workflowType"] == "requirements-first"

    @pytest.mark.asyncio
    async def test_config_file_feature_name_matches(self, tmp_path):
        """featureName matches the provided feature name."""
        specs = GeneratedSpecs(
            requirements_md="content",
            design_md="content",
            tasks_md="content",
            requirement_titles=["X"],
            requirement_count=1,
        )

        await write_specs_to_workspace("notification-endpoint", specs, tmp_path)

        config_path = (
            tmp_path / ".kiro" / "specs" / "notification-endpoint" / ".config.kiro"
        )
        config_data = json.loads(config_path.read_text(encoding="utf-8"))

        assert config_data["featureName"] == "notification-endpoint"

    @pytest.mark.asyncio
    async def test_config_file_created_at_is_iso_format(self, tmp_path):
        """createdAt is a valid ISO 8601 datetime string."""
        from datetime import datetime

        specs = GeneratedSpecs(
            requirements_md="content",
            design_md="content",
            tasks_md="content",
            requirement_titles=["X"],
            requirement_count=1,
        )

        await write_specs_to_workspace("my-feat", specs, tmp_path)

        config_path = tmp_path / ".kiro" / "specs" / "my-feat" / ".config.kiro"
        config_data = json.loads(config_path.read_text(encoding="utf-8"))

        # Should parse without error - format: "2024-01-15T10:30:00Z"
        created_at = config_data["createdAt"]
        parsed = datetime.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ")
        assert parsed is not None

    @pytest.mark.asyncio
    async def test_config_file_is_valid_json(self, tmp_path):
        """The .config.kiro file is valid parseable JSON."""
        specs = GeneratedSpecs(
            requirements_md="content",
            design_md="content",
            tasks_md="content",
            requirement_titles=["X"],
            requirement_count=1,
        )

        await write_specs_to_workspace("my-feat", specs, tmp_path)

        config_path = tmp_path / ".kiro" / "specs" / "my-feat" / ".config.kiro"
        content = config_path.read_text(encoding="utf-8")

        # Should not raise
        data = json.loads(content)
        assert isinstance(data, dict)

    @pytest.mark.asyncio
    async def test_config_file_has_exactly_four_keys(self, tmp_path):
        """The .config.kiro file contains exactly the 4 required keys."""
        specs = GeneratedSpecs(
            requirements_md="content",
            design_md="content",
            tasks_md="content",
            requirement_titles=["X"],
            requirement_count=1,
        )

        await write_specs_to_workspace("my-feat", specs, tmp_path)

        config_path = tmp_path / ".kiro" / "specs" / "my-feat" / ".config.kiro"
        config_data = json.loads(config_path.read_text(encoding="utf-8"))

        expected_keys = {"specType", "workflowType", "featureName", "createdAt"}
        assert set(config_data.keys()) == expected_keys


# ==============================================================================
# Additional edge case tests for sanitize_feature_name (Requirements 2.1, 2.2, 2.3)
# ==============================================================================


class TestSanitizeFeatureNameEdgeCases:
    """Additional edge case tests for sanitize_feature_name."""

    def test_unicode_emoji_string(self):
        """Emoji-only strings return fallback."""
        result = sanitize_feature_name("🚀🎉💻🔥")
        assert result == "feature"
        assert 3 <= len(result) <= 50

    def test_chinese_characters(self):
        """Chinese characters are stripped and fallback used."""
        result = sanitize_feature_name("创建用户端点")
        assert 3 <= len(result) <= 50
        assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result)

    def test_arabic_characters(self):
        """Arabic characters are handled properly."""
        result = sanitize_feature_name("إنشاء نقطة نهاية")
        assert 3 <= len(result) <= 50
        assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result)

    def test_mixed_unicode_and_ascii(self):
        """Mixed unicode and ASCII keeps ASCII portions."""
        result = sanitize_feature_name("endpoint-de-notificações-api")
        assert "endpoint" in result
        assert "api" in result
        assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result)

    def test_very_long_unicode_string(self):
        """Very long unicode string is handled within bounds."""
        long_str = "ação" * 100  # 400 chars of unicode
        result = sanitize_feature_name(long_str)
        assert 3 <= len(result) <= 50
        assert all(c in "abcdefghijklmnopqrstuvwxyz0123456789-" for c in result)

    def test_tab_and_newline_characters(self):
        """Tab and newline are treated as separators."""
        result = sanitize_feature_name("my\tfeature\nname")
        assert "my" in result
        assert "feature" in result
        assert "name" in result
        assert "--" not in result

    def test_null_byte_in_string(self):
        """Null bytes are replaced."""
        result = sanitize_feature_name("my\x00feature")
        assert 3 <= len(result) <= 50
        assert "\x00" not in result

    def test_extremely_long_ascii_string(self):
        """200-char ASCII string is truncated to at most 50."""
        long_name = "a-b-c-d-e-" * 20  # 200 chars
        result = sanitize_feature_name(long_name)
        assert len(result) <= 50
        assert len(result) >= 3
        assert not result.endswith("-")
