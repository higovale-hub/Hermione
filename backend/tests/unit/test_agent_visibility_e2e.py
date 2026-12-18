"""End-to-end tests for Phase 5 (Card #10): Agent Action Visibility in App & Web Dashboard.

Verifies:
- Web dashboard static assets (`index.html`, `js/chat.js`, `js/integrations.js`, `js/app.js`, `js/api.js`)
  expose real-time tool chips (`tool_call`/`tool_result`), approval cards, and the Integrations & Audit view.
- WebSocket streaming emits `start` -> `tool_call` -> `tool_result` -> `chunk` -> `done` with `tool_calls`.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage
import pytest

from app.core.agent import process_message_stream
from app.core.llm_provider import LLMProvider


class TestWebDashboardVisibilityAssets:
    """Verify static Web dashboard includes tool chips, approval cards, and Integrations view."""

    STATIC_DIR = Path(__file__).resolve().parents[2] / "static"

    def test_index_html_has_integrations_nav_and_script(self):
        html = (self.STATIC_DIR / "index.html").read_text(encoding="utf-8")
        assert 'data-nav="integrations"' in html
        assert 'id="view-integrations"' in html
        assert '/js/integrations.js' in html

    def test_chat_js_handles_tool_call_tool_result_and_approvals(self):
        js = (self.STATIC_DIR / "js" / "chat.js").read_text(encoding="utf-8")
        assert "data.type === 'tool_call'" in js
        assert "data.type === 'tool_result'" in js
        assert "data.type === 'approval_required'" in js
        assert "appendToolStepChips" in js
        assert "appendApprovalCards" in js

    def test_integrations_js_covers_google_telegram_briefing_memory_and_audit(self):
        js = (self.STATIC_DIR / "js" / "integrations.js").read_text(encoding="utf-8")
        assert "/integrations/google/status" in js
        assert "/integrations/telegram/status" in js
        assert "/routines/morning-briefing" in js
        assert "/memories" in js
        assert "/actions/audit" in js

    def test_api_js_exposes_delete_method(self):
        js = (self.STATIC_DIR / "js" / "api.js").read_text(encoding="utf-8")
        assert "delete: del" in js


class TestRealtimeToolStreamVisibility:
    """Verify real-time streaming yields tool_call and tool_result events for UI chips."""

    @pytest.mark.asyncio
    async def test_stream_emits_tool_call_and_tool_result_before_done(self):
        class _ToolCapableMockLLM:
            supports_tool_calling = True
            provider_name = "mock-e2e"

            def __init__(self):
                self._calls = 0

            def bind_tools(self, tools):
                return self

            async def ainvoke(self, messages):
                self._calls += 1
                if self._calls == 1:
                    return AIMessage(
                        content="",
                        tool_calls=[
                            {
                                "id": "tc_vis_1",
                                "name": "calculate_math",
                                "args": {"expression": "15 * 3"},
                            }
                        ],
                    )
                return AIMessage(content="O resultado de 15 x 3 é 45!")

        mock_llm = _ToolCapableMockLLM()
        with (
            patch("app.core.agent.is_mock_mode", return_value=False),
            patch("app.core.agent._load_recent_context", new_callable=AsyncMock, return_value={"messages": []}),
            patch("app.core.identity.identify_person_node", new_callable=AsyncMock, side_effect=lambda s: s),
            patch("app.core.agent.classify_intent_node", new_callable=AsyncMock, side_effect=lambda s: {**s, "intent": "conversation"}),
            patch("app.core.agent._detect_personality_mode", new_callable=AsyncMock, return_value="nerd"),
            patch("app.core.context.store_context_node", new_callable=AsyncMock, side_effect=lambda s: s),
            patch("app.core.memory_service.retrieve_memory_context_for_prompt", new_callable=AsyncMock, return_value=""),
            patch("app.core.agent._get_conversation_llm", return_value=mock_llm),
        ):
            events = []
            async for ev in process_message_stream(
                message="Quanto é 15 vezes 3?",
                user_id="user-e2e",
                conversation_id="conv-e2e-vis",
            ):
                events.append(ev)

        types = [e["type"] for e in events]
        assert types[0] == "start"
        assert "tool_call" in types
        assert "tool_result" in types
        assert types[-1] == "done"

        tool_call_ev = next(e for e in events if e["type"] == "tool_call")
        tool_result_ev = next(e for e in events if e["type"] == "tool_result")
        done_ev = events[-1]

        assert tool_call_ev["tool"]["name"] == "calculate_math"
        assert tool_result_ev["tool"]["status"] == "success"
        assert len(done_ev["tool_calls"]) == 1
        assert "45" in done_ev["content"]
