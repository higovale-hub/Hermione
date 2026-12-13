"""Web Search Node - Real web search & Scientist-mode synthesis for Hermione."""

import logging
import re
from typing import Any

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.config import settings
from app.core.llm_provider import LLMRole, invoke_with_fallback, is_mock_mode
from app.core.personality import build_default_prompt_with_mode

logger = logging.getLogger(__name__)


class SearchResult(BaseModel):
    """Normalized search result item."""

    title: str
    snippet: str
    url: str = ""
    source: str = "web"


def _strip_html(text: str) -> str:
    """Remove simple HTML tags returned by Wikipedia search snippets."""
    return re.sub(r"<[^>]+>", "", text or "").strip()


async def _search_tavily(query: str, max_results: int = 5) -> list[SearchResult]:
    """Query Tavily Search API when TAVILY_API_KEY is configured."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(
            "https://api.tavily.com/search",
            json={
                "api_key": settings.tavily_api_key,
                "query": query,
                "search_depth": "basic",
                "max_results": max_results,
                "include_answer": False,
            },
        )
        resp.raise_for_status()
        data = resp.json()

    results: list[SearchResult] = []
    for item in data.get("results", [])[:max_results]:
        results.append(
            SearchResult(
                title=item.get("title") or query,
                snippet=(item.get("content") or "")[:400],
                url=item.get("url") or "",
                source="tavily",
            )
        )
    return results


async def _search_duckduckgo(query: str, max_results: int = 5) -> list[SearchResult]:
    """Query DuckDuckGo Instant Answer JSON API (no API key required)."""
    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        resp = await client.get(
            "https://api.duckduckgo.com/",
            params={
                "q": query,
                "format": "json",
                "no_html": "1",
                "skip_disambig": "1",
            },
            headers={"User-Agent": "HermioneAssistant/1.0"},
        )
        resp.raise_for_status()
        data = resp.json()

    results: list[SearchResult] = []
    abstract = (data.get("AbstractText") or "").strip()
    if abstract:
        results.append(
            SearchResult(
                title=data.get("Heading") or query,
                snippet=abstract[:500],
                url=data.get("AbstractURL") or "",
                source="duckduckgo",
            )
        )

    for topic in data.get("RelatedTopics", []):
        if len(results) >= max_results:
            break
        if isinstance(topic, dict) and topic.get("Text"):
            results.append(
                SearchResult(
                    title=(topic.get("Text") or "").split(" - ")[0][:100],
                    snippet=(topic.get("Text") or "")[:350],
                    url=topic.get("FirstURL") or "",
                    source="duckduckgo",
                )
            )
    return results


async def _search_wikipedia_pt(query: str, max_results: int = 3) -> list[SearchResult]:
    """Query Portuguese Wikipedia opensearch API as structured factual fallback."""
    async with httpx.AsyncClient(timeout=8.0, follow_redirects=True) as client:
        resp = await client.get(
            "https://pt.wikipedia.org/w/api.php",
            params={
                "action": "query",
                "list": "search",
                "srsearch": query,
                "format": "json",
                "srlimit": max_results,
                "utf8": "1",
            },
            headers={"User-Agent": "HermioneAssistant/1.0"},
        )
        resp.raise_for_status()
        data = resp.json()

    results: list[SearchResult] = []
    for item in data.get("query", {}).get("search", [])[:max_results]:
        title = item.get("title", "")
        snippet = _strip_html(item.get("snippet", ""))
        url = f"https://pt.wikipedia.org/wiki/{title.replace(' ', '_')}" if title else ""
        if snippet:
            results.append(
                SearchResult(
                    title=title,
                    snippet=snippet[:400],
                    url=url,
                    source="wikipedia",
                )
            )
    return results


async def web_search(query: str, max_results: int = 5) -> list[SearchResult]:
    """Perform a web search using Tavily (if configured) or DuckDuckGo + Wikipedia PT-BR."""
    cleaned = query.strip()
    if not cleaned:
        return []

    if getattr(settings, "tavily_api_key", ""):
        try:
            results = await _search_tavily(cleaned, max_results=max_results)
            if results:
                return results
        except Exception as e:
            logger.warning("Tavily search failed, falling back to DDG/Wikipedia: %s", e)

    results: list[SearchResult] = []
    try:
        results.extend(await _search_duckduckgo(cleaned, max_results=max_results))
    except Exception as e:
        logger.debug("DuckDuckGo search failed: %s", e)

    if len(results) < 2:
        try:
            wiki_results = await _search_wikipedia_pt(cleaned, max_results=max(1, max_results - len(results)))
            results.extend(wiki_results)
        except Exception as e:
            logger.debug("Wikipedia PT search failed: %s", e)

    return results[:max_results]


def build_search_messages(user_text: str, results: list[SearchResult]) -> list[Any]:
    """Build LLM messages combining Scientist personality with grounded search results."""
    base_prompt = build_default_prompt_with_mode("scientist")

    if results:
        formatted = "\n".join(
            f"{idx}. **{r.title}** ({r.source}): {r.snippet}"
            + (f" — Fonte: {r.url}" if r.url else "")
            for idx, r in enumerate(results, start=1)
        )
        search_instructions = (
            "\n\nVocê acabou de realizar uma busca na web para responder ao usuário.\n"
            "Use os resultados abaixo como base factual, seja objetiva, cite as fontes relevantes "
            "quando útil e mantenha a personalidade da Hermione em modo Cientista (PT-BR).\n\n"
            f"RESULTADOS DA BUSCA:\n{formatted}"
        )
    else:
        search_instructions = (
            "\n\nA busca externa não retornou resultados diretos no momento. "
            "Responda com seu conhecimento de forma clara, honesta sobre eventuais limites "
            "de dados em tempo real, mantendo o modo Cientista da Hermione (PT-BR)."
        )

    return [
        SystemMessage(content=base_prompt + search_instructions),
        HumanMessage(content=user_text),
    ]


def _format_offline_search_summary(query: str, results: list[SearchResult]) -> str:
    """Format a deterministic PT-BR summary when running in mock mode or LLM fallback."""
    if not results:
        return (
            f"🔬 Pesquisei por \"{query}\", mas não encontrei resultados externos no momento. "
            "Tente reformular a busca com termos mais específicos!"
        )
    lines = [f"🔬 Encontrei estas referências para \"{query}\":"]
    for idx, item in enumerate(results[:3], start=1):
        suffix = f" ({item.url})" if item.url else ""
        lines.append(f"{idx}. **{item.title}**: {item.snippet}{suffix}")
    return "\n".join(lines)


async def handle_search_node(state: dict[str, Any]) -> dict[str, Any]:
    """LangGraph node that executes real web search and synthesizes an answer in Scientist mode."""
    messages = state.get("messages", [])
    latest = messages[-1] if messages else ""
    user_text = latest.get("content", "") if isinstance(latest, dict) else str(latest)

    state["personality_mode"] = "scientist"
    state["context"] = state.get("context", {})

    if not user_text.strip():
        state["response"] = "Me diga o que você quer pesquisar que eu busco pra você! 🔬"
        return state

    results = await web_search(user_text)
    state["context"]["last_search_results"] = [r.model_dump() for r in results]

    if is_mock_mode():
        state["response"] = _format_offline_search_summary(user_text, results)
        return state

    llm_messages = build_search_messages(user_text, results)
    try:
        response, provider = await invoke_with_fallback(LLMRole.SEARCH, llm_messages)
        state["context"]["llm_provider"] = provider.value
        state["response"] = response.content
    except Exception as e:
        logger.warning("Search synthesis LLM failed, returning formatted search summary: %s", e)
        state["response"] = _format_offline_search_summary(user_text, results)

    return state
