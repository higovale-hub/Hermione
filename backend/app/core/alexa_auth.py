"""Alexa authentication and authorization — validates Skill ID and enforces owner-only access."""

import logging

from fastapi import HTTPException, status
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security_logger import security_logger
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)


class AlexaAuthError(Exception):
    """Custom exception for Alexa authentication/authorization failures."""

    def __init__(self, message: str, status_code: int = 401):
        self.message = message
        self.status_code = status_code
        super().__init__(message)


def validate_skill_id(request_skill_id: str | None) -> None:
    """Validate that the request's Alexa Skill ID matches configuration.

    Args:
        request_skill_id: The skill ID from the incoming request.

    Raises:
        HTTPException: If the skill ID is invalid or doesn't match.
    """
    configured_skill_id = settings.alexa_skill_id
    if not configured_skill_id:
        # If no skill ID configured, skip validation (development mode)
        return

    if not request_skill_id or request_skill_id != configured_skill_id:
        security_logger.log_unauthorized_access(
            ip="alexa",
            endpoint="/alexa",
            user_id=None,
            event_type="invalid_skill_id",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid skill identifier",
        )


async def resolve_alexa_token(access_token: str) -> str | None:
    """Resolve Alexa Account Linking token to Hermione user_id.

    Args:
        access_token: JWT token from Alexa Account Linking.

    Returns:
        User ID string or None if token is invalid.
    """
    if not access_token:
        return None
    try:
        payload = jwt.decode(
            access_token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        user_id = payload.get("user_id")
        return user_id
    except JWTError as e:
        logger.warning("Invalid Alexa access token: %s", e)
        return None


async def validate_alexa_request(
    access_token: str | None,
    skill_id: str | None,
    db: AsyncSession,
) -> User:
    """Validate an Alexa request: verify skill ID, resolve token, enforce owner role.

    This is the main security gate for all Alexa endpoints.
    1. Validates skill_id matches configuration
    2. Resolves the access token to a user
    3. Verifies the user has the 'owner' role

    Args:
        access_token: JWT token from Alexa Account Linking (can be None).
        skill_id: Alexa Skill ID from the request.
        db: Async database session.

    Returns:
        The authenticated owner User.

    Raises:
        HTTPException: If any validation fails.
    """
    # Step 1: Validate Skill ID (before token validation)
    validate_skill_id(skill_id)

    # Step 2: Require valid token (no anonymous fallback)
    if not access_token:
        security_logger.log_unauthorized_access(
            ip="alexa",
            endpoint="/alexa",
            user_id=None,
            event_type="missing_token",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )

    # Step 3: Resolve token to user_id
    user_id = await resolve_alexa_token(access_token)
    if not user_id:
        security_logger.log_unauthorized_access(
            ip="alexa",
            endpoint="/alexa",
            user_id=None,
            event_type="invalid_token",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    # Step 4: Load user from database
    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()

    if user is None:
        security_logger.log_unauthorized_access(
            ip="alexa",
            endpoint="/alexa",
            user_id=user_id,
            event_type="user_not_found",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found",
        )

    # Step 5: Enforce owner-only access
    if user.role != UserRole.OWNER.value:
        security_logger.log_unauthorized_access(
            ip="alexa",
            endpoint="/alexa",
            user_id=str(user.id),
            event_type="non_owner_alexa_access",
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Acesso não autorizado. Esta skill é privada.",
        )

    return user
