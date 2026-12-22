"""Hermione Self-Training Knowledge Base & Hybrid Semantic RAG Service.

Allows users to train Hermione directly through chat, attachments, or the Settings UI:
- Reads public web pages & wikis (HTML + automatic SPA/Wiki.js Markdown fallback via Jina Reader)
- Optional shallow crawl of internal sub-pages (up to 5 pages) for wikis like wiki.bambulab.com
- Splits content into heading-aware chunks and persists in Postgres (`knowledge_sources` + `knowledge_chunks`)
- Hybrid semantic (OpenAI embedding cosine similarity) + Portuguese lexical retrieval
- Automatic prompt injection (`retrieve_knowledge_context_for_prompt`) in Hermione's replies
"""

from __future__ import annotations

from html.parser import HTMLParser
import ipaddress
import logging
import re
import socket
import unicodedata
from typing import Any
from urllib.parse import urljoin, urlparse
import uuid

import httpx
from sqlalchemy import desc, select

from app.core.memory_service import compute_embedding, cosine_similarity
from app.models.database import async_session
from app.models.knowledge import KnowledgeChunk, KnowledgeSource

logger = logging.getLogger(__name__)

MAX_CHUNKS_PER_SOURCE = 45
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 120
MAX_EMBEDDED_CHUNKS = 20  # Keep ingestion fast even for multi-page wikis
MAX_FETCH_BYTES = 2_000_000
USER_AGENT = (
    "Mozilla/5.0 (compatible; HermioneAI/1.0; +https://hermione.ai) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

_STOPWORDS_PT = {
    "a", "o", "as", "os", "um", "uma", "uns", "umas", "de", "do", "da", "dos", "das",
    "em", "no", "na", "nos", "nas", "por", "para", "com", "sem", "que", "e", "ou",
    "se", "me", "eu", "voce", "você", "ele", "ela", "isso", "isto", "como", "qual",
    "quais", "sobre", "pra", "pro", "ao", "aos", "mas", "mais", "menos", "muito",
    "ser", "esta", "está", "sao", "são", "ter", "tem", "foi", "the", "and", "for",
}


def _get_session_factory():
    """Indirection helper so unit tests can inject an in-memory SQLite session factory."""
    return async_session


def _try_uuid(raw: str | uuid.UUID | None) -> uuid.UUID | None:
    if raw is None:
        return None
    try:
        return uuid.UUID(str(raw))
    except (ValueError, TypeError):
        return None


def _normalize_tokens(text: str) -> set[str]:
    norm = unicodedata.normalize("NFKD", (text or "").lower())
    ascii_str = "".join(ch for ch in norm if not unicodedata.combining(ch))
    tokens = re.findall(r"[a-z0-9]{2,}", ascii_str)
    return {t for t in tokens if t not in _STOPWORDS_PT}


def validate_public_url(url: str) -> str:
    """Validate that a URL is public HTTP/HTTPS and does not target private/loopback/metadata IPs."""
    cleaned = (url or "").strip()
    if not cleaned:
        raise ValueError("URL vazia.")
    if not cleaned.startswith(("http://", "https://")):
        cleaned = "https://" + cleaned

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise ValueError("URL inválida. Use um endereço http:// ou https:// válido.")

    host = (parsed.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith(".local"):
        raise ValueError("Por segurança, não é permitido acessar endereços locais ou internos.")

    # Direct IP check
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError("Por segurança, não é permitido acessar IPs privados ou reservados.")
    except ValueError as exc:
        if "Por segurança" in str(exc):
            raise
        # Hostname — resolve DNS to block SSRF to internal networks / AWS IMDS
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                addr = info[4][0]
                ip_obj = ipaddress.ip_address(addr)
                if (
                    ip_obj.is_private
                    or ip_obj.is_loopback
                    or ip_obj.is_link_local
                    or ip_obj.is_reserved
                    or ip_obj.is_multicast
                ):
                    raise ValueError("Por segurança, o destino resolve para uma rede privada.")
        except socket.gaierror:
            # Allow downstream HTTP client to raise a clean network error if unreachable
            pass

    return cleaned


class _CleanHTMLParser(HTMLParser):
    """Lightweight stdlib HTML-to-structured-text + link extractor."""

    SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe", "nav", "footer", "aside"}
    BLOCK_TAGS = {"p", "div", "li", "tr", "br", "article", "section", "blockquote", "pre", "dd", "dt"}
    HEADING_TAGS = {"h1", "h2", "h3", "h4"}

    def __init__(self, base_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self._skip_depth = 0
        self._in_title = False
        self._current_heading_tag: str | None = None
        self.title_parts: list[str] = []
        self.lines: list[str] = []
        self._buffer: list[str] = []
        self.links: list[str] = []

    def _flush(self, prefix: str = "") -> None:
        text = re.sub(r"\s+", " ", "".join(self._buffer)).strip()
        self._buffer.clear()
        if text:
            self.lines.append(f"{prefix}{text}" if prefix else text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if tag == "title":
            self._in_title = True
        elif tag in self.HEADING_TAGS:
            self._flush()
            self._current_heading_tag = tag
        elif tag in self.BLOCK_TAGS:
            self._flush()
        elif tag == "a":
            attr_map = dict(attrs)
            href = (attr_map.get("href") or "").strip()
            if href and not href.startswith(("#", "javascript:", "mailto:", "tel:")):
                abs_url = urljoin(self.base_url, href)
                self.links.append(abs_url)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in self.SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return
        if tag == "title":
            self._in_title = False
        elif tag in self.HEADING_TAGS:
            level = int(tag[1])
            self._flush(prefix="#" * level + " ")
            self._current_heading_tag = None
        elif tag in self.BLOCK_TAGS:
            self._flush()

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_title:
            self.title_parts.append(data)
            return
        self._buffer.append(data)

    def finalize(self) -> tuple[str, str, list[str]]:
        self._flush()
        title = re.sub(r"\s+", " ", "".join(self.title_parts)).strip()
        text = "\n".join(self.lines)
        return title, text, self.links


def _extract_markdown_links(markdown_text: str, base_url: str) -> list[str]:
    links: list[str] = []
    for match in re.findall(r"\[[^\]]+\]\((https?://[^)\s]+|/[^)\s]+)\)", markdown_text):
        links.append(urljoin(base_url, match))
    return links


def _select_same_site_sublinks(
    seed_url: str,
    raw_links: list[str],
    limit: int,
) -> list[str]:
    """Filter candidate links to same-host documentation/wiki subpages."""
    if limit <= 0:
        return []
    seed = urlparse(seed_url)
    seed_host = (seed.hostname or "").lower()
    seed_path = seed.path.rstrip("/")
    # Keep language/section prefix when available (e.g., '/pt-br/')
    path_parts = [p for p in seed_path.split("/") if p]
    lang_prefix = f"/{path_parts[0]}/" if path_parts and len(path_parts[0]) <= 6 else ""

    seen: set[str] = {seed_url.split("#")[0].rstrip("/")}
    selected: list[str] = []
    skip_exts = (
        ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".ico", ".css", ".js",
        ".pdf", ".zip", ".mp4", ".mp3", ".woff", ".woff2",
    )

    for candidate in raw_links:
        clean = candidate.split("#")[0].split("?")[0].rstrip("/")
        if not clean or clean in seen:
            continue
        parsed = urlparse(clean)
        if parsed.scheme not in ("http", "https"):
            continue
        if (parsed.hostname or "").lower() != seed_host:
            continue
        if any(parsed.path.lower().endswith(ext) for ext in skip_exts):
            continue
        if lang_prefix and not parsed.path.lower().startswith(lang_prefix.lower()):
            continue
        seen.add(clean)
        selected.append(clean)
        if len(selected) >= limit:
            break
    return selected


async def _fetch_via_jina_reader(client: httpx.AsyncClient, url: str) -> tuple[str, str, list[str]] | None:
    """Fallback reader for JS-rendered SPAs (such as Wiki.js / wiki.bambulab.com)."""
    try:
        jina_url = f"https://r.jina.ai/{url}"
        resp = await client.get(
            jina_url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "text/markdown, text/plain;q=0.9",
            },
            timeout=25.0,
        )
        if resp.status_code != 200 or not resp.text.strip():
            return None
        md = resp.text[:120_000]
        title_match = re.search(r"^Title:\s*(.+)$", md, re.MULTILINE)
        title = title_match.group(1).strip() if title_match else ""
        # Strip Jina header block up to "Markdown Content:"
        marker = "Markdown Content:"
        if marker in md:
            md = md.split(marker, 1)[1].strip()
        links = _extract_markdown_links(md, url)
        return title, md, links
    except Exception as exc:
        logger.debug("Jina reader fallback failed for %s: %s", url, exc)
        return None


async def fetch_webpage_content(
    url: str,
    *,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Fetch and clean a single public webpage, with automatic SPA Markdown fallback."""
    safe_url = validate_public_url(url)
    owns_client = client is None
    http = client or httpx.AsyncClient(follow_redirects=True, timeout=20.0)
    try:
        title = ""
        text = ""
        links: list[str] = []
        final_url = safe_url

        try:
            resp = await http.get(
                safe_url,
                headers={
                    "User-Agent": USER_AGENT,
                    "Accept": "text/html,application/xhtml+xml,text/plain;q=0.9,*/*;q=0.8",
                    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
                },
            )
            final_url = str(resp.url)
            if resp.status_code < 400:
                ctype = (resp.headers.get("content-type") or "").lower()
                is_pdf = (
                    "application/pdf" in ctype
                    or final_url.lower().split("?")[0].endswith(".pdf")
                    or resp.content[:5] == b"%PDF-"
                )
                if is_pdf:
                    try:
                        import io
                        from pypdf import PdfReader

                        reader = PdfReader(io.BytesIO(resp.content[: 8 * 1024 * 1024]))
                        pdf_pages: list[str] = []
                        for page in reader.pages[:40]:
                            page_txt = (page.extract_text() or "").strip()
                            if page_txt:
                                pdf_pages.append(page_txt)
                        text = "\n\n".join(pdf_pages).strip()
                        if reader.metadata and getattr(reader.metadata, "title", None):
                            title = str(reader.metadata.title).strip()
                    except Exception as pdf_exc:
                        logger.debug("PDF extraction failed for %s: %s", final_url, pdf_exc)
                        text = ""
                else:
                    raw_text = resp.text[:MAX_FETCH_BYTES]
                    if "text/plain" in ctype or "text/markdown" in ctype:
                        text = raw_text.strip()
                        links = _extract_markdown_links(text, final_url)
                    else:
                        parser = _CleanHTMLParser(final_url)
                        parser.feed(raw_text)
                        title, text, links = parser.finalize()
        except Exception as exc:
            logger.debug("Direct HTTP fetch failed for %s: %s", safe_url, exc)

        # If direct HTML yielded sparse text (typical of Wiki.js / React / Vue SPAs),
        # automatically use Jina Reader to get the fully rendered Markdown content!
        if len(text.strip()) < 450:
            jina_result = await _fetch_via_jina_reader(http, safe_url)
            if jina_result is not None:
                j_title, j_text, j_links = jina_result
                if len(j_text.strip()) > len(text.strip()):
                    title = j_title or title
                    text = j_text
                    if j_links:
                        links = j_links

        # Strip NUL bytes (PostgreSQL UTF-8 rejects 0x00)
        text = text.replace("\x00", "")
        title = title.replace("\x00", "")

        if not text.strip():
            raise ValueError(
                f"Não foi possível extrair conteúdo legível de {safe_url}. "
                "O site pode exigir login ou bloquear acesso automatizado."
            )

        if not title:
            parsed = urlparse(final_url)
            title = parsed.netloc + (parsed.path.rstrip("/") or "")

        return {
            "url": final_url,
            "title": title[:250],
            "text": text,
            "links": links,
        }
    finally:
        if owns_client:
            await http.aclose()


def split_into_chunks(
    text: str,
    *,
    default_heading: str = "",
    chunk_size: int = CHUNK_SIZE,
    overlap: int = CHUNK_OVERLAP,
    max_chunks: int = MAX_CHUNKS_PER_SOURCE,
) -> list[dict[str, str]]:
    """Split text into heading-aware overlapping chunks suitable for hybrid RAG."""
    sanitized = (text or "").replace("\x00", "")
    cleaned_lines = [line.strip() for line in sanitized.splitlines() if line.strip()]
    if not cleaned_lines:
        return []

    sections: list[tuple[str, list[str]]] = []
    current_heading = default_heading[:250]
    current_lines: list[str] = []

    for line in cleaned_lines:
        if re.match(r"^#{1,4}\s+\S+", line):
            if current_lines:
                sections.append((current_heading, current_lines))
                current_lines = []
            current_heading = re.sub(r"^#{1,4}\s+", "", line).strip()[:250]
        else:
            current_lines.append(line)
    if current_lines:
        sections.append((current_heading, current_lines))

    chunks: list[dict[str, str]] = []
    for heading, lines in sections:
        block = "\n".join(lines).strip()
        if not block:
            continue
        start = 0
        while start < len(block) and len(chunks) < max_chunks:
            end = min(len(block), start + chunk_size)
            # Prefer breaking on newline or sentence boundary
            if end < len(block):
                nl = block.rfind("\n", start + chunk_size // 2, end)
                if nl != -1:
                    end = nl
                else:
                    dot = block.rfind(". ", start + chunk_size // 2, end)
                    if dot != -1:
                        end = dot + 1
            piece = block[start:end].strip()
            if piece:
                chunks.append({"heading": heading, "content": piece})
            if end >= len(block):
                break
            start = max(end - overlap, start + 1)
        if len(chunks) >= max_chunks:
            break

    return chunks


def serialize_knowledge_source(row: KnowledgeSource) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "title": row.title,
        "topic": row.topic,
        "source_type": row.source_type,
        "source_url": row.source_url,
        "summary": row.summary,
        "chunk_count": row.chunk_count,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


async def ingest_knowledge_text(
    *,
    user_id: str | uuid.UUID,
    title: str,
    content: str,
    topic: str = "geral",
    source_type: str = "text",
    source_url: str | None = None,
    summary: str | None = None,
) -> dict[str, Any]:
    """Chunk, embed (when available), and persist knowledge into Postgres for a user."""
    user_uuid = uuid.UUID(str(user_id))
    clean_title = (title or "Conhecimento sem título").strip()[:255]
    clean_topic = (topic or "geral").strip()[:120]
    clean_content = (content or "").strip()
    if len(clean_content) < 20:
        raise ValueError("Conteúdo muito curto para ser salvo na Base de Conhecimento.")

    raw_chunks = split_into_chunks(clean_content, default_heading=clean_title)
    if not raw_chunks:
        raise ValueError("Não foi possível extrair trechos úteis do conteúdo informado.")

    auto_summary = (summary or clean_content[:450].replace("\n", " ")).strip()

    # Compute embeddings for up to MAX_EMBEDDED_CHUNKS (gracefully None when offline/mock)
    embeddings: list[list[float] | None] = []
    for idx, ch in enumerate(raw_chunks):
        if idx < MAX_EMBEDDED_CHUNKS:
            emb_input = f"{clean_title} | {clean_topic} | {ch['heading']}\n{ch['content']}"
            emb = await compute_embedding(emb_input[:4000])
            embeddings.append(emb)
        else:
            embeddings.append(None)

    session_factory = _get_session_factory()
    async with session_factory() as session:
        # Deduplicate by (user_id, source_url) when ingesting a URL, or by (user_id, title, source_type)
        existing: KnowledgeSource | None = None
        if source_url:
            existing = (
                await session.execute(
                    select(KnowledgeSource).where(
                        KnowledgeSource.user_id == user_uuid,
                        KnowledgeSource.source_url == source_url[:1000],
                    )
                )
            ).scalar_one_or_none()
        else:
            existing = (
                await session.execute(
                    select(KnowledgeSource).where(
                        KnowledgeSource.user_id == user_uuid,
                        KnowledgeSource.title == clean_title,
                        KnowledgeSource.source_type == source_type,
                    )
                )
            ).scalar_one_or_none()

        action = "created"
        if existing is not None:
            action = "updated"
            # Delete old chunks cleanly before replacing
            old_chunks = (
                await session.execute(
                    select(KnowledgeChunk).where(KnowledgeChunk.source_id == existing.id)
                )
            ).scalars().all()
            for oc in old_chunks:
                await session.delete(oc)
            existing.title = clean_title
            existing.topic = clean_topic
            existing.summary = auto_summary
            existing.chunk_count = len(raw_chunks)
            source = existing
            await session.flush()
        else:
            source = KnowledgeSource(
                user_id=user_uuid,
                title=clean_title,
                topic=clean_topic,
                source_type=source_type[:30],
                source_url=source_url[:1000] if source_url else None,
                summary=auto_summary,
                chunk_count=len(raw_chunks),
            )
            session.add(source)
            await session.flush()

        for idx, ch in enumerate(raw_chunks):
            session.add(
                KnowledgeChunk(
                    source_id=source.id,
                    user_id=user_uuid,
                    chunk_index=idx,
                    heading=ch["heading"] or None,
                    content=ch["content"],
                    embedding_json=embeddings[idx],
                )
            )

        await session.commit()
        await session.refresh(source)
        serialized = serialize_knowledge_source(source)

    return {
        "action": action,
        "source": serialized,
        "chunks_indexed": len(raw_chunks),
        "preview": raw_chunks[0]["content"][:350],
    }


async def ingest_knowledge_url(
    *,
    user_id: str | uuid.UUID,
    url: str,
    topic: str | None = None,
    max_pages: int = 1,
) -> dict[str, Any]:
    """Fetch a public URL (and optionally up to `max_pages` same-site subpages) and index it."""
    clamped_pages = max(1, min(int(max_pages or 1), 5))

    async with httpx.AsyncClient(follow_redirects=True, timeout=20.0) as http:
        seed_page = await fetch_webpage_content(url, client=http)
        pages_loaded = [seed_page]

        if clamped_pages > 1 and seed_page["links"]:
            sublinks = _select_same_site_sublinks(
                seed_page["url"],
                seed_page["links"],
                limit=clamped_pages - 1,
            )
            for sub_url in sublinks:
                try:
                    sub_page = await fetch_webpage_content(sub_url, client=http)
                    pages_loaded.append(sub_page)
                except Exception as exc:
                    logger.debug("Skipping subpage %s during wiki crawl: %s", sub_url, exc)

    combined_parts: list[str] = []
    for p in pages_loaded:
        combined_parts.append(f"# {p['title']}\nFonte: {p['url']}\n\n{p['text']}")
    combined_text = "\n\n".join(combined_parts)

    inferred_topic = (topic or "").strip()
    if not inferred_topic:
        inferred_topic = urlparse(seed_page["url"]).hostname or "web"

    result = await ingest_knowledge_text(
        user_id=user_id,
        title=seed_page["title"],
        content=combined_text,
        topic=inferred_topic,
        source_type="url",
        source_url=seed_page["url"],
        summary=f"{len(pages_loaded)} página(s) consumida(s) de {seed_page['url']} — {seed_page['text'][:320]}",
    )
    result["pages_consumed"] = [
        {"title": p["title"], "url": p["url"], "chars": len(p["text"])}
        for p in pages_loaded
    ]
    return result


async def list_knowledge_sources(user_id: str | uuid.UUID) -> list[dict[str, Any]]:
    user_uuid = uuid.UUID(str(user_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        rows = list(
            (
                await session.execute(
                    select(KnowledgeSource)
                    .where(KnowledgeSource.user_id == user_uuid)
                    .order_by(desc(KnowledgeSource.updated_at))
                )
            )
            .scalars()
            .all()
        )
    return [serialize_knowledge_source(r) for r in rows]


async def delete_knowledge_source(user_id: str | uuid.UUID, source_id: str | uuid.UUID) -> bool:
    user_uuid = uuid.UUID(str(user_id))
    src_uuid = uuid.UUID(str(source_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        row = (
            await session.execute(
                select(KnowledgeSource).where(
                    KnowledgeSource.id == src_uuid,
                    KnowledgeSource.user_id == user_uuid,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            return False
        await session.delete(row)
        await session.commit()
        return True


async def search_knowledge_base(
    user_id: str | uuid.UUID,
    query: str,
    *,
    topic: str | None = None,
    limit: int = 5,
    min_score: float = 0.16,
    query_embedding: list[float] | None = None,
) -> list[dict[str, Any]]:
    """Hybrid semantic + lexical retrieval over Hermione's learned Knowledge Base."""
    user_uuid = _try_uuid(user_id)
    if user_uuid is None or not (query or "").strip():
        return []

    session_factory = _get_session_factory()
    async with session_factory() as session:
        src_stmt = select(KnowledgeSource).where(KnowledgeSource.user_id == user_uuid)
        if topic and topic.strip():
            src_stmt = src_stmt.where(KnowledgeSource.topic.ilike(f"%{topic.strip()}%"))
        sources = {
            s.id: s
            for s in (await session.execute(src_stmt)).scalars().all()
        }
        if not sources:
            return []

        chunks = list(
            (
                await session.execute(
                    select(KnowledgeChunk).where(
                        KnowledgeChunk.user_id == user_uuid,
                        KnowledgeChunk.source_id.in_(list(sources.keys())),
                    )
                )
            )
            .scalars()
            .all()
        )

    if not chunks:
        return []

    query_tokens = _normalize_tokens(query)
    has_any_embedding = any(bool(ch.embedding_json) for ch in chunks)
    if query_embedding is None and has_any_embedding:
        query_embedding = await compute_embedding(query)

    # Pre-filter lexical candidates when the KB has many chunks to avoid full-scan vector math
    candidates: list[tuple[float, KnowledgeChunk, KnowledgeSource]] = []
    for ch in chunks:
        src = sources.get(ch.source_id)
        if src is None:
            continue
        haystack = f"{src.title} {src.topic} {ch.heading or ''} {ch.content}"
        chunk_tokens = _normalize_tokens(haystack)
        lexical = (
            len(query_tokens & chunk_tokens) / max(1, len(query_tokens))
            if query_tokens
            else 0.0
        )
        candidates.append((lexical, ch, src))

    if len(candidates) > 150 and query_tokens:
        with_hits = [c for c in candidates if c[0] > 0]
        if len(with_hits) >= 40:
            with_hits.sort(key=lambda item: item[0], reverse=True)
            candidates = with_hits[:150]

    scored: list[tuple[float, KnowledgeChunk, KnowledgeSource]] = []
    for lexical, ch, src in candidates:
        semantic = 0.0
        if query_embedding and ch.embedding_json:
            semantic = max(0.0, cosine_similarity(query_embedding, ch.embedding_json))

        score = (0.65 * semantic + 0.35 * lexical) if (query_embedding and ch.embedding_json) else lexical
        if score >= min_score:
            scored.append((score, ch, src))

    scored.sort(key=lambda item: item[0], reverse=True)
    results: list[dict[str, Any]] = []
    for score, ch, src in scored[:limit]:
        results.append(
            {
                "source_id": str(src.id),
                "title": src.title,
                "topic": src.topic,
                "source_url": src.source_url,
                "heading": ch.heading,
                "content": ch.content,
                "score": round(score, 4),
            }
        )
    return results


async def retrieve_knowledge_context_for_prompt(
    user_id: str | None,
    query: str,
    *,
    limit: int = 5,
    min_score: float = 0.18,
    query_embedding: list[float] | None = None,
) -> str:
    """Automatic RAG block injected into Hermione's system prompt when trained knowledge matches."""
    if not user_id or not (query or "").strip():
        return ""
    try:
        matches = await search_knowledge_base(
            user_id,
            query,
            limit=limit,
            min_score=min_score,
            query_embedding=query_embedding,
        )
    except Exception as exc:
        logger.debug("Knowledge RAG lookup skipped: %s", exc)
        return ""

    if not matches:
        return ""

    lines = [
        "\n\n[CONHECIMENTO TREINADO NA NUVEM — FONTE PREFERENCIAL]:",
        "REGRA DE PRIORIDADE MÁXIMA:",
        "1. Se os trechos abaixo responderem ao assunto mencionado pelo usuário, use-os como FONTE PRINCIPAL E PREFERENCIAL (citando título/fonte quando útil).",
        "2. Se os trechos abaixo forem INSUFICIENTES, INCOMPLETOS ou não cobrirem dados atuais pedidos, CHAME `web_search` imediatamente para buscar na internet com o Gemini.",
    ]
    for m in matches:
        ref = m["source_url"] or m["title"]
        heading = f" — {m['heading']}" if m.get("heading") else ""
        lines.append(
            f"- [{m['topic']}] (relevância {m['score']:.2f}) {m['title']}{heading} ({ref}):\n  {m['content'][:750]}"
        )
    return "\n".join(lines)
