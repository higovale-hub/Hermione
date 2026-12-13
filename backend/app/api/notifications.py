"""Notifications API endpoints (push token registration & category preferences)."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.core.fcm_service import fcm_service
from app.models.database import get_db
from app.models.notification import (
    DEFAULT_NOTIFICATION_PREFERENCES,
    NotificationPreference,
    PushToken,
)
from app.models.user import User

router = APIRouter()

VALID_NOTIFICATION_CATEGORIES = set(DEFAULT_NOTIFICATION_PREFERENCES.keys())


class RegisterPushTokenRequest(BaseModel):
    token: str = Field(..., min_length=1, max_length=512)
    platform: Literal["android", "ios", "web", "unknown"] = "unknown"


class RegisterPushTokenResponse(BaseModel):
    success: bool = True
    platform: str
    message: str = "Push token registrado com sucesso"


class NotificationPreferencesPayload(BaseModel):
    enabled: dict[str, bool]


@router.post("/register", response_model=RegisterPushTokenResponse)
async def register_push_token(
    request: RegisterPushTokenRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register or update a device push notification token for the current user."""
    result = await db.execute(
        select(PushToken).where(
            PushToken.user_id == current_user.id,
            PushToken.token == request.token,
        )
    )
    existing = result.scalar_one_or_none()

    if existing is not None:
        existing.platform = request.platform
        existing.updated_at = datetime.now(timezone.utc)
    else:
        token_entry = PushToken(
            user_id=current_user.id,
            token=request.token,
            platform=request.platform,
        )
        db.add(token_entry)

    await db.flush()
    return RegisterPushTokenResponse(platform=request.platform)


@router.get("/preferences", response_model=NotificationPreferencesPayload)
async def get_notification_preferences(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Get notification category preferences for the current user."""
    result = await db.execute(
        select(NotificationPreference).where(
            NotificationPreference.user_id == current_user.id
        )
    )
    pref = result.scalar_one_or_none()

    merged = dict(DEFAULT_NOTIFICATION_PREFERENCES)
    if pref and isinstance(pref.enabled, dict):
        for key, value in pref.enabled.items():
            if key in VALID_NOTIFICATION_CATEGORIES:
                merged[key] = bool(value)

    return NotificationPreferencesPayload(enabled=merged)


@router.put("/preferences", response_model=NotificationPreferencesPayload)
async def update_notification_preferences(
    request: NotificationPreferencesPayload,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Update notification category preferences for the current user."""
    invalid_keys = set(request.enabled.keys()) - VALID_NOTIFICATION_CATEGORIES
    if invalid_keys:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Categorias de notificação inválidas: {sorted(invalid_keys)}",
        )

    result = await db.execute(
        select(NotificationPreference).where(
            NotificationPreference.user_id == current_user.id
        )
    )
    pref = result.scalar_one_or_none()

    merged = dict(DEFAULT_NOTIFICATION_PREFERENCES)
    if pref and isinstance(pref.enabled, dict):
        merged.update(pref.enabled)
    merged.update(request.enabled)

    if pref is None:
        pref = NotificationPreference(
            user_id=current_user.id,
            enabled=merged,
        )
        db.add(pref)
    else:
        pref.enabled = merged
        pref.updated_at = datetime.now(timezone.utc)

    await db.flush()
    return NotificationPreferencesPayload(enabled=merged)


class TestNotificationRequest(BaseModel):
    category: Literal["sensor_alert", "routine_complete", "hermione_message"] = "hermione_message"
    title: str = Field(default="Hermione", min_length=1, max_length=50)
    body: str = Field(default="Notificação de teste da Hermione.", min_length=1, max_length=200)


class TestNotificationResponse(BaseModel):
    sent: int
    failed: int
    skipped: bool
    reason: str | None = None
    fcm_configured: bool


@router.post("/test", response_model=TestNotificationResponse)
async def send_test_notification(
    request: TestNotificationRequest,
    current_user: User = Depends(get_current_user),
):
    """Dispatch a test push notification via FCM to the authenticated user's devices."""
    result = await fcm_service.send_to_user(
        user_id=current_user.id,
        category=request.category,
        title=request.title,
        body=request.body,
        data={"test": True},
    )
    return TestNotificationResponse(
        sent=result.sent,
        failed=result.failed,
        skipped=result.skipped,
        reason=result.reason,
        fcm_configured=fcm_service.is_configured,
    )
