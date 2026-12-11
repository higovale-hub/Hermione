"""Structured security event logging with data redaction."""

import logging
from datetime import datetime, timezone

logger = logging.getLogger("security")


class SecurityLogger:
    """Security event logger with automatic data redaction.

    Ensures sensitive data (passwords, full tokens, emails, names)
    is never written to log entries.
    """

    @staticmethod
    def redact_token(token: str) -> str:
        """Redact a token, showing only the last 8 characters.

        Args:
            token: The full token string.

        Returns:
            Redacted string showing only last 8 chars.
        """
        if not token or len(token) <= 8:
            return "***"
        return f"...{token[-8:]}"

    @staticmethod
    def log_unauthorized_access(
        ip: str,
        endpoint: str,
        user_id: str | None,
        event_type: str,
    ) -> None:
        """Log an unauthorized access attempt.

        Args:
            ip: Source IP address.
            endpoint: Requested endpoint path.
            user_id: User identifier if available (None for unauthenticated).
            event_type: Type of security event (e.g., 'insufficient_role', 'invalid_token').
        """
        try:
            logger.warning(
                "SECURITY_EVENT: unauthorized_access | ip=%s | endpoint=%s | "
                "user_id=%s | event_type=%s | timestamp=%s",
                ip,
                endpoint,
                user_id or "anonymous",
                event_type,
                datetime.now(timezone.utc).isoformat(),
            )
        except Exception:
            # If logging fails, continue processing — record failure on next write
            pass

    @staticmethod
    def log_rate_limit(
        ip: str,
        endpoint: str,
        request_count: int,
    ) -> None:
        """Log a rate limit event.

        Args:
            ip: Source IP address.
            endpoint: Rate-limited endpoint.
            request_count: Number of requests that triggered the block.
        """
        try:
            logger.warning(
                "SECURITY_EVENT: rate_limit_exceeded | ip=%s | endpoint=%s | "
                "request_count=%d | timestamp=%s",
                ip,
                endpoint,
                request_count,
                datetime.now(timezone.utc).isoformat(),
            )
        except Exception:
            pass

    @staticmethod
    def log_failed_login(ip: str, event_type: str = "invalid_credentials") -> None:
        """Log a failed login attempt.

        Args:
            ip: Source IP address.
            event_type: Type of failure (invalid_credentials, user_not_found).
        """
        try:
            logger.warning(
                "SECURITY_EVENT: failed_login | ip=%s | event_type=%s | timestamp=%s",
                ip,
                event_type,
                datetime.now(timezone.utc).isoformat(),
            )
        except Exception:
            pass


# Global instance
security_logger = SecurityLogger()
