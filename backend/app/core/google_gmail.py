"""Async Gmail API v1 client for Hermione (search, read, unread summary, drafts, safe send)."""

from __future__ import annotations

import base64
from email.message import EmailMessage
import html
import logging
import re
from typing import Any

import httpx

from app.core.google_oauth import GoogleIntegrationError, get_valid_google_access_token

logger = logging.getLogger(__name__)

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1/users/me"
MAX_BODY_CHARS = 6000


def _decode_b64url(data: str | None) -> str:
    if not data:
        return ""
    padding = "=" * ((4 - len(data) % 4) % 4)
    try:
        raw = base64.urlsafe_b64decode((data + padding).encode("ascii"))
        return raw.decode("utf-8", errors="replace")
    except Exception:
        return ""


def _strip_html_tags(raw_html: str) -> str:
    no_style = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.I | re.S)
    no_tags = re.sub(r"<[^>]+>", " ", no_style)
    unescaped = html.unescape(no_tags)
    return re.sub(r"\s+", " ", unescaped).strip()


def _extract_headers(payload: dict[str, Any]) -> dict[str, str]:
    headers = {}
    for h in payload.get("headers") or []:
        if isinstance(h, dict) and h.get("name"):
            headers[h["name"].lower()] = str(h.get("value") or "")
    return headers


def _extract_body_text(payload: dict[str, Any]) -> str:
    """Recursively extract readable text from a Gmail MIME message payload."""
    mime = (payload.get("mimeType") or "").lower()
    body_data = (payload.get("body") or {}).get("data")

    if mime == "text/plain" and body_data:
        return _decode_b64url(body_data).strip()

    parts = payload.get("parts") or []
    plain_chunks: list[str] = []
    html_chunks: list[str] = []

    for part in parts:
        if not isinstance(part, dict):
            continue
        p_mime = (part.get("mimeType") or "").lower()
        p_data = (part.get("body") or {}).get("data")
        if p_mime == "text/plain" and p_data:
            plain_chunks.append(_decode_b64url(p_data).strip())
        elif p_mime == "text/html" and p_data:
            html_chunks.append(_strip_html_tags(_decode_b64url(p_data)))
        elif part.get("parts"):
            nested = _extract_body_text(part)
            if nested:
                plain_chunks.append(nested)

    if plain_chunks:
        return "\n\n".join(c for c in plain_chunks if c)
    if html_chunks:
        return "\n\n".join(c for c in html_chunks if c)
    if mime == "text/html" and body_data:
        return _strip_html_tags(_decode_b64url(body_data))
    if body_data:
        return _decode_b64url(body_data).strip()
    return ""


def _build_raw_rfc2822(
    *,
    to: str,
    subject: str,
    body: str,
    cc: list[str] | None = None,
    in_reply_to: str | None = None,
) -> str:
    """Build a base64url-encoded RFC 2822 UTF-8 email message."""
    msg = EmailMessage()
    msg["To"] = to.strip()
    msg["Subject"] = subject.strip()
    if cc:
        cleaned_cc = [addr.strip() for addr in cc if addr.strip()]
        if cleaned_cc:
            msg["Cc"] = ", ".join(cleaned_cc)
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to.strip()
        msg["References"] = in_reply_to.strip()
    msg.set_content(body, subtype="plain", charset="utf-8")
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


