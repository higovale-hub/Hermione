"""Unit tests for the voice API endpoints."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import status
from fastapi.testclient import TestClient

from app.core.voice import TranscriptionResult, VoiceError
from app.main import app


def _override_auth():
    """Create a mock user for auth dependency override."""
    mock_user = MagicMock()
    mock_user.id = "test-user-id"
    mock_user.email = "test@example.com"
    mock_user.name = "Test User"
    return mock_user


@pytest.fixture
def client():
    """Create a TestClient with auth dependency overridden."""
    from app.core.auth import get_current_user

    app.dependency_overrides[get_current_user] = _override_auth
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


class TestTranscribeEndpoint:
    """Tests for POST /api/v1/voice/transcribe."""

    def test_returns_transcription_on_success(self, client):
        """Verifica que retorna transcrição quando VoiceEngine funciona corretamente."""
        mock_result = TranscriptionResult(
            text="Olá mundo",
            confidence=1.0,
            language="pt",
        )

        from app.api.voice import get_voice_engine

        mock_engine = AsyncMock()
        mock_engine.safe_speech_to_text.return_value = mock_result
        app.dependency_overrides[get_voice_engine] = lambda: mock_engine

        response = client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("audio.webm", b"fake-audio-bytes", "audio/webm")},
        )

        app.dependency_overrides.pop(get_voice_engine, None)

        assert response.status_code == status.HTTP_200_OK
        data = response.json()
        assert data["text"] == "Olá mundo"
        assert data["confidence"] == 1.0
        assert data["language"] == "pt"

    def test_returns_503_on_voice_error(self, client):
        """Verifica que retorna 503 quando VoiceEngine retorna VoiceError."""
        mock_error = VoiceError(
            error="stt_api_error",
            message="Erro na API de transcrição de áudio.",
            details={"type": "api_error"},
        )

        from app.api.voice import get_voice_engine

        mock_engine = AsyncMock()
        mock_engine.safe_speech_to_text.return_value = mock_error
        app.dependency_overrides[get_voice_engine] = lambda: mock_engine

        response = client.post(
            "/api/v1/voice/transcribe",
            files={"file": ("audio.webm", b"fake-audio-bytes", "audio/webm")},
        )

        app.dependency_overrides.pop(get_voice_engine, None)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["detail"]["error"] == "stt_api_error"
        assert data["detail"]["message"] == "Erro na API de transcrição de áudio."

    def test_requires_auth(self):
        """Verifica que endpoint exige autenticação JWT."""
        # Remove auth override to test without auth
        app.dependency_overrides.clear()
        with TestClient(app) as c:
            response = c.post(
                "/api/v1/voice/transcribe",
                files={"file": ("audio.webm", b"fake-audio", "audio/webm")},
            )
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )


class TestSynthesizeEndpoint:
    """Tests for POST /api/v1/voice/synthesize."""

    def test_returns_audio_stream_on_success(self, client):
        """Verifica que retorna StreamingResponse com audio/mpeg no sucesso."""
        fake_audio = b"\xff\xfb\x90\x00" * 50

        from app.api.voice import get_voice_engine

        mock_engine = AsyncMock()
        mock_engine.safe_text_to_speech.return_value = fake_audio
        app.dependency_overrides[get_voice_engine] = lambda: mock_engine

        response = client.post(
            "/api/v1/voice/synthesize",
            json={"text": "Olá mundo"},
        )

        app.dependency_overrides.pop(get_voice_engine, None)

        assert response.status_code == status.HTTP_200_OK
        assert response.headers["content-type"] == "audio/mpeg"
        assert response.content == fake_audio

    def test_returns_503_on_voice_error(self, client):
        """Verifica que retorna 503 quando VoiceEngine retorna VoiceError."""
        mock_error = VoiceError(
            error="tts_rate_limit",
            message="Limite de requisições excedido.",
            details={"type": "rate_limit", "fallback": "text_only"},
        )

        from app.api.voice import get_voice_engine

        mock_engine = AsyncMock()
        mock_engine.safe_text_to_speech.return_value = mock_error
        app.dependency_overrides[get_voice_engine] = lambda: mock_engine

        response = client.post(
            "/api/v1/voice/synthesize",
            json={"text": "Teste"},
        )

        app.dependency_overrides.pop(get_voice_engine, None)

        assert response.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        data = response.json()
        assert data["detail"]["error"] == "tts_rate_limit"
        assert data["detail"]["details"]["fallback"] == "text_only"

    def test_requires_auth(self):
        """Verifica que endpoint exige autenticação JWT."""
        app.dependency_overrides.clear()
        with TestClient(app) as c:
            response = c.post(
                "/api/v1/voice/synthesize",
                json={"text": "Teste"},
            )
        assert response.status_code in (
            status.HTTP_401_UNAUTHORIZED,
            status.HTTP_403_FORBIDDEN,
        )

    def test_requires_text_field(self, client):
        """Verifica que o campo text é obrigatório no body."""
        from app.api.voice import get_voice_engine

        mock_engine = AsyncMock()
        app.dependency_overrides[get_voice_engine] = lambda: mock_engine

        response = client.post(
            "/api/v1/voice/synthesize",
            json={},
        )

        app.dependency_overrides.pop(get_voice_engine, None)

        assert response.status_code == status.HTTP_422_UNPROCESSABLE_ENTITY
