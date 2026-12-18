"""Long-Term Personal Memory Agent Tools (`salvar_memoria`, `buscar_memoria`, `esquecer_memoria`)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app.core.memory_service import (
    forget_user_memory,
    save_user_memory,
    search_user_memories,
)
from app.core.tool_registry import AgentTool, ToolContext, ToolRegistry, ToolRiskLevel


class SalvarMemoriaArgs(BaseModel):
    """Parâmetros para gravar um fato, preferência ou rotina pessoal na memória de longo prazo."""

    content: str = Field(
        ...,
        min_length=3,
        max_length=1000,
        description="Informação clara e objetiva para lembrar (ex.: 'Treina na academia toda terça e quinta às 19h').",
    )
    category: Literal["preference", "routine", "person", "project", "goal", "health", "fact"] = Field(
        default="fact",
        description="Categoria da memória: preference, routine, person, project, goal, health ou fact.",
    )
    importance: int = Field(
        default=3,
        ge=1,
        le=5,
        description="Importância de 1 (baixa) a 5 (essencial, sempre lembrada).",
    )


async def _handle_salvar_memoria(args: SalvarMemoriaArgs, context: ToolContext) -> dict[str, Any]:
    return await save_user_memory(
        context.user_id,
        content=args.content,
        category=args.category,
        importance=args.importance,
        source="chat",
    )


class BuscarMemoriaArgs(BaseModel):
    """Parâmetros para buscar informações salvas na memória pessoal de longo prazo."""

    query: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Assunto ou pergunta para buscar nas memórias do usuário (ex.: 'academia', 'alergia', 'projeto').",
    )
    category: Literal["preference", "routine", "person", "project", "goal", "health", "fact"] | None = Field(
        default=None,
        description="Filtro opcional por categoria.",
    )
    limit: int = Field(default=5, ge=1, le=20)


async def _handle_buscar_memoria(args: BuscarMemoriaArgs, context: ToolContext) -> dict[str, Any]:
    matches = await search_user_memories(
        context.user_id,
        query=args.query,
        category=args.category,
        limit=args.limit,
    )
    return {"query": args.query, "count": len(matches), "memories": matches}


class EsquecerMemoriaArgs(BaseModel):
    """Parâmetros para remover uma memória salva a pedido do usuário."""

    memory_id: str | None = Field(default=None, description="UUID exato da memória, se conhecido.")
    query: str | None = Field(
        default=None,
        description="Descrição ou termo da memória que o usuário pediu para esquecer.",
    )


async def _handle_esquecer_memoria(args: EsquecerMemoriaArgs, context: ToolContext) -> dict[str, Any]:
    return await forget_user_memory(
        context.user_id,
        memory_id=args.memory_id,
        query=args.query,
    )


def register_memory_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register all 3 personal long-term memory tools into `registry`."""
    registry.register(
        AgentTool(
            name="salvar_memoria",
            display_name="Salvar na memória pessoal",
            description=(
                "Salva na memória de longo prazo fatos duradouros sobre o usuário "
                "(preferências, rotinas, pessoas próximas, metas, saúde ou projetos) "
                "para lembrar automaticamente nas próximas conversas."
            ),
            args_schema=SalvarMemoriaArgs,
            handler=_handle_salvar_memoria,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="memory",
        )
    )
    registry.register(
        AgentTool(
            name="buscar_memoria",
            display_name="Buscar na memória pessoal",
            description=(
                "Consulta a memória de longo prazo do usuário por similaridade semântica e "
                "palavras-chave para recordar preferências, rotinas, pessoas ou metas."
            ),
            args_schema=BuscarMemoriaArgs,
            handler=_handle_buscar_memoria,
            risk_level=ToolRiskLevel.READ,
            category="memory",
        )
    )
    registry.register(
        AgentTool(
            name="esquecer_memoria",
            display_name="Esquecer memória pessoal",
            description="Apaga permanentemente uma memória salva quando o usuário pede para esquecer algo.",
            args_schema=EsquecerMemoriaArgs,
            handler=_handle_esquecer_memoria,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="memory",
        )
    )
    return registry
