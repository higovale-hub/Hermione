"""Web Search Node - Real-time multi-source web & news search for Hermione."""

import asyncio
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import html as html_lib
import logging
import re
import time
from typing import Any
from urllib.parse import parse_qs, quote_plus, unquote, urlparse
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

import httpx
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.config import settings
from app.core.llm_provider import LLMRole, extract_llm_text, invoke_with_fallback, is_mock_mode
from app.core.personality import build_default_prompt_with_mode

logger = logging.getLogger(__name__)

_BROWSER_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

_NEWS_KEYWORDS = (
    "notícia",
    "noticias",
    "notícias",
    "noticia",
    "última",
    "últimas",
    "ultimas",
    "hoje",
    "agora",
    "recente",
    "recentes",
    "atual",
    "atuais",
    "aconteceu",
    "acontecendo",
    "placar",
    "jogo",
    "campeonato",
    "contratação",
    "contratacao",
    "cotação",
    "cotacao",
    "dólar",
    "dolar",
    "preço",
    "preco",
    "previsão",
    "previsao",
    "tempo",
    "2025",
    "2026",
    "2027",
)

_QUERY_PREFIX_PATTERNS = [
    r"^\s*(?:ol[áa]|oi|ei|e\s+a[íi]|bom\s+dia|boa\s+tarde|boa\s+noite)\b[,\s!]*",
    r"^\s*(?:hermione)\b[,\s!:]*",
    r"^\s*(?:por\s+favor|pfv|pode|consegue|voc[êe]\s+pode|me\s+ajuda\s+a)\s+",
    r"^\s*(?:quais\s+(?:s[ãa]o|foram)\s+(?:as|os)?|qual\s+[ée]\s+(?:a|o)?|o\s+que\s+(?:est[áa]\s+acontecendo|aconteceu|h[áa]\s+de\s+novo)\s+(?:sobre|com|no|na)?)\s*",
    r"^\s*(?:busque|buscar|pesquise|pesquisar|procure|procurar|ache|achar|me\s+diga|me\s+fale|me\s+conte|traga|encontre)\s+(?:na\s+internet|na\s+web|online|no\s+google)?\s*(?:sobre|por|de)?\s*",
]

_QUERY_SUFFIX_PATTERNS = [
    r"\s+para\s+(?:compor|alimentar|atualizar|enriquecer|treinar|adicionar\s+[àa])\s+(?:a\s+)?(?:sua|minha)?\s*base\s+de\s+(?:dados|conhecimento).*$",
    r"\s+na\s+internet\s*$",
    r"\s+na\s+web\s*$",
]

_PT_WEEKDAYS = [
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
]


def _now_brt() -> datetime:
    try:
        tz = ZoneInfo("America/Sao_Paulo")
    except Exception:
        tz = timezone(timedelta(hours=-3), name="BRT")
    return datetime.now(tz)


def _format_current_date_br() -> str:
    now = _now_brt()
    weekday = _PT_WEEKDAYS[now.weekday()]
    return f"{weekday}, {now.strftime('%d/%m/%Y')} às {now.strftime('%H:%M')} (horário de Brasília)"


class SearchResult(BaseModel):
    """Normalized search result item."""

    title: str
    snippet: str
    url: str = ""
    source: str = "web"


def _strip_html(text: str) -> str:
    """Remove HTML tags and unescape HTML entities."""
    cleaned = re.sub(r"<[^>]+>", " ", text or "")
    cleaned = html_lib.unescape(cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _clean_search_query(raw_query: str) -> str:
    """Strip conversational filler from natural PT-BR prompts to form crisp search keywords."""
    q = (raw_query or "").strip()
    if not q:
        return ""
    for _ in range(3):
        prev = q
        for pattern in _QUERY_PREFIX_PATTERNS:
            q = re.sub(pattern, "", q, flags=re.IGNORECASE).strip()
        for pattern in _QUERY_SUFFIX_PATTERNS:
            q = re.sub(pattern, "", q, flags=re.IGNORECASE).strip()
        if q == prev:
            break
    q = q.strip(" ?!.,;:\"'")
    return q or raw_query.strip()


def _is_news_query(query: str) -> bool:
    lower = (query or "").lower()
    return any(kw in lower for kw in _NEWS_KEYWORDS)


def _format_pub_date_br(pub_date: str | None) -> str:
    if not pub_date:
        return ""
    try:
        dt = parsedate_to_datetime(pub_date.strip())
        if dt.tzinfo is not None:
            dt = dt.astimezone(_now_brt().tzinfo)
        return dt.strftime("%d/%m/%Y")
    except Exception:
        return pub_date.strip()[:20]


def _decode_ddg_url(raw_href: str) -> str:
    """Extract the real destination URL from DuckDuckGo's /l/?uddg=... redirect link."""
    href = html_lib.unescape((raw_href or "").strip())
    if not href:
        return ""
    if href.startswith("//"):
        href = f"https:{href}"
    parsed = urlparse(href)
    if "duckduckgo.com" in parsed.netloc and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        uddg = qs.get("uddg")
        if uddg:
            return unquote(uddg[0])
    return href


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
                snippet=(item.get("content") or "")[:450],
                url=item.get("url") or "",
                source="tavily",
            )
        )
    return results


