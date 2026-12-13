"""Firebase Cloud Messaging (FCM HTTP v1) push notification service.

Uses Google Service Account RS256 JWT assertion (via python-jose + httpx,
already present in backend dependencies) to authenticate against FCM HTTP v1
without requiring heavy extra SDKs. Respects per-user NotificationPreference
categories and automatically prunes unregistered tokens.
"""

import json
import logging
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from jose import jwt
from sqlalchemy import select

from app.config import settings
from app.models.database import async_session
from app.models.notification import (
    DEFAULT_NOTIFICATION_PREFERENCES,
    NotificationPreference,
    PushToken,
)

logger = logging.getLogger(__name__)

_FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_GOOGLE_TOKEN_URI = "https://oauth2.googleapis.com/token"
_MAX_TITLE_LEN = 50
_MAX_BODY_LEN = 200


@dataclass
class PushDeliveryResult:
    """Summary of a push notification dispatch attempt."""

    sent: int = 0
    failed: int = 0
    skipped: bool = False
    reason: str | None = None


class FCMService:
    """Sends push notifications to user devices via FCM HTTP v1."""

    def __init__(
        self,
        project_id: str | None = None,
        credentials_path: str | None = None,
    ):
        self._project_id = project_id if project_id is not None else settings.fcm_project_id
        self._credentials_path = (
            credentials_path if credentials_path is not None else settings.fcm_credentials_path
        )
        self._service_account: dict[str, Any] | None = None
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0

    @property
    def is_configured(self) -> bool:
        """Return True if FCM credentials file and project ID are configured."""
        return bool(self._credentials_path and Path(self._credentials_path).is_file())

    def _load_service_account(self) -> dict[str, Any] | None:
        if self._service_account is not None:
            return self._service_account
        if not self._credentials_path:
            return None
        path = Path(self._credentials_path)
        if not path.is_file():
            logger.warning("FCM credentials file not found: %s", self._credentials_path)
            return None
        with path.open("r", encoding="utf-8") as f:
            self._service_account = json.load(f)
        if not self._project_id:
            self._project_id = self._service_account.get("project_id", "")
        return self._service_account

    async def _get_oauth_token(self) -> str | None:
        """Obtain (or return cached) Google OAuth2 access token for FCM v1."""
        now = time.time()
        if self._access_token and now < (self._token_expires_at - 60):
            return self._access_token

        sa = self._load_service_account()
        if not sa:
            return None

        client_email = sa.get("client_email")
        private_key = sa.get("private_key")
        token_uri = sa.get("token_uri", _GOOGLE_TOKEN_URI)
        if not client_email or not private_key:
            logger.error("Invalid FCM service account JSON: missing client_email or private_key")
            return None

        assertion = jwt.encode(
            {
                "iss": client_email,
                "scope": _FCM_SCOPE,
                "aud": token_uri,
                "iat": int(now),
                "exp": int(now) + 3600,
            },
            private_key,
            algorithm="RS256",
        )

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                token_uri,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
            )
            resp.raise_for_status()
            token_data = resp.json()

        self._access_token = token_data["access_token"]
        self._token_expires_at = now + int(token_data.get("expires_in", 3600))
        return self._access_token

    async def _is_category_enabled(self, user_uuid: uuid.UUID, category: str) -> bool:
        """Check whether the user has this notification category enabled."""
        async with async_session() as session:
            result = await session.execute(
                select(NotificationPreference).where(
                    NotificationPreference.user_id == user_uuid
                )
            )
            pref = result.scalar_one_or_none()
            if pref and isinstance(pref.enabled, dict) and category in pref.enabled:
                return bool(pref.enabled[category])
        return bool(DEFAULT_NOTIFICATION_PREFERENCES.get(category, True))

    async def _get_user_tokens(self, user_uuid: uuid.UUID) -> list[PushToken]:
        async with async_session() as session:
            result = await session.execute(
                select(PushToken).where(PushToken.user_id == user_uuid)
            )
            return list(result.scalars().all())

    async def _delete_stale_token(self, token_id: uuid.UUID) -> None:
        try:
            async with async_session() as session:
                async with session.begin():
                    result = await session.execute(
                        select(PushToken).where(PushToken.id == token_id)
                    )
                    token_row = result.scalar_one_or_none()
                    if token_row is not None:
                        await session.delete(token_row)
        except Exception as e:
            logger.debug("Failed to prune stale push token %s: %s", token_id, e)

    async def send_to_user(
        self,
        user_id: str | uuid.UUID,
        category: str,
        title: str,
        body: str,
        data: dict[str, Any] | None = None,
    ) -> PushDeliveryResult:
        """Send a push notification to all registered devices of a user.

        Honors per-category NotificationPreference and truncates title/body
        to spec limits (50 / 200 chars).
        """
        user_uuid = uuid.UUID(user_id) if isinstance(user_id, str) else user_id

        if not await self._is_category_enabled(user_uuid, category):
            return PushDeliveryResult(skipped=True, reason=f"Category '{category}' disabled by user")

        tokens = await self._get_user_tokens(user_uuid)
        if not tokens:
            return PushDeliveryResult(skipped=True, reason="No push tokens registered")

        if not self.is_configured:
            logger.info(
                "FCM not configured — skipping live push dispatch (category=%s, tokens=%d)",
                category,
                len(tokens),
            )
            return PushDeliveryResult(skipped=True, reason="FCM credentials not configured")

        access_token = await self._get_oauth_token()
        if not access_token or not self._project_id:
            return PushDeliveryResult(skipped=True, reason="Failed to obtain FCM OAuth token")

        safe_title = title.strip()[:_MAX_TITLE_LEN]
        safe_body = body.strip()[:_MAX_BODY_LEN]
        payload_data = {
            "category": category,
            "data": json.dumps(data or {}, ensure_ascii=False),
        }

        url = f"https://fcm.googleapis.com/v1/projects/{self._project_id}/messages:send"
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

        sent = 0
        failed = 0
        async with httpx.AsyncClient(timeout=10.0) as client:
            for token_row in tokens:
                message_body = {
                    "message": {
                        "token": token_row.token,
                        "notification": {
                            "title": safe_title,
                            "body": safe_body,
                        },
                        "data": payload_data,
                    }
                }
                try:
                    resp = await client.post(url, headers=headers, json=message_body)
                    if resp.status_code == 200:
                        sent += 1
                    else:
                        failed += 1
                        if resp.status_code == 404 or "UNREGISTERED" in resp.text:
                            await self._delete_stale_token(token_row.id)
                        logger.warning(
                            "FCM send failed (status=%d) for token %s: %s",
                            resp.status_code,
                            token_row.id,
                            resp.text[:200],
                        )
                except Exception as e:
                    failed += 1
                    logger.warning("FCM send error for token %s: %s", token_row.id, e)

        return PushDeliveryResult(sent=sent, failed=failed)


fcm_service = FCMService()
