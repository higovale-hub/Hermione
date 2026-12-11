"""Identity Resolver - Person identification by name and Redis caching."""

import re
import logging
from datetime import datetime, timezone

import redis.asyncio as aioredis
from sqlalchemy import select, func as sa_func

from app.config import settings
from app.models.database import async_session
from app.models.person import Person

logger = logging.getLogger(__name__)

# Redis cache TTL: 7 days
PERSON_CACHE_TTL = 604800

# Name identification regex patterns (Portuguese)
NAME_PATTERNS = [
    r"(?:é|sou|aqui é)\s+(?:o|a)\s+(\w+)",          # "é o João", "sou a Maria", "aqui é o Pedro"
    r"(?:aqui|aqui quem fala é)\s+(\w+)",              # "aqui João"
    r"(?:meu nome é|me chamo)\s+(\w+)",                # "meu nome é João", "me chamo Maria"
    r"^(?:oi|olá|eai|fala),?\s+(?:é|aqui é|sou)\s+(?:o|a)\s+(\w+)",  # "Oi, é o João"
]


def extract_person_name(message: str) -> str | None:
    """Extract person name from message using regex patterns."""
    text = message.strip().lower()
    for pattern in NAME_PATTERNS:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            name = match.group(1).strip().capitalize()
            if len(name) >= 2:  # Skip single-char matches
                return name
    return None


async def _get_redis() -> aioredis.Redis:
    """Create a Redis connection."""
    return aioredis.from_url(settings.redis_url, decode_responses=True)


async def check_redis_person_cache(user_id: str, conversation_id: str) -> str | None:
    """Check Redis for cached person_id."""
    cache_key = f"person:{user_id}:{conversation_id}"
    try:
        redis = await _get_redis()
        try:
            person_id = await redis.get(cache_key)
            return person_id
        finally:
            await redis.close()
    except Exception as e:
        logger.warning("Redis person cache check failed: %s", e)
        return None


async def cache_person_in_redis(user_id: str, conversation_id: str, person_id: str) -> None:
    """Store person_id in Redis with 7-day TTL."""
    cache_key = f"person:{user_id}:{conversation_id}"
    try:
        redis = await _get_redis()
        try:
            await redis.set(cache_key, person_id, ex=PERSON_CACHE_TTL)
        finally:
            await redis.close()
    except Exception as e:
        logger.warning("Redis person cache write failed: %s", e)


async def match_person_by_name(user_id: str, name: str) -> Person | None:
    """Query DB for person matching name or nickname (case-insensitive)."""
    try:
        async with async_session() as session:
            # Match by name (case-insensitive)
            result = await session.execute(
                select(Person).where(
                    Person.user_id == user_id,
                    sa_func.lower(Person.name) == name.lower(),
                )
            )
            person = result.scalar_one_or_none()
            if person:
                return person

            # Match by nickname (search in JSON array)
            result = await session.execute(
                select(Person).where(Person.user_id == user_id)
            )
            persons = result.scalars().all()
            for p in persons:
                nicknames = p.nicknames or []
                if any(n.lower() == name.lower() for n in nicknames):
                    return p

            return None
    except Exception as e:
        logger.error("Person name lookup failed: %s", e)
        return None


async def update_person_interaction(person_id: str) -> None:
    """Update last_interaction and increment total_interactions."""
    try:
        async with async_session() as session:
            result = await session.execute(
                select(Person).where(Person.id == person_id)
            )
            person = result.scalar_one_or_none()
            if person:
                person.last_interaction = datetime.now(timezone.utc)
                person.total_interactions += 1
                await session.commit()
    except Exception as e:
        logger.error("Failed to update person interaction: %s", e)


async def match_person_by_name_id(user_id: str, person_id: str) -> Person | None:
    """Load person by ID (used for cache hits)."""
    try:
        async with async_session() as session:
            result = await session.execute(
                select(Person).where(
                    Person.id == person_id,
                    Person.user_id == user_id,
                )
            )
            return result.scalar_one_or_none()
    except Exception as e:
        logger.error("Person ID lookup failed: %s", e)
        return None


async def identify_person_node(state: dict) -> dict:
    """LangGraph node: identify person from message or Redis cache.

    1. Check Redis cache for existing person_id
    2. If cache miss, extract name from message
    3. If name found, match against DB
    4. Update state with person_id and person_name
    """
    user_id = state.get("user_id", "")
    conversation_id = state.get("conversation_id", "")
    messages = state.get("messages", [])

    # Default: no person identified
    state["person_id"] = state.get("person_id")
    state["person_name"] = state.get("person_name")

    if not user_id:
        return state

    # 1. Check Redis cache first
    cached_person_id = await check_redis_person_cache(user_id, conversation_id)
    if cached_person_id:
        # Load person name from DB
        person = await match_person_by_name_id(user_id, cached_person_id)
        if person:
            state["person_id"] = str(person.id)
            state["person_name"] = person.name
            return state

    # 2. Extract name from latest message
    if not messages:
        return state

    latest_message = messages[-1]
    if isinstance(latest_message, dict):
        user_text = latest_message.get("content", "")
    else:
        user_text = str(latest_message)

    name = extract_person_name(user_text)
    if not name:
        return state

    # 3. Match in DB
    person = await match_person_by_name(user_id, name)
    if not person:
        return state

    # 4. Found! Update state, cache, and interaction count
    person_id_str = str(person.id)
    state["person_id"] = person_id_str
    state["person_name"] = person.name

    await cache_person_in_redis(user_id, conversation_id, person_id_str)
    await update_person_interaction(person_id_str)

    logger.info("Person identified: %s (id=%s)", person.name, person_id_str)
    return state
