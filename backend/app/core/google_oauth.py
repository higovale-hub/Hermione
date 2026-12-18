"""Google OAuth 2.0 & Fernet-encrypted token management for Hermione integrations.

Shared foundation for Google Calendar (Phase 2 - Card #4) and Gmail (Card #5).
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import logging
from typing import Any
from urllib.parse import urlencode
import uuid

from cryptography.fernet import Fernet, InvalidToken
import httpx
from jose import JWTError, jwt
from sqlalchemy import select

from app.config import settings
from app.models.database import async_session
from app.models.integration import UserIntegration

logger = logging.getLogger(__name__)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"

GOOGLE_CALENDAR_SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "openid",
    "email",
]

GOOGLE_GMAIL_SCOPES = [
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
]

GOOGLE_WORKSPACE_SCOPES = [
    "https://www.googleapis.com/auth/calendar",
    "https://www.googleapis.com/auth/gmail.readonly",
    "https://www.googleapis.com/auth/gmail.compose",
    "https://www.googleapis.com/auth/gmail.send",
    "openid",
    "email",
]


def resolve_google_scopes(services: list[str] | None = None) -> list[str]:
    """Build deduplicated Google OAuth scopes for requested services ('calendar', 'gmail')."""
    if not services:
        return list(GOOGLE_WORKSPACE_SCOPES)
    normalized = {s.strip().lower() for s in services if s.strip()}
    scopes: list[str] = ["openid", "email"]
    if "calendar" in normalized:
        scopes.append("https://www.googleapis.com/auth/calendar")
    if "gmail" in normalized:
        scopes.extend(GOOGLE_GMAIL_SCOPES)
    # Deduplicate preserving order
    return list(dict.fromkeys(scopes))


class GoogleIntegrationError(Exception):
    """Raised when Google OAuth or token retrieval cannot proceed."""


def _get_session_factory():
    """Indirection helper for easy test injection with in-memory SQLite."""
    return async_session


def _get_fernet() -> Fernet:
    """Return a Fernet cipher using INTEGRATIONS_ENCRYPTION_KEY or a derived key from JWT_SECRET."""
    raw_key = (getattr(settings, "integrations_encryption_key", "") or "").strip()
    if raw_key:
        try:
            return Fernet(raw_key.encode("utf-8"))
        except Exception:
            digest = hashlib.sha256(raw_key.encode("utf-8")).digest()
            return Fernet(base64.urlsafe_b64encode(digest))

    seed = f"hermione-user-integrations-v1:{settings.jwt_secret}".encode("utf-8")
    derived = base64.urlsafe_b64encode(hashlib.sha256(seed).digest())
    return Fernet(derived)


def encrypt_secret(plaintext: str | None) -> str | None:
    """Encrypt a sensitive token string using Fernet."""
    if not plaintext:
        return None
    return _get_fernet().encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str | None) -> str | None:
    """Decrypt a Fernet-encrypted token string."""
    if not ciphertext:
        return None
    try:
        return _get_fernet().decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise GoogleIntegrationError(
            "Não foi possível descriptografar o token Google. Reconecte sua conta."
        ) from exc


def is_google_oauth_configured() -> bool:
    """Return True if Google OAuth client credentials are configured."""
    return bool(
        (settings.google_client_id or "").strip()
        and (settings.google_client_secret or "").strip()
    )


def create_oauth_state(user_id: str, scopes: list[str] | None = None) -> str:
    """Create a short-lived signed JWT `state` token to prevent CSRF during OAuth."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "type": "google_oauth_state",
        "scopes": list(scopes or GOOGLE_CALENDAR_SCOPES),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=15)).timestamp()),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def verify_oauth_state(state_token: str) -> dict[str, Any]:
    """Validate and decode the OAuth `state` token, returning its payload."""
    try:
        payload = jwt.decode(
            state_token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
    except JWTError as exc:
        raise GoogleIntegrationError("Estado OAuth inválido ou expirado. Tente conectar novamente.") from exc

    if payload.get("type") != "google_oauth_state" or not payload.get("sub"):
        raise GoogleIntegrationError("Estado OAuth inválido.")
    return payload


def build_google_authorize_url(
    user_id: str,
    *,
    scopes: list[str] | None = None,
    redirect_uri: str | None = None,
) -> str:
    """Build the Google OAuth 2.0 consent URL for the authenticated user."""
    if not is_google_oauth_configured():
        raise GoogleIntegrationError(
            "Google OAuth não configurado no servidor (defina GOOGLE_CLIENT_ID e GOOGLE_CLIENT_SECRET)."
        )

    requested_scopes = list(scopes or GOOGLE_WORKSPACE_SCOPES)
    state = create_oauth_state(user_id, requested_scopes)
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": redirect_uri or settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(requested_scopes),
        "access_type": "offline",
        "include_granted_scopes": "true",
        "prompt": "consent",
        "state": state,
    }
    return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"


