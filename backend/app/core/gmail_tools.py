"""Gmail Agent Tools — 5 composable tools for Hermione's ReAct loop.

Registered under category `"gmail"`:
- `buscar_emails` (READ)
- `ler_email` (READ)
- `resumir_nao_lidos` (READ)
- `criar_rascunho_email` (WRITE_LOCAL)
- `enviar_email` (EXTERNAL_ACTION — requires explicit confirmation)
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from app.core.google_gmail import (
    create_email_draft,
    read_email,
    search_emails,
    send_email,
    summarize_unread_emails,
)
from app.core.google_oauth import GoogleIntegrationError
from app.core.tool_registry import AgentTool, ToolContext, ToolRegistry, ToolRiskLevel


class BuscarEmailsArgs(BaseModel):
    """Parâmetros para buscar e-mails no Gmail."""

    query: str = Field(
        ...,
        min_length=1,
        max_length=200,
        description="Consulta Gmail (ex.: 'financeiro', 'from:banco newer_than:7d', 'boleto is:unread').",
    )
    max_results: int = Field(default=10, ge=1, le=25)


async def _handle_buscar_emails(args: BuscarEmailsArgs, context: ToolContext) -> dict[str, Any]:
    try:
        return await search_emails(
            context.user_id,
            query=args.query,
            max_results=args.max_results,
        )
    except GoogleIntegrationError as exc:
        return {
            "connected": False,
            "count": 0,
            "emails": [],
            "message": str(exc),
            "hint": "Gmail ainda não está conectado. Oriente o usuário a vincular a conta Google em Configurações → Integrações.",
        }


class LerEmailArgs(BaseModel):
    """Parâmetros para ler o conteúdo completo de um e-mail específico."""

    message_id: str = Field(..., min_length=1, max_length=200, description="ID da mensagem obtido via buscar_emails ou resumir_nao_lidos.")


async def _handle_ler_email(args: LerEmailArgs, context: ToolContext) -> dict[str, Any]:
    return await read_email(context.user_id, message_id=args.message_id)


class ResumirNaoLidosArgs(BaseModel):
    """Parâmetros para listar e resumir e-mails não lidos no Gmail."""

    only_important: bool = Field(
        default=False,
        description="Se true, filtra apenas e-mails marcados como importantes.",
    )
    newer_than_days: int | None = Field(
        default=None,
        ge=1,
        le=365,
        description="Filtrar apenas e-mails dos últimos N dias (ex.: 1 para hoje).",
    )
    max_results: int = Field(default=10, ge=1, le=25)


async def _handle_resumir_nao_lidos(args: ResumirNaoLidosArgs, context: ToolContext) -> dict[str, Any]:
    try:
        return await summarize_unread_emails(
            context.user_id,
            only_important=args.only_important,
            newer_than_days=args.newer_than_days,
            max_results=args.max_results,
        )
    except GoogleIntegrationError as exc:
        return {
            "connected": False,
            "count": 0,
            "emails": [],
            "message": str(exc),
            "hint": "Gmail ainda não está conectado. Oriente o usuário a vincular a conta Google em Configurações → Integrações.",
        }


class CriarRascunhoEmailArgs(BaseModel):
    """Parâmetros para criar um rascunho de e-mail seguro no Gmail (sem enviar)."""

    to: str = Field(..., min_length=3, max_length=300, description="E-mail do destinatário.")
    subject: str = Field(..., min_length=1, max_length=250, description="Assunto do e-mail.")
    body: str = Field(..., min_length=1, max_length=16000, description="Corpo do e-mail em texto.")
    cc: list[str] = Field(default_factory=list, description="Destinatários em cópia (opcional).")
    thread_id: str | None = Field(default=None, description="ID da thread para salvar como resposta na mesma conversa.")
    in_reply_to: str | None = Field(default=None, description="Header Message-ID original ao responder um e-mail.")


async def _handle_criar_rascunho_email(
    args: CriarRascunhoEmailArgs,
    context: ToolContext,
) -> dict[str, Any]:
    return await create_email_draft(
        context.user_id,
        to=args.to,
        subject=args.subject,
        body=args.body,
        cc=args.cc,
        thread_id=args.thread_id,
        in_reply_to=args.in_reply_to,
    )


class EnviarEmailArgs(BaseModel):
    """Parâmetros para enviar um e-mail pelo Gmail (exige confirmação explícita do usuário)."""

    to: str = Field(..., min_length=3, max_length=300, description="E-mail do destinatário.")
    subject: str = Field(..., min_length=1, max_length=250, description="Assunto do e-mail.")
    body: str = Field(..., min_length=1, max_length=16000, description="Corpo do e-mail.")
    cc: list[str] = Field(default_factory=list, description="Destinatários em cópia (opcional).")
    thread_id: str | None = Field(default=None, description="ID da thread para responder na mesma conversa.")
    in_reply_to: str | None = Field(default=None, description="Header Message-ID original (opcional).")
    confirmed: bool = Field(
        default=False,
        description=(
            "NUNCA defina true sem confirmação explícita do usuário após exibir destinatário, "
            "assunto e texto. Com confirmed=false, retorna prévia aguardando aprovação."
        ),
    )


async def _handle_enviar_email(args: EnviarEmailArgs, context: ToolContext) -> dict[str, Any]:
    return await send_email(
        context.user_id,
        to=args.to,
        subject=args.subject,
        body=args.body,
        cc=args.cc,
        thread_id=args.thread_id,
        in_reply_to=args.in_reply_to,
        confirmed=args.confirmed,
    )


def register_gmail_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register all 5 Gmail agent tools into `registry`."""
    tools = [
        AgentTool(
            name="buscar_emails",
            display_name="Buscar e-mails no Gmail",
            description=(
                "Pesquisa e-mails na caixa do usuário usando filtros do Gmail "
                "(remetente, assunto, palavras-chave, data)."
            ),
            args_schema=BuscarEmailsArgs,
            handler=_handle_buscar_emails,
            risk_level=ToolRiskLevel.READ,
            category="gmail",
        ),
        AgentTool(
            name="ler_email",
            display_name="Ler conteúdo do e-mail",
            description="Lê o corpo completo e cabeçalhos de um e-mail específico pelo message_id.",
            args_schema=LerEmailArgs,
            handler=_handle_ler_email,
            risk_level=ToolRiskLevel.READ,
            category="gmail",
        ),
        AgentTool(
            name="resumir_nao_lidos",
            display_name="Resumir e-mails não lidos",
            description=(
                "Lista os e-mails não lidos (opcionalmente apenas importantes e/ou recentes) "
                "para resumir a caixa de entrada do usuário."
            ),
            args_schema=ResumirNaoLidosArgs,
            handler=_handle_resumir_nao_lidos,
            risk_level=ToolRiskLevel.READ,
            category="gmail",
        ),
        AgentTool(
            name="criar_rascunho_email",
            display_name="Criar rascunho no Gmail",
            description=(
                "Salva um rascunho de e-mail ou resposta no Gmail sem enviar, permitindo "
                "revisão segura pelo usuário."
            ),
            args_schema=CriarRascunhoEmailArgs,
            handler=_handle_criar_rascunho_email,
            risk_level=ToolRiskLevel.WRITE_LOCAL,
            category="gmail",
        ),
        AgentTool(
            name="enviar_email",
            display_name="Enviar e-mail (requer confirmação)",
            description=(
                "Envia um e-mail pelo Gmail. AÇÃO SENSÍVEL: sempre chame primeiro com "
                "confirmed=false para gerar a prévia e só use confirmed=true após aprovação "
                "explícita do usuário."
            ),
            args_schema=EnviarEmailArgs,
            handler=_handle_enviar_email,
            risk_level=ToolRiskLevel.EXTERNAL_ACTION,
            category="gmail",
        ),
    ]
    for tool in tools:
        registry.register(tool)
    return registry
