"""Integration tests for the full Hermione-Kiro dev_task pipeline.

Tests end-to-end message processing, classification fallback, context
persistence, and multi-message flows using mock mode (no API key required).

Requirements validated: 1.5, 5.3, 5.5, 6.3
"""

import json
import asyncio
from pathlib import Path
from unittest.mock import patch, AsyncMock

import pytest

from app.core.agent import (
    AgentState,
    classify_intent_node,
    process_message,
    _build_graph,
)
from app.core.dev_task import handle_dev_task_node, get_workspace_path


# ============================================================
# HELPERS
# ============================================================


def _make_state(message: str, context: dict | None = None) -> AgentState:
    """Create a minimal AgentState for integration testing."""
    return AgentState(
        messages=[{"role": "user", "content": message}],
        intent=None,
        context=context or {},
        user_id="integration-test-user",
        conversation_id="integration-test-conv",
        response=None,
        person_id=None,
        person_name=None,
    )


# ============================================================
# TEST 1: End-to-end pipeline — send dev_task through full graph
# ============================================================


class TestEndToEndPipeline:
    """Test end-to-end: send a dev_task message through the full pipeline,
    verify spec files are written to disk.

    Validates: Requirement 5.3 (dev_task → handler → store edge)
    """

    @pytest.mark.asyncio
    async def test_dev_task_creates_spec_files_on_disk(self, tmp_path):
        """Send a dev_task message through the compiled graph, verify spec
        files are written to the tmp_path workspace.

        **Validates: Requirements 5.3**
        """
        workspace = tmp_path / "workspace"
        workspace.mkdir()

        message = "Cria um endpoint de notificações"

        # Build initial state (bypassing Redis/DB by mocking store + identity)
        initial_state: AgentState = {
            "messages": [{"role": "user", "content": message}],
            "intent": None,
            "context": {},
            "user_id": "test-user",
            "conversation_id": "test-conv-001",
            "response": None,
            "person_id": None,
            "person_name": None,
        }

        # Mock: mock mode active (no LLM calls), workspace path, store_context_node, identify_person_node
        async def noop_store(state):
            return state

        async def noop_identity(state):
            return state

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace), \
             patch("app.core.context.store_context_node", noop_store), \
             patch("app.core.identity.identify_person_node", noop_identity):

            # Rebuild the graph with our mocked nodes
            graph = _build_graph()
            final_state = await graph.ainvoke(initial_state)

        # Verify intent was classified as dev_task
        assert final_state["intent"] == "dev_task"

        # Verify response is a confirmation with feature name
        response = final_state.get("response", "")
        assert response is not None
        assert "criada com sucesso" in response

        # Extract feature name from context
        feature_name = final_state.get("context", {}).get("last_spec_created")
        assert feature_name is not None
        assert len(feature_name) >= 3

        # Verify spec directory and files exist on disk
        spec_dir = workspace / ".kiro" / "specs" / feature_name
        assert spec_dir.exists(), f"Spec directory {spec_dir} should exist"
        assert (spec_dir / "requirements.md").exists()
        assert (spec_dir / "design.md").exists()
        assert (spec_dir / "tasks.md").exists()
        assert (spec_dir / ".config.kiro").exists()

        # Verify .config.kiro content is valid JSON with expected keys
        config_content = (spec_dir / ".config.kiro").read_text(encoding="utf-8")
        config_data = json.loads(config_content)
        assert config_data["specType"] == "feature"
        assert config_data["workflowType"] == "requirements-first"
        assert config_data["featureName"] == feature_name
        assert "createdAt" in config_data

        # Verify response contains feature name and path
        assert feature_name in response
        assert f".kiro/specs/{feature_name}/" in response


# ============================================================
# TEST 2: Classification fallback on LLM timeout
# ============================================================


class TestClassificationFallback:
    """Test that the intent classifier defaults to 'conversation' when the
    LLM call raises an exception (timeout or error).

    Validates: Requirement 1.5
    """

    @pytest.mark.asyncio
    async def test_llm_timeout_defaults_to_conversation(self):
        """When the LLM raises a timeout, classification defaults to 'conversation'.

        **Validates: Requirements 1.5**
        """
        state = _make_state("Cria um endpoint de notificações")

        # Mock: NOT in mock mode (forces LLM path), but LLM raises timeout
        with patch("app.core.agent.is_mock_mode", return_value=False), \
             patch("app.core.dev_task.is_mock_mode", return_value=False), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=False), \
             patch("app.core.agent._get_llm") as mock_get_llm:
            # Simulate a timeout on the LLM ainvoke call
            mock_llm_instance = AsyncMock()
            mock_llm_instance.ainvoke.side_effect = TimeoutError("LLM request timed out after 5s")
            mock_get_llm.return_value = mock_llm_instance

            result = await classify_intent_node(state)

        assert result["intent"] == "conversation", (
            f"Expected 'conversation' on LLM timeout, got '{result['intent']}'"
        )

    @pytest.mark.asyncio
    async def test_llm_connection_error_defaults_to_conversation(self):
        """When the LLM raises a connection error, classification defaults to 'conversation'.

        **Validates: Requirements 1.5**
        """
        state = _make_state("Implementa autenticação JWT")

        with patch("app.core.agent.is_mock_mode", return_value=False), \
             patch("app.core.dev_task.is_mock_mode", return_value=False), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=False), \
             patch("app.core.agent._get_llm") as mock_get_llm:
            mock_llm_instance = AsyncMock()
            mock_llm_instance.ainvoke.side_effect = ConnectionError("Failed to connect to API")
            mock_get_llm.return_value = mock_llm_instance

            result = await classify_intent_node(state)

        assert result["intent"] == "conversation", (
            f"Expected 'conversation' on connection error, got '{result['intent']}'"
        )


