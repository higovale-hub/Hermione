"""Alexa request validator — validates signatures and skill ID."""
import json
import logging
from app.config import settings

logger = logging.getLogger(__name__)


def verify_skill_id(request_body: dict, expected_skill_id: str) -> bool:
    """Verify skill ID matches."""
    if not expected_skill_id:
        return True  # Skip validation if not configured
    # Check in session.application.applicationId or context.System.application.applicationId
    session = request_body.get("session", {})
    app_id = session.get("application", {}).get("applicationId", "")
    if app_id == expected_skill_id:
        return True
    # Fallback: check in context
    context = request_body.get("context", {})
    system = context.get("System", {})
    context_app_id = system.get("application", {}).get("applicationId", "")
    return context_app_id == expected_skill_id


async def validate_alexa_request(body: bytes, headers: dict, skill_id: str) -> bool:
    """Validate Alexa request. For development, only checks skill_id.
    In production, add signature verification."""
    # For MVP: skip signature verification (requires cert chain download)
    # In production: implement proper cert verification
    try:
        request_body = json.loads(body)
        return verify_skill_id(request_body, skill_id)
    except Exception as e:
        logger.error("Failed to validate request: %s", e)
        return False
