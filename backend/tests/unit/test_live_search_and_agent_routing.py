"""Unit tests for live multi-source web search, date-aware prompts, and agentic routing."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.agent import _build_agent_tools_prompt, classify_intent_node
from app.core.calendar_tools import ListarEventosArgs, _handle_listar_eventos
from app.core.google_oauth import GoogleIntegrationError
from app.core.search import (
    SearchResult,
    _clean_search_query,
    _decode_ddg_url,
    _is_news_query,
    _parse_ddg_html_results,
    build_search_messages,
    handle_search_node,
    web_search,
)
from app.core.tool_registry import ToolContext


class TestQueryCleaningAndParsers:
    def test_clean_search_query_strips_pt_br_filler(self):
        assert (
            _clean_search_query("Olá Hermione, quais são as ultimas notícias do flamengo?")
            == "ultimas notícias do flamengo"
        )
        assert (
            _clean_search_query(
                "Busque na internet artigos relacionados a nutrição para compor sua base de dados"
            )
            == "artigos relacionados a nutrição"
        )

    def test_is_news_query_detects_recency_terms(self):
        assert _is_news_query("últimas notícias do Flamengo hoje") is True
        assert _is_news_query("o que é mitocôndria") is False

    def test_decode_ddg_url_extracts_real_destination(self):
        raw = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fge.globo.com%2Ffutebol%2Ftimes%2Fflamengo%2F&rut=abc"
        assert _decode_ddg_url(raw) == "https://ge.globo.com/futebol/times/flamengo/"

    def test_parse_ddg_html_results_extracts_titles_urls_snippets(self):
        sample_html = """
        <div class="result">
          <a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.com%2Fnutricao">Artigo <b>Nutrição</b> Clínica</a>
          <a class="result__snippet">Diretrizes atualizadas de proteína e fibras.</a>
        </div>
        """
        results = _parse_ddg_html_results(sample_html, max_results=5)
        assert len(results) == 1
        assert results[0].title == "Artigo Nutrição Clínica"
        assert results[0].url == "https://example.com/nutricao"
        assert "Diretrizes atualizadas" in results[0].snippet
        assert results[0].source == "duckduckgo_web"


class TestMultiSourceWebSearch:
    @pytest.mark.asyncio
    async def test_news_query_merges_google_news_and_ddg_web(self):
        gnews = [
            SearchResult(
                title="Flamengo vence amistoso",
                snippet="[18/12/2026] Detalhes do jogo.",
                url="https://news.example/1",
                source="google_news",
            )
        ]
        ddg_web = [
            SearchResult(
                title="Flamengo vence amistoso",
                snippet="Duplicado pelo mesmo URL",
                url="https://news.example/1",
                source="duckduckgo_web",
            ),
            SearchResult(
                title="GE Flamengo",
                snippet="Notícias atualizadas do Mengão.",
                url="https://ge.globo.com/flamengo",
                source="duckduckgo_web",
            ),
        ]

        with (
            patch("app.core.search.settings", MagicMock(tavily_api_key="")),
            patch("app.core.search._search_google_news_rss", new_callable=AsyncMock, return_value=gnews),
            patch("app.core.search._search_duckduckgo_html", new_callable=AsyncMock, return_value=ddg_web),
            patch("app.core.search._search_bing_news_rss", new_callable=AsyncMock, return_value=[]),
        ):
            results = await web_search("Olá Hermione, quais são as últimas notícias do Flamengo?", max_results=5)

        assert len(results) == 2
        assert results[0].source == "google_news"
        assert results[1].url == "https://ge.globo.com/flamengo"

    def test_build_search_messages_includes_current_date_and_forbids_2023_cutoff(self):
        msgs = build_search_messages(
            "Últimas notícias do Flamengo",
            [SearchResult(title="Flamengo", snippet="[18/12/2026] Novidades.", url="https://uol.com.br", source="google_news")],
        )
        system_text = msgs[0].content
        assert "DATA E HORA ATUAL:" in system_text
        assert "outubro de 2023" in system_text
        assert "NUNCA diga" in system_text

    @pytest.mark.asyncio
    async def test_handle_search_node_emits_tool_call_record(self):
        fake_results = [
            SearchResult(title="Notícia", snippet="Conteúdo atual", url="https://ex.com", source="google_news")
        ]
        state = {
            "messages": [{"role": "user", "content": "Quais as últimas notícias do Flamengo?"}],
            "intent": "search",
            "context": {},
            "user_id": "u1",
            "conversation_id": "c1",
        }
        with (
            patch("app.core.search.web_search", new_callable=AsyncMock, return_value=fake_results),
            patch("app.core.search.is_mock_mode", return_value=True),
        ):
            out = await handle_search_node(state)

        assert len(out["tool_calls"]) == 1
        assert out["tool_calls"][0]["name"] == "web_search"
        assert out["tool_calls"][0]["status"] == "success"


class TestAgenticRoutingAndAgendaFallback:
    @pytest.mark.asyncio
    async def test_research_to_knowledge_base_routes_to_conversation_react_loop(self):
        state = {
            "messages": [
                {
                    "role": "user",
                    "content": "Busque na internet artigos relacionados a nutrição para compor sua base de dados",
                }
            ],
            "intent": None,
            "context": {},
        }
        out = await classify_intent_node(state)
        assert out["intent"] == "conversation"

    @pytest.mark.asyncio
    async def test_agenda_query_routes_to_conversation_react_loop(self):
        state = {
            "messages": [{"role": "user", "content": "O que tenho na minha agenda hoje?"}],
            "intent": None,
            "context": {},
        }
        out = await classify_intent_node(state)
        assert out["intent"] == "conversation"

    def test_agent_tools_prompt_injects_live_date_and_agenda_guidance(self):
        prompt = _build_agent_tools_prompt()
        assert "DATA ATUAL:" in prompt
        assert "outubro de 2023" in prompt
        assert "list_tasks" in prompt
        assert "list_reminders" in prompt
        assert "aprender_url" in prompt

    @pytest.mark.asyncio
    async def test_listar_eventos_graceful_fallback_when_google_not_connected(self):
        ctx = ToolContext(user_id="11111111-1111-1111-1111-111111111111")
        with patch(
            "app.core.calendar_tools.list_calendar_events",
            new_callable=AsyncMock,
            side_effect=GoogleIntegrationError("Sua conta Google ainda não está conectada."),
        ):
            res = await _handle_listar_eventos(ListarEventosArgs(), ctx)

        assert res["connected"] is False
        assert res["events"] == []
        assert "list_tasks" in res["hint"]
