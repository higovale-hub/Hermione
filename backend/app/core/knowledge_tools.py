"""Self-Training / Knowledge Base Agent Tools for Hermione.

Registers 5 composable tools in the `knowledge` category:
- `aprender_url`: Fetches a public URL or wiki (with optional subpage crawl), indexes it permanently in Postgres
- `aprender_conteudo`: Stores text/guides/rules directly taught by the user in chat
- `consultar_conhecimento`: Hybrid semantic + lexical search across everything Hermione has learned
- `listar_conhecimentos`: Lists all learned sources (URLs, documents, topics)
- `esquecer_conhecimento`: Removes a learned source from Hermione's Knowledge Base
"""

from __future__ import annotations

import logging
from typing import Any

from pydantic import BaseModel, Field

from app.core.knowledge_service import (
    delete_knowledge_source,
    ingest_knowledge_text,
    ingest_knowledge_url,
    list_knowledge_sources,
    search_knowledge_base,
)
from app.core.tool_registry import AgentTool, ToolContext, ToolRegistry, ToolRiskLevel

logger = logging.getLogger(__name__)


class LearnUrlArgs(BaseModel):
    """Parâmetros para consumir e aprender o conteúdo de uma página web ou wiki."""

    url: str = Field(
        ...,
        min_length=4,
        max_length=1000,
        description="URL pública (http/https) da página, artigo, documentação ou wiki para consumir e aprender.",
    )
    topic: str | None = Field(
        default=None,
        max_length=120,
        description="Tema/categoria opcional (ex.: 'impressão 3D / Bambu Lab', 'nutrição', 'programação').",
    )
    max_pages: int = Field(
        default=3,
        ge=1,
        le=5,
        description="Quantas páginas consumir (1 = só a URL; 2 a 5 = consome também subpáginas internas da mesma wiki/site).",
    )


async def _handle_learn_url(args: LearnUrlArgs, context: ToolContext) -> dict[str, Any]:
    if not context.user_id:
        raise ValueError("Usuário não identificado para salvar conhecimento.")
    result = await ingest_knowledge_url(
        user_id=context.user_id,
        url=args.url,
        topic=args.topic,
        max_pages=args.max_pages,
    )
    return result


class LearnContentArgs(BaseModel):
    """Parâmetros para ensinar diretamente um texto, guia, regra ou anotação técnica para a Hermione."""

    title: str = Field(
        ...,
        min_length=2,
        max_length=255,
        description="Título curto identificando o conhecimento (ex.: 'Configurações PLA Bambu Lab A1').",
    )
    topic: str = Field(
        default="geral",
        min_length=2,
        max_length=120,
        description="Assunto/categoria (ex.: 'impressão 3D', 'trabalho', 'saúde').",
    )
    content: str = Field(
        ...,
        min_length=20,
        max_length=30000,
        description="Conteúdo detalhado a ser aprendido e armazenado permanentemente na Base de Conhecimento.",
    )


async def _handle_learn_content(args: LearnContentArgs, context: ToolContext) -> dict[str, Any]:
    if not context.user_id:
        raise ValueError("Usuário não identificado para salvar conhecimento.")
    return await ingest_knowledge_text(
        user_id=context.user_id,
        title=args.title,
        topic=args.topic,
        content=args.content,
        source_type="text",
    )


class SearchKnowledgeArgs(BaseModel):
    """Parâmetros para consultar a Base de Conhecimento já aprendida pela Hermione."""

    query: str = Field(
        ...,
        min_length=2,
        max_length=300,
        description="Pergunta ou termos para buscar nos sites, wikis e documentos que você já aprendeu.",
    )
    topic: str | None = Field(
        default=None,
        max_length=120,
        description="Filtro opcional de tópico (ex.: 'Bambu Lab', 'impressão 3D').",
    )
    limit: int = Field(default=5, ge=1, le=10)


async def _handle_search_knowledge(args: SearchKnowledgeArgs, context: ToolContext) -> dict[str, Any]:
    matches = await search_knowledge_base(
        context.user_id,
        args.query,
        topic=args.topic,
        limit=args.limit,
    )
    return {
        "query": args.query,
        "count": len(matches),
        "matches": matches,
    }


class ListKnowledgeArgs(BaseModel):
    """Lista todas as fontes (URLs, wikis, documentos e textos) presentes na Base de Conhecimento."""


async def _handle_list_knowledge(args: ListKnowledgeArgs, context: ToolContext) -> dict[str, Any]:
    if not context.user_id:
        return {"count": 0, "sources": []}
    sources = await list_knowledge_sources(context.user_id)
    return {"count": len(sources), "sources": sources}


class ForgetKnowledgeArgs(BaseModel):
    """Remove uma fonte específica da Base de Conhecimento da Hermione pelo ID."""

    source_id: str = Field(..., min_length=8, max_length=64, description="UUID da fonte de conhecimento.")


async def _handle_forget_knowledge(args: ForgetKnowledgeArgs, context: ToolContext) -> dict[str, Any]:
    if not context.user_id:
        raise ValueError("Usuário não identificado.")
    deleted = await delete_knowledge_source(context.user_id, args.source_id)
    return {"source_id": args.source_id, "deleted": deleted}


def register_knowledge_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register all 5 Self-Training / Knowledge Base tools."""
    tools = [
        AgentTool(
            name="aprender_url",
            display_name="Ler e aprender página web/wiki",
            description=(
                "Acessa, lê e consome o conteúdo real de qualquer link/URL pública (wikis, documentações, "
                "artigos, blogs, inclusive páginas JS como wiki.bambulab.com), opcionalmente seguindo até 5 "
                "subpáginas internas do mesmo site, e salva permanentemente na Base de Conhecimento da Hermione. "
                "USE SEMPRE que o usuário enviar uma URL ou pedir para consumir, estudar, ler ou aprender um site."
            ),
            args_schema=LearnUrlArgs,
            handler=_handle_learn_url,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="knowledge",
        ),
        AgentTool(
            name="aprender_conteudo",
            display_name="Aprender conteúdo ensinado",
            description=(
                "Salva permanentemente na Base de Conhecimento da Hermione um guia, texto técnico, processo "
                "ou conjunto de regras ensinado diretamente pelo usuário no chat."
            ),
            args_schema=LearnContentArgs,
            handler=_handle_learn_content,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="knowledge",
        ),
        AgentTool(
            name="consultar_conhecimento",
            display_name="Consultar base de conhecimento",
            description=(
                "Pesquisa na Base de Conhecimento (RAG) os conteúdos de sites, wikis, PDFs e textos que o "
                "usuário já ensinou para a Hermione."
            ),
            args_schema=SearchKnowledgeArgs,
            handler=_handle_search_knowledge,
            risk_level=ToolRiskLevel.READ,
            category="knowledge",
        ),
        AgentTool(
            name="listar_conhecimentos",
            display_name="Listar conhecimentos aprendidos",
            description=(
                "Lista todos os links, wikis, documentos e tópicos já estudados e salvos na Base de Conhecimento."
            ),
            args_schema=ListKnowledgeArgs,
            handler=_handle_list_knowledge,
            risk_level=ToolRiskLevel.READ,
            category="knowledge",
        ),
        AgentTool(
            name="esquecer_conhecimento",
            display_name="Remover fonte de conhecimento",
            description="Apaga uma fonte específica (URL ou documento) da Base de Conhecimento pelo source_id.",
            args_schema=ForgetKnowledgeArgs,
            handler=_handle_forget_knowledge,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="knowledge",
        ),
    ]
    for tool in tools:
        registry.register(tool)
    return registry