async def _search_google_news_rss(query: str, max_results: int = 5) -> list[SearchResult]:
    """Query Google News RSS (PT-BR) for real-time news with publication dates."""
    url = (
        f"https://news.google.com/rss/search?q={quote_plus(query)}"
        "&hl=pt-BR&gl=BR&ceid=BR:pt-419"
    )
    async with httpx.AsyncClient(
        timeout=8.0,
        follow_redirects=True,
        headers={"User-Agent": _BROWSER_USER_AGENT},
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        xml_text = resp.text

    root = ET.fromstring(xml_text)
    results: list[SearchResult] = []
    for item in root.findall(".//item")[:max_results]:
        title = _strip_html(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        pub_br = _format_pub_date_br(item.findtext("pubDate"))
        source_el = item.find("source")
        publisher = _strip_html(source_el.text or "") if source_el is not None else ""
        desc = _strip_html(item.findtext("description") or "")
        if not title:
            continue
        prefix = f"[{pub_br}] " if pub_br else ""
        suffix = f" (Fonte: {publisher})" if publisher and publisher.lower() not in title.lower() else ""
        snippet = f"{prefix}{desc or title}{suffix}"
        results.append(
            SearchResult(
                title=title[:200],
                snippet=snippet[:450],
                url=link,
                source="google_news",
            )
        )
    return results


async def _search_bing_news_rss(query: str, max_results: int = 5) -> list[SearchResult]:
    """Query Bing News RSS (PT-BR) as secondary live news feed."""
    url = f"https://www.bing.com/news/search?q={quote_plus(query)}&format=rss&mkt=pt-BR"
    async with httpx.AsyncClient(
        timeout=8.0,
        follow_redirects=True,
        headers={"User-Agent": _BROWSER_USER_AGENT},
    ) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        xml_text = resp.text

    root = ET.fromstring(xml_text)
    results: list[SearchResult] = []
    for item in root.findall(".//item")[:max_results]:
        title = _strip_html(item.findtext("title") or "")
        link = (item.findtext("link") or "").strip()
        pub_br = _format_pub_date_br(item.findtext("pubDate"))
        desc = _strip_html(item.findtext("description") or "")
        if not title:
            continue
        prefix = f"[{pub_br}] " if pub_br else ""
        results.append(
            SearchResult(
                title=title[:200],
                snippet=f"{prefix}{desc or title}"[:450],
                url=link,
                source="bing_news",
            )
        )
    return results


def _parse_ddg_html_results(page_html: str, max_results: int) -> list[SearchResult]:
    """Parse organic search results from DuckDuckGo HTML response."""
    link_matches = list(
        re.finditer(
            r'<a[^>]*class="[^"]*result__a[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
            page_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
    )
    snippet_matches = [
        _strip_html(m.group(1))
        for m in re.finditer(
            r'<(?:a|div|span)[^>]*class="[^"]*result__snippet[^"]*"[^>]*>(.*?)</(?:a|div|span)>',
            page_html,
            flags=re.IGNORECASE | re.DOTALL,
        )
    ]

    results: list[SearchResult] = []
    for idx, match in enumerate(link_matches):
        if len(results) >= max_results:
            break
        raw_href = match.group(1)
        title = _strip_html(match.group(2))
        url = _decode_ddg_url(raw_href)
        if not title or not url or "duckduckgo.com/y.js" in url:
            continue
        snippet = snippet_matches[idx] if idx < len(snippet_matches) else title
        results.append(
            SearchResult(
                title=title[:200],
                snippet=(snippet or title)[:450],
                url=url,
                source="duckduckgo_web",
            )
        )
    return results


async def _search_duckduckgo_html(query: str, max_results: int = 5) -> list[SearchResult]:
    """Query DuckDuckGo HTML endpoint for full live web search results (no API key)."""
    async with httpx.AsyncClient(
        timeout=9.0,
        follow_redirects=True,
        headers={
            "User-Agent": _BROWSER_USER_AGENT,
            "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
        },
    ) as client:
        resp = await client.post(
            "https://html.duckduckgo.com/html/",
            data={"q": query, "kl": "br-pt"},
        )
        resp.raise_for_status()
        results = _parse_ddg_html_results(resp.text, max_results=max_results)
        if results:
            return results

        # Secondary attempt via DuckDuckGo Lite
        lite_resp = await client.post(
            "https://lite.duckduckgo.com/lite/",
            data={"q": query, "kl": "br-pt"},
        )
        lite_resp.raise_for_status()
        lite_links = list(
            re.finditer(
                r'<a[^>]*class="[^"]*result-link[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
                lite_resp.text,
                flags=re.IGNORECASE | re.DOTALL,
            )
        )
        lite_snippets = [
            _strip_html(m.group(1))
            for m in re.finditer(
                r'<td[^>]*class="[^"]*result-snippet[^"]*"[^>]*>(.*?)</td>',
                lite_resp.text,
                flags=re.IGNORECASE | re.DOTALL,
            )
        ]
        for idx, match in enumerate(lite_links):
            if len(results) >= max_results:
                break
            url = _decode_ddg_url(match.group(1))
            title = _strip_html(match.group(2))
            if not title or not url:
                continue
            snippet = lite_snippets[idx] if idx < len(lite_snippets) else title
            results.append(
                SearchResult(
                    title=title[:200],
                    snippet=(snippet or title)[:450],
                    url=url,
                    source="duckduckgo_web",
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


def _dedupe_results(items: list[SearchResult], max_results: int) -> list[SearchResult]:
    seen: set[str] = set()
    deduped: list[SearchResult] = []
    for item in items:
        key = (item.url or item.title).strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(item)
        if len(deduped) >= max_results:
            break
    return deduped


async def web_search(query: str, max_results: int = 5) -> list[SearchResult]:
    """Perform a live multi-source web/news search (Tavily or DDG Web + Google/Bing News + Wikipedia)."""
    cleaned = _clean_search_query(query)
    if not cleaned:
        return []

    if getattr(settings, "tavily_api_key", ""):
        try:
            results = await _search_tavily(cleaned, max_results=max_results)
            if results:
                return results
        except Exception as e:
            logger.warning("Tavily search failed, falling back to live web/news providers: %s", e)

    is_news = _is_news_query(query) or _is_news_query(cleaned)
    combined: list[SearchResult] = []

    if is_news:
        gnews, ddg_web, bnews = await asyncio.gather(
            _search_google_news_rss(cleaned, max_results=max_results),
            _search_duckduckgo_html(cleaned, max_results=max_results),
            _search_bing_news_rss(cleaned, max_results=max(2, max_results // 2)),
            return_exceptions=True,
        )
        for batch in (gnews, ddg_web, bnews):
            if isinstance(batch, list):
                combined.extend(batch)
            elif isinstance(batch, Exception):
                logger.debug("News search provider failed: %s", batch)
    else:
        ddg_web, gnews = await asyncio.gather(
            _search_duckduckgo_html(cleaned, max_results=max_results),
            _search_google_news_rss(cleaned, max_results=max(2, max_results // 2)),
            return_exceptions=True,
        )
        for batch in (ddg_web, gnews):
            if isinstance(batch, list):
                combined.extend(batch)
            elif isinstance(batch, Exception):
                logger.debug("Web search provider failed: %s", batch)

    deduped = _dedupe_results(combined, max_results=max_results)
    if len(deduped) >= 2:
        return deduped

    # Fallback: DuckDuckGo Instant Answer + Wikipedia PT-BR
    ddg_ia, wiki = await asyncio.gather(
        _search_duckduckgo(cleaned, max_results=max_results),
        _search_wikipedia_pt(cleaned, max_results=max(1, max_results - len(deduped))),
        return_exceptions=True,
    )
    for batch in (ddg_ia, wiki):
        if isinstance(batch, list):
            combined.extend(batch)
        elif isinstance(batch, Exception):
            logger.debug("Fallback search provider failed: %s", batch)

    return _dedupe_results(combined, max_results=max_results)


def build_search_messages(
    user_text: str,
    results: list[SearchResult],
    *,
    trained_knowledge: str = "",
) -> list[Any]:
    """Build LLM messages combining Hermione's personality with trained knowledge + live web results."""
    lower = (user_text or "").lower()
    mode = "mixed" if "flamengo" in lower else "scientist"
    base_prompt = build_default_prompt_with_mode(mode)
    current_date = _format_current_date_br()

    trained_block = f"\n{trained_knowledge}" if trained_knowledge else ""

    if results:
        formatted = "\n".join(
            f"{idx}. **{r.title}** ({r.source}): {r.snippet}"
            + (f" — Fonte: {r.url}" if r.url else "")
            for idx, r in enumerate(results, start=1)
        )
        search_instructions = (
            f"\n\nDATA E HORA ATUAL: {current_date}.{trained_block}\n\n"
            "Você ACABOU de executar uma busca em tempo real na internet para responder ao usuário.\n"
            "REGRAS OBRIGATÓRIAS:\n"
            "- Se houver [CONHECIMENTO TREINADO NA NUVEM — FONTE PREFERENCIAL] acima e ele responder ao assunto, dê prioridade a ele e complemente com os resultados da web abaixo.\n"
            "- NUNCA diga que seu treinamento terminou em outubro de 2023 ou que você não tem acesso à internet/tempo real!\n"
            "- Use os resultados reais abaixo como base factual atualizada, destacando datas e fontes relevantes.\n"
            "- Mantenha a personalidade autêntica da Hermione em português brasileiro (PT-BR).\n\n"
            f"RESULTADOS DA BUSCA AO VIVO:\n{formatted}"
        )
    else:
        search_instructions = (
            f"\n\nDATA E HORA ATUAL: {current_date}.{trained_block}\n\n"
            "Você tentou buscar na web agora, mas os buscadores não retornaram resultados para essa consulta exata.\n"
            "NUNCA mencione data de corte de treinamento (como 'outubro de 2023'). "
            "Se houver conhecimento treinado acima, responda com base nele; caso contrário, informe de forma direta "
            "que a consulta específica não retornou resultados no momento e sugira reformular os termos."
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

    started = time.perf_counter()
    results = await web_search(user_text)
    duration_ms = int((time.perf_counter() - started) * 1000)

    state["context"]["last_search_results"] = [r.model_dump() for r in results]
    tool_event = {
        "id": f"search_{int(time.time() * 1000)}",
        "name": "web_search",
        "display_name": "Pesquisar na internet",
        "arguments": {"query": _clean_search_query(user_text)},
        "status": "success" if results else "error",
        "result": f"{len(results)} resultado(s) encontrado(s) na web.",
        "duration_ms": duration_ms,
        "risk_level": "read",
    }
    state["tool_calls"] = [tool_event]
    state["context"]["tool_calls"] = [tool_event]

    if is_mock_mode():
        state["response"] = _format_offline_search_summary(user_text, results)
        return state

    from app.core.knowledge_service import retrieve_knowledge_context_for_prompt

    trained_ctx = await retrieve_knowledge_context_for_prompt(state.get("user_id"), user_text)
    llm_messages = build_search_messages(user_text, results, trained_knowledge=trained_ctx)
    try:
        response, provider = await invoke_with_fallback(LLMRole.SEARCH, llm_messages)
        state["context"]["llm_provider"] = provider.value
        reply_text = extract_llm_text(response).strip()
        if not reply_text:
            raise ValueError("Empty LLM response in search synthesis")
        state["response"] = reply_text
    except Exception as e:
        logger.warning("Search synthesis LLM failed, returning formatted search summary: %s", e)
        state["response"] = _format_offline_search_summary(user_text, results)

    return state
