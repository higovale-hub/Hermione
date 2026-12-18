"""Tests for Gmail integration: OAuth scopes, MIME decoding, drafts, safe send, and ReAct workflow."""

from __future__ import annotations

import base64
import json
from typing import Any
from unittest.mock import AsyncMock, patch

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
import pytest

from app.core.google_oauth import build_google_authorize_url, resolve_google_scopes
from app.core.react_agent import run_react_loop
from app.core.tool_registry import ToolContext, ToolRiskLevel, default_tool_registry


class _ScriptedGmailLLM:
    supports_tool_calling = True
    provider_name = "scripted_gmail_llm"

    def __init__(self, turns: list[AIMessage]) -> None:
        self.turns = list(turns)

    def bind_tools(self, tools: list[Any]) -> "_ScriptedGmailLLM":
        return self

    async def ainvoke(self, messages: list[Any]) -> AIMessage:
        return self.turns.pop(0) if self.turns else AIMessage(content="Pronto!")


def _b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode("utf-8")).decode("ascii").rstrip("=")


class TestGmailOAuthAndRegistration:
    """Tests for Gmail OAuth scopes and ToolRegistry registration."""

    def test_google_oauth_includes_calendar_and_gmail_scopes(self):
        scopes = resolve_google_scopes(["calendar", "gmail"])
        assert "https://www.googleapis.com/auth/calendar" in scopes
        assert "https://www.googleapis.com/auth/gmail.readonly" in scopes
        assert "https://www.googleapis.com/auth/gmail.compose" in scopes
        assert "https://www.googleapis.com/auth/gmail.send" in scopes

        with (
            patch("app.core.google_oauth.settings.google_client_id", "cid-gmail"),
            patch("app.core.google_oauth.settings.google_client_secret", "csec-gmail"),
        ):
            url = build_google_authorize_url("user-1", scopes=scopes)
        assert "gmail.readonly" in url
        assert "gmail.compose" in url

    def test_all_5_gmail_tools_registered_with_expected_risk_levels(self):
        tools = {t.name: t for t in default_tool_registry.list_tools(categories=["gmail"])}
        assert set(tools.keys()) == {
            "buscar_emails",
            "ler_email",
            "resumir_nao_lidos",
            "criar_rascunho_email",
            "enviar_email",
        }
        assert tools["buscar_emails"].risk_level == ToolRiskLevel.READ
        assert tools["ler_email"].risk_level == ToolRiskLevel.READ
        assert tools["resumir_nao_lidos"].risk_level == ToolRiskLevel.READ
        assert tools["criar_rascunho_email"].risk_level == ToolRiskLevel.WRITE_LOCAL
        assert tools["enviar_email"].risk_level == ToolRiskLevel.EXTERNAL_ACTION


