"""Authorization dependencies for role-based access control."""

import logging
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status

from app.core.auth import get_current_user
from app.models.user import User, UserRole

logger = logging.getLogger(__name__)


def _log_unauthorized(user: User, request: Request, reason: str) -> None:
    """Log unauthorized access attempt without exposing sensitive data."""
    logger.warning(
        "SECURITY: Unauthorized access | user_id=%s | endpoint=%s | reason=%s | timestamp=%s",
        str(user.id),
        request.url.path,
        reason,
        datetime.now(timezone.utc).isoformat(),
    )


def require_role(allowed_roles: list[UserRole]):
    """Create a FastAPI dependency that validates user role.

    Args:
        allowed_roles: Non-empty list of roles that are permitted access.

    Returns:
        FastAPI dependency function.
    """

    async def _check_role(
        request: Request,
        user: User = Depends(get_current_user),
    ) -> User:
        """Validate that the authenticated user has an allowed role."""
        # Validate role value
        try:
            user_role = UserRole(user.role)
        except ValueError:
            _log_unauthorized(user, request, "invalid_role_value")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Role missing or invalid",
            )

        # Check if user's role is in allowed list
        if user_role not in allowed_roles:
            _log_unauthorized(user, request, f"insufficient_role_{user.role}")
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions",
            )

        return user

    return _check_role


# Shortcut dependency: require owner role
require_owner = require_role([UserRole.OWNER])
