"""External Integrations OAuth 2.0 REST API endpoints (/api/v1/integrations/...)."""

from __future__ import annotations

import html
import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import HTMLResponse

from app.core.auth import get_current_user
from app.core.google_oauth import (
    GOOGLE_WORKSPACE_SCOPES,
    GoogleIntegrationError,
    build_google_authorize_url,
    disconnect_google_integration,
    exchange_code_for_tokens,
    get_google_integration_status,
    resolve_google_scopes,
    save_google_tokens,
    verify_oauth_state,
)
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/google/status")
async def google_status(current_user: User = Depends(get_current_user)):
    """Retorna o status da conexão Google (Calendar/Gmail) do usuário autenticado."""
    return await get_google_integration_status(str(current_user.id))


@router.get("/google/connect")
async def google_connect(
    services: str = Query(
        default="calendar,gmail",
        description="Serviços Google separados por vírgula: 'calendar', 'gmail' ou 'calendar,gmail'.",
    ),
    current_user: User = Depends(get_current_user),
):
    """Gera a URL de autorização OAuth 2.0 do Google (Calendar e/ou Gmail)."""
    requested_services = [s.strip() for s in services.split(",") if s.strip()]
    scopes = resolve_google_scopes(requested_services)
    try:
        authorize_url = build_google_authorize_url(
            str(current_user.id),
            scopes=scopes,
        )
    except GoogleIntegrationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    return {
        "provider": "google",
        "authorize_url": authorize_url,
        "scopes": scopes,
        "services": requested_services or ["calendar", "gmail"],
    }


@router.get("/google/callback", response_class=HTMLResponse)
async def google_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
):
    """Callback OAuth 2.0 do Google: valida `state`, troca `code` por tokens e salva criptografado."""
    if error:
        safe_err = html.escape(error)
        return HTMLResponse(
            status_code=400,
            content=(
                "<!doctype html><html lang='pt-BR'><body style='font-family:sans-serif;background:#121220;color:#eee;padding:40px;text-align:center'>"
                f"<h2>Autorização cancelada</h2><p>Google retornou: {safe_err}</p>"
                "<p>Você pode fechar esta aba e tentar novamente no app da Hermione.</p></body></html>"
            ),
        )

    if not code or not state:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Parâmetros 'code' e 'state' são obrigatórios no callback OAuth.",
        )

    try:
        state_payload = verify_oauth_state(state)
        user_id = str(state_payload["sub"])
        requested_scopes = state_payload.get("scopes") or GOOGLE_WORKSPACE_SCOPES

        token_data = await exchange_code_for_tokens(code)
        access_token = token_data.get("access_token")
        if not access_token:
            raise GoogleIntegrationError("Google não retornou access_token.")

        granted_scopes = (
            token_data["scope"].split()
            if isinstance(token_data.get("scope"), str) and token_data["scope"].strip()
            else requested_scopes
        )

        await save_google_tokens(
            user_id,
            access_token=access_token,
            refresh_token=token_data.get("refresh_token"),
            expires_in=token_data.get("expires_in", 3600),
            scopes=granted_scopes,
            account_email=token_data.get("account_email"),
        )
    except GoogleIntegrationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    account = html.escape(token_data.get("account_email") or "sua conta Google")
    has_cal = any("calendar" in s for s in granted_scopes)
    has_gmail = any("gmail" in s for s in granted_scopes)
    services_label = " + ".join(
        part for part, enabled in (("Google Calendar", has_cal), ("Gmail", has_gmail)) if enabled
    ) or "Google"
    return HTMLResponse(
        status_code=200,
        content=(
            "<!doctype html><html lang='pt-BR'><body style='font-family:sans-serif;background:#121220;color:#eee;padding:48px;text-align:center'>"
            f"<h2 style='color:#2dd4bf'>{services_label} conectado!</h2>"
            f"<p>A conta <strong>{account}</strong> foi vinculada à Hermione com tokens criptografados.</p>"
            "<p>Pode fechar esta aba e voltar para o app da Hermione.</p></body></html>"
        ),
    )


@router.delete("/google/disconnect")
async def google_disconnect(current_user: User = Depends(get_current_user)):
    """Desconecta e remove os tokens OAuth Google armazenados do usuário."""
    removed = await disconnect_google_integration(str(current_user.id))
    return {"provider": "google", "disconnected": removed}