class TestGmailToolsOperations:
    """Tests for search, MIME read, unread summary, draft creation, and confirmation-gated send."""

    @pytest.mark.asyncio
    async def test_buscar_ler_and_resumir_nao_lidos_decode_utf8_mime(self):
        ctx = ToolContext(user_id="user-1", conversation_id="conv-gm-1")

        async def _fake_gmail_req(user_id, method, path, params=None, json_body=None):
            if path == "/messages":
                return {
                    "messages": [{"id": "msg-fin-1", "threadId": "thr-fin-1"}],
                    "resultSizeEstimate": 1,
                }
            if path == "/messages/msg-fin-1" and (params or {}).get("format") == "metadata":
                return {
                    "id": "msg-fin-1",
                    "threadId": "thr-fin-1",
                    "snippet": "Segue nota fiscal referente à prestação de serviços.",
                    "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "Financeiro <financeiro@empresa.com>"},
                            {"name": "To", "value": "higo@gmail.com"},
                            {"name": "Subject", "value": "Nota Fiscal de Dezembro"},
                            {"name": "Date", "value": "Fri, 18 Dec 2026 09:00:00 -0300"},
                            {"name": "Message-ID", "value": "<nf123@empresa.com>"},
                        ]
                    },
                }
            if path == "/messages/msg-fin-1" and (params or {}).get("format") == "full":
                return {
                    "id": "msg-fin-1",
                    "threadId": "thr-fin-1",
                    "snippet": "Segue nota fiscal...",
                    "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                    "payload": {
                        "mimeType": "multipart/alternative",
                        "headers": [
                            {"name": "From", "value": "Financeiro <financeiro@empresa.com>"},
                            {"name": "Subject", "value": "Nota Fiscal de Dezembro"},
                            {"name": "Message-ID", "value": "<nf123@empresa.com>"},
                        ],
                        "parts": [
                            {
                                "mimeType": "text/plain",
                                "body": {
                                    "data": _b64("Olá Higo,\nConfirmar recebimento da nota fiscal nº 42 até amanhã.\nObrigado!")
                                },
                            }
                        ],
                    },
                }
            return {}

        with patch("app.core.google_gmail._gmail_request", side_effect=_fake_gmail_req):
            unread_ev = await default_tool_registry.execute(
                "resumir_nao_lidos",
                {"only_important": True, "newer_than_days": 1},
                ctx,
            )
            read_ev = await default_tool_registry.execute(
                "ler_email",
                {"message_id": "msg-fin-1"},
                ctx,
            )

        assert unread_ev.status == "success"
        unread_data = json.loads(unread_ev.result)
        assert unread_data["count"] == 1
        assert unread_data["emails"][0]["is_important"] is True
        assert unread_data["emails"][0]["subject"] == "Nota Fiscal de Dezembro"

        assert read_ev.status == "success"
        read_data = json.loads(read_ev.result)
        assert "nota fiscal nº 42" in read_data["body"]

    @pytest.mark.asyncio
    async def test_enviar_email_blocks_without_confirmation_and_sends_when_confirmed(self):
        ctx = ToolContext(user_id="user-1", conversation_id="conv-gm-2")

        mock_req = AsyncMock(return_value={"id": "sent-999", "threadId": "thr-fin-1"})
        with patch("app.core.google_gmail._gmail_request", mock_req):
            # 1. Default confirmed=False MUST NOT call Gmail API
            preview_ev = await default_tool_registry.execute(
                "enviar_email",
                {
                    "to": "financeiro@empresa.com",
                    "subject": "Re: Nota Fiscal de Dezembro",
                    "body": "Recebido, obrigado!",
                },
                ctx,
            )
            assert preview_ev.status == "success"
            preview_data = json.loads(preview_ev.result)
            assert preview_data["sent"] is False
            assert preview_data["requires_confirmation"] is True
            mock_req.assert_not_awaited()

            # 2. Explicit confirmed=True sends the email
            sent_ev = await default_tool_registry.execute(
                "enviar_email",
                {
                    "to": "financeiro@empresa.com",
                    "subject": "Re: Nota Fiscal de Dezembro",
                    "body": "Recebido, obrigado!",
                    "thread_id": "thr-fin-1",
                    "confirmed": True,
                },
                ctx,
            )
            sent_data = json.loads(sent_ev.result)
            assert sent_data["sent"] is True
            assert sent_data["message_id"] == "sent-999"
            mock_req.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_react_acceptance_summarize_important_today_and_draft_reply_financeiro(self):
        """Acceptance criterion: 'Resume meus e-mails importantes de hoje e prepara um rascunho respondendo o financeiro'."""
        ctx = ToolContext(user_id="user-1", conversation_id="conv-gm-accept")

        async def _fake_gmail_req(user_id, method, path, params=None, json_body=None):
            if method == "GET" and path == "/messages":
                return {"messages": [{"id": "msg-fin-1", "threadId": "thr-fin-1"}], "resultSizeEstimate": 1}
            if method == "GET" and path == "/messages/msg-fin-1" and (params or {}).get("format") == "metadata":
                return {
                    "id": "msg-fin-1",
                    "threadId": "thr-fin-1",
                    "snippet": "Favor confirmar recebimento da NF de dezembro.",
                    "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                    "payload": {
                        "headers": [
                            {"name": "From", "value": "financeiro@empresa.com"},
                            {"name": "Subject", "value": "Nota Fiscal de Dezembro"},
                            {"name": "Message-ID", "value": "<nf123@empresa.com>"},
                        ]
                    },
                }
            if method == "GET" and path == "/messages/msg-fin-1" and (params or {}).get("format") == "full":
                return {
                    "id": "msg-fin-1",
                    "threadId": "thr-fin-1",
                    "labelIds": ["INBOX", "UNREAD", "IMPORTANT"],
                    "payload": {
                        "mimeType": "text/plain",
                        "headers": [
                            {"name": "From", "value": "financeiro@empresa.com"},
                            {"name": "Subject", "value": "Nota Fiscal de Dezembro"},
                            {"name": "Message-ID", "value": "<nf123@empresa.com>"},
                        ],
                        "body": {"data": _b64("Olá! Pode confirmar o recebimento da NF de dezembro?")},
                    },
                }
            if method == "POST" and path == "/drafts":
                return {
                    "id": "draft-fin-001",
                    "message": {"id": "msg-draft-1", "threadId": "thr-fin-1"},
                }
            return {}

        llm = _ScriptedGmailLLM(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "g1",
                            "name": "resumir_nao_lidos",
                            "args": {"only_important": True, "newer_than_days": 1},
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[{"id": "g2", "name": "ler_email", "args": {"message_id": "msg-fin-1"}}],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "id": "g3",
                            "name": "criar_rascunho_email",
                            "args": {
                                "to": "financeiro@empresa.com",
                                "subject": "Re: Nota Fiscal de Dezembro",
                                "body": "Olá! Confirmo o recebimento da nota fiscal de dezembro. Obrigado!",
                                "thread_id": "thr-fin-1",
                                "in_reply_to": "<nf123@empresa.com>",
                            },
                        }
                    ],
                ),
                AIMessage(
                    content="Você tem 1 e-mail importante de hoje do Financeiro pedindo confirmação da NF de dezembro. Já salvei um rascunho de resposta pronto no seu Gmail!"
                ),
            ]
        )

        with patch("app.core.google_gmail._gmail_request", side_effect=_fake_gmail_req):
            result = await run_react_loop(
                [
                    SystemMessage(content="Você é a Hermione."),
                    HumanMessage(
                        content="Resume meus e-mails importantes de hoje e prepara um rascunho respondendo o financeiro"
                    ),
                ],
                context=ctx,
                registry=default_tool_registry,
                llm=llm,
            )

        assert [e.name for e in result.tool_events] == [
            "resumir_nao_lidos",
            "ler_email",
            "criar_rascunho_email",
        ]
        assert all(e.status == "success" for e in result.tool_events)
        assert "rascunho" in result.content.lower()