async def _gmail_request(
    user_id: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Perform an authenticated HTTP request to Gmail API v1."""
    access_token = await get_valid_google_access_token(user_id)
    url = f"{GMAIL_API_BASE}{path}"
    headers = {"Authorization": f"Bearer {access_token}"}

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.request(
            method,
            url,
            headers=headers,
            params=params,
            json=json_body,
        )

    if resp.status_code == 204:
        return {}
    if resp.status_code in (401, 403):
        raise GoogleIntegrationError(
            "Permissão do Gmail expirada ou não autorizada. Reconecte sua conta Google "
            "com escopos do Gmail em GET /api/v1/integrations/google/connect?services=calendar,gmail."
        )
    if resp.status_code == 404:
        raise GoogleIntegrationError("E-mail ou rascunho não encontrado no Gmail.")
    if resp.status_code >= 400:
        logger.warning("Gmail API error (%s): %s", resp.status_code, resp.text[:300])
        raise GoogleIntegrationError(f"Erro na API do Gmail (HTTP {resp.status_code}).")

    return resp.json() if resp.text else {}


async def _fetch_message_metadata(user_id: str, message_id: str) -> dict[str, Any]:
    raw = await _gmail_request(
        user_id,
        "GET",
        f"/messages/{message_id}",
        params={
            "format": "metadata",
            "metadataHeaders": ["From", "To", "Subject", "Date", "Message-ID"],
        },
    )
    payload = raw.get("payload") or {}
    headers = _extract_headers(payload)
    labels = raw.get("labelIds") or []
    return {
        "id": raw.get("id", message_id),
        "thread_id": raw.get("threadId", ""),
        "from": headers.get("from", ""),
        "to": headers.get("to", ""),
        "subject": headers.get("subject", "(Sem assunto)"),
        "date": headers.get("date", ""),
        "message_id_header": headers.get("message-id", ""),
        "snippet": html.unescape(raw.get("snippet") or ""),
        "is_unread": "UNREAD" in labels,
        "is_important": "IMPORTANT" in labels or "STARRED" in labels,
        "labels": labels,
    }


async def search_emails(
    user_id: str,
    *,
    query: str,
    max_results: int = 10,
) -> dict[str, Any]:
    """Search Gmail messages using Gmail search syntax (e.g. 'from:financeiro newer_than:2d')."""
    listing = await _gmail_request(
        user_id,
        "GET",
        "/messages",
        params={"q": query.strip(), "maxResults": max(1, min(25, max_results))},
    )
    refs = listing.get("messages") or []
    emails: list[dict[str, Any]] = []
    for ref in refs[:max_results]:
        msg_id = ref.get("id")
        if msg_id:
            emails.append(await _fetch_message_metadata(user_id, msg_id))

    return {
        "query": query.strip(),
        "count": len(emails),
        "estimated_total": listing.get("resultSizeEstimate", len(emails)),
        "emails": emails,
    }


async def read_email(user_id: str, *, message_id: str) -> dict[str, Any]:
    """Read full details and decoded plain text body of a specific Gmail message."""
    raw = await _gmail_request(
        user_id,
        "GET",
        f"/messages/{message_id}",
        params={"format": "full"},
    )
    payload = raw.get("payload") or {}
    headers = _extract_headers(payload)
    body_text = _extract_body_text(payload)
    truncated = len(body_text) > MAX_BODY_CHARS
    if truncated:
        body_text = body_text[:MAX_BODY_CHARS] + "\n...[conteúdo truncado]"

    return {
        "id": raw.get("id", message_id),
        "thread_id": raw.get("threadId", ""),
        "from": headers.get("from", ""),
        "to": headers.get("to", ""),
        "cc": headers.get("cc", ""),
        "subject": headers.get("subject", "(Sem assunto)"),
        "date": headers.get("date", ""),
        "message_id_header": headers.get("message-id", ""),
        "snippet": html.unescape(raw.get("snippet") or ""),
        "body": body_text,
        "truncated": truncated,
        "labels": raw.get("labelIds") or [],
    }


async def summarize_unread_emails(
    user_id: str,
    *,
    only_important: bool = False,
    newer_than_days: int | None = None,
    max_results: int = 10,
) -> dict[str, Any]:
    """Retrieve unread emails (optionally filtered to important/recent) for summarization."""
    parts = ["is:unread"]
    if only_important:
        parts.append("is:important")
    if newer_than_days is not None and newer_than_days > 0:
        parts.append(f"newer_than:{newer_than_days}d")

    query = " ".join(parts)
    result = await search_emails(user_id, query=query, max_results=max_results)
    return {
        **result,
        "only_important": only_important,
        "newer_than_days": newer_than_days,
    }


async def create_email_draft(
    user_id: str,
    *,
    to: str,
    subject: str,
    body: str,
    cc: list[str] | None = None,
    thread_id: str | None = None,
    in_reply_to: str | None = None,
) -> dict[str, Any]:
    """Create a safe draft email in the user's Gmail Drafts folder (does not send)."""
    raw_b64 = _build_raw_rfc2822(
        to=to,
        subject=subject,
        body=body,
        cc=cc,
        in_reply_to=in_reply_to,
    )
    message_payload: dict[str, Any] = {"raw": raw_b64}
    if thread_id:
        message_payload["threadId"] = thread_id.strip()

    resp = await _gmail_request(
        user_id,
        "POST",
        "/drafts",
        json_body={"message": message_payload},
    )
    msg_meta = resp.get("message") or {}
    return {
        "draft_created": True,
        "draft_id": resp.get("id", ""),
        "message_id": msg_meta.get("id", ""),
        "thread_id": msg_meta.get("threadId", thread_id or ""),
        "to": to.strip(),
        "subject": subject.strip(),
        "body_preview": body[:300],
    }


async def send_email(
    user_id: str,
    *,
    to: str,
    subject: str,
    body: str,
    cc: list[str] | None = None,
    thread_id: str | None = None,
    in_reply_to: str | None = None,
    confirmed: bool = False,
) -> dict[str, Any]:
    """Send an email via Gmail ONLY when `confirmed=True` (Human-in-the-Loop safeguard)."""
    if not confirmed:
        return {
            "sent": False,
            "requires_confirmation": True,
            "action": "enviar_email",
            "preview": {
                "to": to.strip(),
                "cc": [c.strip() for c in (cc or []) if c.strip()],
                "subject": subject.strip(),
                "body": body,
                "thread_id": thread_id,
            },
            "message": (
                "Envio de e-mail é uma ação externa sensível. Apresente destinatário, assunto e "
                "conteúdo acima ao usuário e peça confirmação explícita antes de reenviar com "
                "confirmed=true (ou salve como rascunho com criar_rascunho_email)."
            ),
        }

    raw_b64 = _build_raw_rfc2822(
        to=to,
        subject=subject,
        body=body,
        cc=cc,
        in_reply_to=in_reply_to,
    )
    payload: dict[str, Any] = {"raw": raw_b64}
    if thread_id:
        payload["threadId"] = thread_id.strip()

    resp = await _gmail_request(
        user_id,
        "POST",
        "/messages/send",
        json_body=payload,
    )
    return {
        "sent": True,
        "requires_confirmation": False,
        "message_id": resp.get("id", ""),
        "thread_id": resp.get("threadId", thread_id or ""),
        "to": to.strip(),
        "subject": subject.strip(),
    }