async def exchange_code_for_tokens(
    code: str,
    *,
    redirect_uri: str | None = None,
) -> dict[str, Any]:
    """Exchange an OAuth authorization `code` for access/refresh tokens + account email."""
    if not is_google_oauth_configured():
        raise GoogleIntegrationError("Google OAuth não configurado no servidor.")

    async with httpx.AsyncClient(timeout=15.0) as client:
        token_resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "code": code,
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "redirect_uri": redirect_uri or settings.google_redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        if token_resp.status_code != 200:
            logger.warning("Google token exchange failed (%s): %s", token_resp.status_code, token_resp.text[:300])
            raise GoogleIntegrationError("Falha ao trocar o código OAuth do Google por tokens.")
        token_data = token_resp.json()

        account_email: str | None = None
        access_token = token_data.get("access_token")
        if access_token:
            try:
                user_resp = await client.get(
                    GOOGLE_USERINFO_URL,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if user_resp.status_code == 200:
                    account_email = user_resp.json().get("email")
            except Exception:
                pass

    token_data["account_email"] = account_email
    return token_data


async def save_google_tokens(
    user_id: str,
    *,
    access_token: str,
    refresh_token: str | None = None,
    expires_in: int | None = 3600,
    scopes: list[str] | None = None,
    account_email: str | None = None,
    extra_data: dict[str, Any] | None = None,
) -> UserIntegration:
    """Encrypt and upsert Google OAuth tokens into `user_integrations`."""
    user_uuid = uuid.UUID(str(user_id))
    expires_at = (
        datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
        if expires_in is not None
        else None
    )

    session_factory = _get_session_factory()
    async with session_factory() as session:
        existing = (
            await session.execute(
                select(UserIntegration).where(
                    UserIntegration.user_id == user_uuid,
                    UserIntegration.provider == "google",
                )
            )
        ).scalar_one_or_none()

        if existing is not None:
            existing.access_token_encrypted = encrypt_secret(access_token)
            if refresh_token:
                existing.refresh_token_encrypted = encrypt_secret(refresh_token)
            existing.token_expires_at = expires_at
            if scopes:
                merged_scopes = sorted(set(existing.scopes or []) | set(scopes))
                existing.scopes = merged_scopes
            if account_email:
                existing.account_email = account_email
            if extra_data:
                existing.extra_data = {**(existing.extra_data or {}), **extra_data}
            existing.is_active = True
            integration = existing
        else:
            integration = UserIntegration(
                user_id=user_uuid,
                provider="google",
                account_email=account_email,
                access_token_encrypted=encrypt_secret(access_token),
                refresh_token_encrypted=encrypt_secret(refresh_token) if refresh_token else None,
                token_expires_at=expires_at,
                scopes=list(scopes or GOOGLE_CALENDAR_SCOPES),
                extra_data=dict(extra_data or {"calendar_id": "primary", "timezone": "America/Sao_Paulo"}),
                is_active=True,
            )
            session.add(integration)

        await session.commit()
        await session.refresh(integration)
        return integration


async def _refresh_google_access_token(refresh_token: str) -> dict[str, Any]:
    """Request a fresh access_token from Google using a stored refresh_token."""
    if not is_google_oauth_configured():
        raise GoogleIntegrationError("Google OAuth não configurado para renovar o token.")

    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": settings.google_client_id,
                "client_secret": settings.google_client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
        )
        if resp.status_code != 200:
            raise GoogleIntegrationError(
                "Não foi possível renovar a sessão do Google. Reconecte sua conta Google."
            )
        return resp.json()


