"""Unit tests for the AuthService module."""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException
from jose import jwt

from app.config import settings
from app.core.auth import (
    TokenPayload,
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
    verify_token,
)


class TestCreateAccessToken:
    """Tests for create_access_token function."""

    def test_returns_valid_jwt_string(self):
        token = create_access_token(user_id="user-123", email="test@example.com", role="user")
        assert isinstance(token, str)
        assert len(token) > 0

    def test_token_contains_correct_claims(self):
        user_id = "user-456"
        email = "hello@hermione.com"
        token = create_access_token(user_id=user_id, email=email, role="owner")

        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        assert payload["user_id"] == user_id
        assert payload["email"] == email
        assert payload["role"] == "owner"
        assert payload["type"] == "access"
        assert "exp" in payload

    def test_token_expiration_is_set_correctly(self):
        before = datetime.now(timezone.utc)
        token = create_access_token(user_id="u1", email="a@b.com", role="user")
        after = datetime.now(timezone.utc)

        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        exp = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)

        expected_min = before + timedelta(minutes=settings.jwt_access_expiration_minutes)
        expected_max = after + timedelta(minutes=settings.jwt_access_expiration_minutes)

        # JWT exp is stored as integer seconds, so allow 1s tolerance
        assert expected_min - timedelta(seconds=1) <= exp <= expected_max + timedelta(seconds=1)

    def test_token_includes_role_claim(self):
        token = create_access_token(user_id="u1", email="a@b.com", role="admin")
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[settings.jwt_algorithm]
        )
        assert payload["role"] == "admin"


class TestVerifyToken:
    """Tests for verify_token function."""

    def test_valid_token_returns_payload(self):
        token = create_access_token(user_id="user-789", email="valid@test.com", role="owner")
        payload = verify_token(token)

        assert isinstance(payload, TokenPayload)
        assert payload.user_id == "user-789"
        assert payload.email == "valid@test.com"
        assert payload.role == "owner"
        assert payload.exp is not None

    def test_token_without_role_is_valid(self):
        """Backward compatibility: tokens without role claim should still verify."""
        expire = datetime.now(timezone.utc) + timedelta(hours=1)
        payload = {"user_id": "u1", "email": "x@y.com", "exp": expire}
        token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

        result = verify_token(token)
        assert result.user_id == "u1"
        assert result.role is None

    def test_expired_token_raises_401(self):
        expire = datetime.now(timezone.utc) - timedelta(hours=1)
        payload = {"user_id": "u1", "email": "x@y.com", "exp": expire}
        token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

        with pytest.raises(HTTPException) as exc_info:
            verify_token(token)
        assert exc_info.value.status_code == 401

    def test_invalid_token_raises_401(self):
        with pytest.raises(HTTPException) as exc_info:
            verify_token("not.a.valid.token")
        assert exc_info.value.status_code == 401

    def test_token_with_wrong_secret_raises_401(self):
        payload = {
            "user_id": "u1",
            "email": "x@y.com",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, "wrong-secret", algorithm="HS256")

        with pytest.raises(HTTPException) as exc_info:
            verify_token(token)
        assert exc_info.value.status_code == 401

    def test_token_missing_user_id_raises_401(self):
        payload = {
            "email": "x@y.com",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

        with pytest.raises(HTTPException) as exc_info:
            verify_token(token)
        assert exc_info.value.status_code == 401

    def test_token_missing_email_raises_401(self):
        payload = {
            "user_id": "u1",
            "exp": datetime.now(timezone.utc) + timedelta(hours=1),
        }
        token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

        with pytest.raises(HTTPException) as exc_info:
            verify_token(token)
        assert exc_info.value.status_code == 401


class TestHashPassword:
    """Tests for hash_password function."""

    def test_returns_bcrypt_hash(self):
        hashed = hash_password("mysecret123")
        assert isinstance(hashed, str)
        # bcrypt hashes start with $2b$
        assert hashed.startswith("$2b$")

    def test_different_passwords_produce_different_hashes(self):
        h1 = hash_password("password1")
        h2 = hash_password("password2")
        assert h1 != h2

    def test_same_password_produces_different_hashes_due_to_salt(self):
        h1 = hash_password("samepassword")
        h2 = hash_password("samepassword")
        assert h1 != h2


class TestVerifyPassword:
    """Tests for verify_password function."""

    def test_correct_password_returns_true(self):
        password = "secure_password_123"
        hashed = hash_password(password)
        assert verify_password(password, hashed) is True

    def test_wrong_password_returns_false(self):
        hashed = hash_password("correct_password")
        assert verify_password("wrong_password", hashed) is False

    def test_empty_password_can_be_hashed_and_verified(self):
        hashed = hash_password("")
        assert verify_password("", hashed) is True
        assert verify_password("notempty", hashed) is False


class TestGetCurrentUser:
    """Tests for get_current_user FastAPI dependency."""

    @pytest.mark.asyncio
    async def test_valid_token_returns_user(self):
        user_id = str(uuid.uuid4())
        token = create_access_token(user_id=user_id, email="user@test.com", role="owner")

        # Mock credentials
        credentials = MagicMock()
        credentials.credentials = token

        # Mock user object
        mock_user = MagicMock()
        mock_user.id = user_id
        mock_user.email = "user@test.com"
        mock_user.role = "owner"

        # Mock DB session
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_user
        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        user = await get_current_user(credentials=credentials, db=mock_db)
        assert user == mock_user

    @pytest.mark.asyncio
    async def test_valid_token_but_user_not_found_raises_401(self):
        user_id = str(uuid.uuid4())
        token = create_access_token(user_id=user_id, email="ghost@test.com", role="user")

        credentials = MagicMock()
        credentials.credentials = token

        # Mock DB returning no user
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None
        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(credentials=credentials, db=mock_db)
        assert exc_info.value.status_code == 401
        assert "User not found" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_invalid_token_raises_401(self):
        credentials = MagicMock()
        credentials.credentials = "invalid-token"

        mock_db = AsyncMock()

        with pytest.raises(HTTPException) as exc_info:
            await get_current_user(credentials=credentials, db=mock_db)
        assert exc_info.value.status_code == 401

    @pytest.mark.asyncio
    async def test_graceful_upgrade_token_without_role(self):
        """Tokens without role claim still work (graceful upgrade)."""
        user_id = str(uuid.uuid4())
        # Create a legacy token without role
        expire = datetime.now(timezone.utc) + timedelta(hours=1)
        payload = {"user_id": user_id, "email": "legacy@test.com", "exp": expire}
        token = jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)

        credentials = MagicMock()
        credentials.credentials = token

        mock_user = MagicMock()
        mock_user.id = user_id
        mock_user.email = "legacy@test.com"
        mock_user.role = "owner"

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_user
        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        user = await get_current_user(credentials=credentials, db=mock_db)
        assert user == mock_user
