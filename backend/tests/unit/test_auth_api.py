"""Unit tests for the auth API endpoints (login, register, refresh)."""

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException, status

from app.api.auth import LoginRequest, RegisterRequest, RefreshRequest


class TestLoginEndpoint:
    """Tests for POST /auth/login."""

    @pytest.mark.asyncio
    async def test_login_success(self):
        """Valid credentials return a JWT token pair."""
        from app.api.auth import login

        user_id = uuid.uuid4()
        mock_user = MagicMock()
        mock_user.id = user_id
        mock_user.email = "user@test.com"
        mock_user.hashed_password = "$2b$12$fakehashedpassword"
        mock_user.role = "owner"

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_user

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        mock_request = MagicMock()
        mock_request.client.host = "127.0.0.1"

        request = LoginRequest(email="user@test.com", password="secret123")

        mock_token_pair = MagicMock()
        mock_token_pair.access_token = "fake.access.token"
        mock_token_pair.refresh_token = "fake.refresh.token"

        with patch("app.api.auth.verify_password", return_value=True):
            with patch("app.api.auth.create_token_pair", new_callable=AsyncMock, return_value=mock_token_pair):
                response = await login(
                    request=request,
                    http_request=mock_request,
                    db=mock_db,
                    _rate_limit=None,
                )

        assert response.access_token == "fake.access.token"
        assert response.refresh_token == "fake.refresh.token"
        assert response.token_type == "bearer"

    @pytest.mark.asyncio
    async def test_login_user_not_found_returns_401(self):
        """Non-existent email returns HTTP 401."""
        from app.api.auth import login

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        mock_request = MagicMock()
        mock_request.client.host = "127.0.0.1"

        request = LoginRequest(email="unknown@test.com", password="secret123")

        with pytest.raises(HTTPException) as exc_info:
            await login(request=request, http_request=mock_request, db=mock_db, _rate_limit=None)

        assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED
        assert "Invalid credentials" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_login_wrong_password_returns_401(self):
        """Wrong password returns HTTP 401."""
        from app.api.auth import login

        mock_user = MagicMock()
        mock_user.id = uuid.uuid4()
        mock_user.email = "user@test.com"
        mock_user.hashed_password = "$2b$12$fakehashedpassword"

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_user

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        mock_request = MagicMock()
        mock_request.client.host = "127.0.0.1"

        request = LoginRequest(email="user@test.com", password="wrongpass")

        with patch("app.api.auth.verify_password", return_value=False):
            with pytest.raises(HTTPException) as exc_info:
                await login(request=request, http_request=mock_request, db=mock_db, _rate_limit=None)

        assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED


class TestRegisterEndpoint:
    """Tests for POST /auth/register."""

    @pytest.mark.asyncio
    async def test_register_blocked_when_disabled(self):
        """Registration returns 403 when REGISTRATION_ENABLED=false."""
        from app.api.auth import register

        request = RegisterRequest(
            email="new@test.com", password="newpass123", name="New User"
        )
        mock_db = AsyncMock()

        with patch("app.api.auth.settings") as mock_settings:
            mock_settings.registration_enabled = False
            with pytest.raises(HTTPException) as exc_info:
                await register(request=request, db=mock_db)

        assert exc_info.value.status_code == status.HTTP_403_FORBIDDEN
        assert "Registro desabilitado" in exc_info.value.detail

    @pytest.mark.asyncio
    async def test_register_success_when_enabled(self):
        """New user registration returns a JWT token pair when enabled."""
        from app.api.auth import register

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = None  # no existing user

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result
        mock_db.add = MagicMock()
        mock_db.flush = AsyncMock()

        request = RegisterRequest(
            email="new@test.com", password="newpass123", name="New User"
        )

        mock_token_pair = MagicMock()
        mock_token_pair.access_token = "new.access.token"
        mock_token_pair.refresh_token = "new.refresh.token"

        with patch("app.api.auth.settings") as mock_settings:
            mock_settings.registration_enabled = True
            with patch("app.api.auth.hash_password", return_value="$2b$12$hashed"):
                with patch("app.api.auth.create_token_pair", new_callable=AsyncMock, return_value=mock_token_pair):
                    response = await register(request=request, db=mock_db)

        assert response.access_token == "new.access.token"
        assert response.refresh_token == "new.refresh.token"
        mock_db.add.assert_called_once()

    @pytest.mark.asyncio
    async def test_register_duplicate_email_returns_409(self):
        """Duplicate email returns HTTP 409."""
        from app.api.auth import register

        existing_user = MagicMock()
        existing_user.email = "existing@test.com"

        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = existing_user

        mock_db = AsyncMock()
        mock_db.execute.return_value = mock_result

        request = RegisterRequest(
            email="existing@test.com", password="pass123", name="Dup User"
        )

        with patch("app.api.auth.settings") as mock_settings:
            mock_settings.registration_enabled = True
            with pytest.raises(HTTPException) as exc_info:
                await register(request=request, db=mock_db)

        assert exc_info.value.status_code == status.HTTP_409_CONFLICT
        assert "Email already registered" in exc_info.value.detail


class TestRefreshEndpoint:
    """Tests for POST /auth/refresh."""

    @pytest.mark.asyncio
    async def test_refresh_invalid_jwt_returns_401(self):
        """Invalid JWT refresh token returns 401."""
        from app.api.auth import refresh_token

        request = RefreshRequest(refresh_token="invalid.jwt.token")
        mock_db = AsyncMock()

        with pytest.raises(HTTPException) as exc_info:
            await refresh_token(request=request, db=mock_db)

        assert exc_info.value.status_code == status.HTTP_401_UNAUTHORIZED