# ============================================================
# TEST 3: Context persistence — last_spec_created stored
# ============================================================


class TestContextPersistence:
    """Test that handle_dev_task_node stores the generated feature name
    in state['context']['last_spec_created'] after processing.

    Validates: Requirement 5.5
    """

    @pytest.mark.asyncio
    async def test_last_spec_created_stored_after_handler(self, tmp_path):
        """After handle_dev_task_node runs, state['context']['last_spec_created'] is set.

        **Validates: Requirements 5.5**
        """
        workspace = tmp_path / "workspace"
        workspace.mkdir()

        state = _make_state("Cria um serviço de autenticação")

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace):
            result_state = await handle_dev_task_node(state)

        # Verify context contains last_spec_created
        assert "context" in result_state
        assert "last_spec_created" in result_state["context"]

        feature_name = result_state["context"]["last_spec_created"]
        assert feature_name is not None
        assert len(feature_name) >= 3
        # Verify the feature name is a valid kebab-case string
        assert feature_name == feature_name.lower()
        assert "--" not in feature_name
        assert not feature_name.startswith("-")
        assert not feature_name.endswith("-")

    @pytest.mark.asyncio
    async def test_last_spec_created_matches_directory_name(self, tmp_path):
        """The feature name in last_spec_created matches the actual created directory.

        **Validates: Requirements 5.5**
        """
        workspace = tmp_path / "workspace"
        workspace.mkdir()

        state = _make_state("Adiciona rota para listar usuários")

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace):
            result_state = await handle_dev_task_node(state)

        feature_name = result_state["context"]["last_spec_created"]

        # The directory should exist in the workspace
        spec_dir = workspace / ".kiro" / "specs" / feature_name
        assert spec_dir.exists(), (
            f"Expected spec directory at {spec_dir} to match last_spec_created"
        )


# ============================================================
# TEST 4: Two-message flow — create spec → follow-up question
# ============================================================


class TestTwoMessageFlow:
    """Test the two-message flow: first create a spec, then ask a follow-up
    question about it. The second response should reference the spec.

    Validates: Requirement 6.3
    """

    @pytest.mark.asyncio
    async def test_followup_references_created_spec(self, tmp_path):
        """First call creates a spec; second call with follow-up references it.

        **Validates: Requirements 6.3**
        """
        workspace = tmp_path / "workspace"
        workspace.mkdir()

        # --- First message: create a spec ---
        state1 = _make_state("Cria um endpoint de notificações")

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace):
            result_state1 = await handle_dev_task_node(state1)

        # Verify spec was created successfully
        assert "criada com sucesso" in result_state1.get("response", "")
        feature_name = result_state1["context"]["last_spec_created"]
        assert feature_name is not None

        # --- Second message: follow-up about the spec ---
        # Build state with context from first call
        state2 = _make_state(
            "como ficou a spec?",
            context={"last_spec_created": feature_name},
        )

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace):
            result_state2 = await handle_dev_task_node(state2)

        # Verify the follow-up response references the previously created spec
        response2 = result_state2.get("response", "")
        assert feature_name in response2, (
            f"Follow-up response should reference feature name '{feature_name}'. "
            f"Got: '{response2}'"
        )
        assert f".kiro/specs/{feature_name}/" in response2, (
            f"Follow-up response should include the spec path. Got: '{response2}'"
        )

    @pytest.mark.asyncio
    async def test_followup_without_previous_spec_creates_new(self, tmp_path):
        """A follow-up pattern without last_spec_created in context creates a new spec instead.

        **Validates: Requirements 6.3**
        """
        workspace = tmp_path / "workspace"
        workspace.mkdir()

        # Message looks like a follow-up but no spec was previously created
        # The handler should treat it as a fresh dev_task (no last_spec_created in context)
        state = _make_state("Cria um endpoint de notificações e mostra a spec")

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace):
            result_state = await handle_dev_task_node(state)

        # Should create a spec (not error out)
        response = result_state.get("response", "")
        assert "criada com sucesso" in response or "last_spec_created" in result_state.get("context", {})

    @pytest.mark.asyncio
    async def test_followup_lists_spec_files(self, tmp_path):
        """Follow-up response includes information about files in the spec directory.

        **Validates: Requirements 6.3**
        """
        workspace = tmp_path / "workspace"
        workspace.mkdir()

        # First: create a spec
        state1 = _make_state("Implementa um módulo de cache")

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace):
            result_state1 = await handle_dev_task_node(state1)

        feature_name = result_state1["context"]["last_spec_created"]

        # Second: ask about it
        state2 = _make_state(
            "mostra os requisitos da spec",
            context={"last_spec_created": feature_name},
        )

        with patch("app.core.agent.is_mock_mode", return_value=True), \
             patch("app.core.dev_task.is_mock_mode", return_value=True), \
             patch("app.core.mock_llm.is_mock_mode_active", return_value=True), \
             patch("app.core.dev_task.get_workspace_path", return_value=workspace):
            result_state2 = await handle_dev_task_node(state2)

        response2 = result_state2.get("response", "")

        # Should contain references to spec files
        assert "requirements.md" in response2 or "Requisito" in response2 or feature_name in response2, (
            f"Follow-up should reference spec content. Got: '{response2}'"
        )
