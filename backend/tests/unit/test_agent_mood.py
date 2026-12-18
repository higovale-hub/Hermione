"""Tests for Phase T12: Backend optional `mood` inference & AgentResponse/MessageResponse serialization."""

from __future__ import annotations

from app.api.conversation import MessageResponse
from app.core.agent import AgentResponse, infer_response_mood


class TestAgentMoodInference:
    def test_pending_approvals_triggers_thinking_mood(self):
        assert infer_response_mood("Confirme a ação", pending_approvals=[{"id": "1"}]) == "thinking"

    def test_multiple_tool_errors_triggers_angry_mood(self):
        mood = infer_response_mood(
            "Falha ao executar",
            tool_calls=[{"status": "error"}, {"status": "failed"}],
        )
        assert mood == "angry"

    def test_single_error_or_apology_triggers_sad_mood(self):
        assert infer_response_mood("Desculpe, não consegui encontrar.") == "sad"
        assert infer_response_mood("Ok", tool_calls=[{"status": "error"}]) == "sad"

    def test_success_confirmation_triggers_happy_mood(self):
        assert infer_response_mood("Pronto! Lembrete criado com sucesso ✅") == "happy"

    def test_neutral_default_and_response_serialization(self):
        assert infer_response_mood("A capital da França é Paris.") == "neutral"
        resp = AgentResponse(
            content="Tudo certo!",
            conversation_id="c-1",
            intent="conversation",
            mood="happy",
        )
        assert resp.model_dump()["mood"] == "happy"
        http_resp = MessageResponse(
            content="Tudo certo!",
            conversation_id="c-1",
            mood="happy",
        )
        assert http_resp.mood == "happy"