async def get_valid_google_access_token(user_id: str) -> str:
    """Return a valid decrypted Google access token for `user_id`, refreshing if expired."""
    try:
        user_uuid = uuid.UUID(str(user_id))
    except (ValueError, TypeError) as exc:
        raise GoogleIntegrationError("Usuário inválido para acessar a integração Google.") from exc

    session_factory = _get_session_factory()
    async with session_factory() as session:
        integration = (
            await session.execute(
                select(UserIntegration).where(
                    UserIntegration.user_id == user_uuid,
                    UserIntegration.provider == "google",
                    UserIntegration.is_active == True,  # noqa: E712
                )
            )
        ).scalar_one_or_none()

        if integration is None or not integration.access_token_encrypted:
            raise GoogleIntegrationError(
                "Conta Google ainda não conectada. Conecte o Google Calendar em "
                "GET /api/v1/integrations/google/connect para que eu acesse sua agenda."
            )

        now = datetime.now(timezone.utc)
        expires_at = integration.token_expires_at
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        needs_refresh = expires_at is not None and expires_at <= (now + timedelta(seconds=60))
        if not needs_refresh:
            token = decrypt_secret(integration.access_token_encrypted)
            if token:
                return token

        refresh_token = decrypt_secret(integration.refresh_token_encrypted)
        if not refresh_token:
            raise GoogleIntegrationError(
                "Token do Google expirado e sem refresh_token. Reconecte sua conta Google."
            )

        refreshed = await _refresh_google_access_token(refresh_token)
        new_access = refreshed.get("access_token")
        if not new_access:
            raise GoogleIntegrationError("Resposta inválida ao renovar token do Google.")

        integration.access_token_encrypted = encrypt_secret(new_access)
        if refreshed.get("refresh_token"):
            integration.refresh_token_encrypted = encrypt_secret(refreshed["refresh_token"])
        expires_in = int(refreshed.get("expires_in", 3600))
        integration.token_expires_at = now + timedelta(seconds=expires_in)
        await session.commit()
        return new_access


async def get_google_integration_status(user_id: str) -> dict[str, Any]:
    """Return connection status metadata for the authenticated user's Google integration."""
    user_uuid = uuid.UUID(str(user_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        integration = (
            await session.execute(
                select(UserIntegration).where(
                    UserIntegration.user_id == user_uuid,
                    UserIntegration.provider == "google",
                )
            )
        ).scalar_one_or_none()

    connected = bool(
        integration is not None
        and integration.is_active
        and integration.access_token_encrypted
    )
    granted = list(integration.scopes or []) if connected else []
    calendar_enabled = any("calendar" in s for s in granted)
    gmail_enabled = any("gmail" in s for s in granted)
    return {
        "provider": "google",
        "oauth_configured": is_google_oauth_configured(),
        "connected": connected,
        "account_email": integration.account_email if connected else None,
        "scopes": granted,
        "calendar_enabled": calendar_enabled,
        "gmail_enabled": gmail_enabled,
        "expires_at": (
            integration.token_expires_at.isoformat()
            if connected and integration.token_expires_at
            else None
        ),
    }


async def disconnect_google_integration(user_id: str) -> bool:
    """Remove stored Google integration tokens for `user_id`."""
    user_uuid = uuid.UUID(str(user_id))
    session_factory = _get_session_factory()
    async with session_factory() as session:
        integration = (
            await session.execute(
                select(UserIntegration).where(
                    UserIntegration.user_id == user_uuid,
                    UserIntegration.provider == "google",
                )
            )
        ).scalar_one_or_none()
        if integration is None:
            return False
        await session.delete(integration)
        await session.commit()
        return True
