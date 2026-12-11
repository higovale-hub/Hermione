"""Unit tests for the VoiceEngine module."""

from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import openai
import pytest

from app.core.voice import TranscriptionResult, VoiceEngine, VoiceError


class TestSpeechToText:
    """Tests for VoiceEngine.speech_to_text (Whisper STT)."""

    @pytest.mark.asyncio
    async def test_returns_transcription_result_with_text(self):
        """Verifica que speech_to_text retorna TranscriptionResult com o texto transcrito."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        mock_transcription = MagicMock()
        mock_transcription.text = "Olá, como você está?"

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            return_value=mock_transcription,
        ) as mock_create:
            result = await engine.speech_to_text(b"fake-audio-bytes")

            assert isinstance(result, TranscriptionResult)
            assert result.text == "Olá, como você está?"
            assert result.confidence == 1.0
            assert result.language == "pt"

            # Verify the API was called with correct params
            mock_create.assert_called_once()
            call_kwargs = mock_create.call_args.kwargs
            assert call_kwargs["model"] == "whisper-1"
            assert call_kwargs["language"] == "pt"

    @pytest.mark.asyncio
    async def test_uses_provided_language_parameter(self):
        """Verifica que o parâmetro language é repassado para a API."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        mock_transcription = MagicMock()
        mock_transcription.text = "Hello, how are you?"

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            return_value=mock_transcription,
        ) as mock_create:
            result = await engine.speech_to_text(b"fake-audio-bytes", language="en")

            assert result.language == "en"
            call_kwargs = mock_create.call_args.kwargs
            assert call_kwargs["language"] == "en"

    @pytest.mark.asyncio
    async def test_confidence_defaults_to_one(self):
        """Verifica que confidence é 1.0 (Whisper não retorna confiança)."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        mock_transcription = MagicMock()
        mock_transcription.text = "Teste"

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            return_value=mock_transcription,
        ):
            result = await engine.speech_to_text(b"audio-data")
            assert result.confidence == 1.0

    @pytest.mark.asyncio
    async def test_passes_audio_as_file_object(self):
        """Verifica que audio_bytes são enviados como um file-like object."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        mock_transcription = MagicMock()
        mock_transcription.text = "Audio content"

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            return_value=mock_transcription,
        ) as mock_create:
            await engine.speech_to_text(b"test-audio-content")

            call_kwargs = mock_create.call_args.kwargs
            file_arg = call_kwargs["file"]
            # Should be a BytesIO-like object with a name attribute
            assert hasattr(file_arg, "read")
            assert hasattr(file_arg, "name")


class TestTextToSpeech:
    """Tests for VoiceEngine.text_to_speech (ElevenLabs TTS)."""

    @pytest.mark.asyncio
    async def test_returns_audio_bytes(self):
        """Verifica que text_to_speech retorna bytes de áudio."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-test-key",
            voice_id="voice-123",
        )

        fake_audio = b"\xff\xfb\x90\x00" * 100  # Fake MP3 bytes

        mock_response = MagicMock()
        mock_response.content = fake_audio

        with patch.object(engine._openai_client.audio.speech, "create", new_callable=AsyncMock, return_value=mock_response):
            result = await engine.text_to_speech("Olá mundo")

            assert isinstance(result, bytes)
            assert result == fake_audio

    @pytest.mark.asyncio
    async def test_calls_elevenlabs_with_correct_url(self):
        """Verifica que a URL correta do ElevenLabs é usada."""
        voice_id = "my-voice-id"
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id=voice_id,
        )

        mock_response = MagicMock()
        mock_response.content = b"audio"
        mock_response.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response) as mock_post:
            await engine.text_to_speech("Teste")

            call_args = mock_post.call_args
            url = call_args.args[0] if call_args.args else call_args.kwargs.get("url", "")
            assert f"/v1/text-to-speech/{voice_id}" in url

    @pytest.mark.asyncio
    async def test_sends_correct_payload(self):
        """Verifica que o payload enviado ao ElevenLabs tem as configurações corretas."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        mock_response = MagicMock()
        mock_response.content = b"audio"
        mock_response.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response) as mock_post:
            await engine.text_to_speech("Bom dia")

            call_kwargs = mock_post.call_args.kwargs
            payload = call_kwargs["json"]

            assert payload["text"] == "Bom dia"
            assert payload["model_id"] == "eleven_multilingual_v2"
            assert payload["voice_settings"]["stability"] == 0.5
            assert payload["voice_settings"]["similarity_boost"] == 0.75

    @pytest.mark.asyncio
    async def test_sends_api_key_in_headers(self):
        """Verifica que a API key do ElevenLabs é enviada no header."""
        api_key = "my-secret-eleven-key"
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key=api_key,
            voice_id="voice-123",
        )

        mock_response = MagicMock()
        mock_response.content = b"audio"
        mock_response.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response) as mock_post:
            await engine.text_to_speech("Teste")

            call_kwargs = mock_post.call_args.kwargs
            headers = call_kwargs["headers"]
            assert headers["xi-api-key"] == api_key

    @pytest.mark.asyncio
    async def test_raises_on_http_error(self):
        """Verifica que erros HTTP são propagados."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Server Error",
            request=MagicMock(),
            response=MagicMock(status_code=500),
        )

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
            with pytest.raises(httpx.HTTPStatusError):
                await engine.text_to_speech("Teste")


class TestVoiceEngineInit:
    """Tests for VoiceEngine initialization."""

    def test_uses_provided_keys(self):
        """Verifica que as chaves fornecidas são usadas."""
        engine = VoiceEngine(
            openai_api_key="custom-openai-key",
            elevenlabs_api_key="custom-eleven-key",
            voice_id="custom-voice",
        )
        assert engine.openai_api_key == "custom-openai-key"
        assert engine.elevenlabs_api_key == "custom-eleven-key"
        assert engine.voice_id == "custom-voice"

    def test_falls_back_to_settings(self):
        """Verifica que valores de settings são usados como fallback."""
        with patch("app.core.voice.settings") as mock_settings:
            mock_settings.openai_api_key = "settings-openai"
            mock_settings.elevenlabs_api_key = "settings-eleven"
            mock_settings.elevenlabs_voice_id = "settings-voice"

            engine = VoiceEngine()
            assert engine.openai_api_key == "settings-openai"
            assert engine.elevenlabs_api_key == "settings-eleven"
            assert engine.voice_id == "settings-voice"


class TestSafeSpeechToText:
    """Tests for VoiceEngine.safe_speech_to_text (error-handling wrapper)."""

    @pytest.mark.asyncio
    async def test_returns_transcription_on_success(self):
        """Verifica que retorna TranscriptionResult quando a API funciona."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        mock_transcription = MagicMock()
        mock_transcription.text = "Olá mundo"

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            return_value=mock_transcription,
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, TranscriptionResult)
            assert result.text == "Olá mundo"
            assert result.language == "pt"

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_rate_limit(self):
        """Verifica que retorna VoiceError em caso de RateLimitError da OpenAI."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            side_effect=openai.RateLimitError(
                message="Rate limit exceeded",
                response=MagicMock(status_code=429),
                body=None,
            ),
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, VoiceError)
            assert result.error == "stt_rate_limit"
            assert result.message != ""
            assert result.details["type"] == "rate_limit"

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_api_error(self):
        """Verifica que retorna VoiceError em caso de APIError da OpenAI."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            side_effect=openai.APIError(
                message="Internal server error",
                request=MagicMock(),
                body=None,
            ),
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, VoiceError)
            assert result.error == "stt_api_error"
            assert result.message != ""
            assert result.details["type"] == "api_error"

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_http_429(self):
        """Verifica que retorna VoiceError em caso de HTTP 429."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        mock_response = MagicMock()
        mock_response.status_code = 429

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            side_effect=httpx.HTTPStatusError(
                "Rate limit",
                request=MagicMock(),
                response=mock_response,
            ),
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, VoiceError)
            assert result.error == "stt_rate_limit"
            assert result.details["status_code"] == 429

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_http_500(self):
        """Verifica que retorna VoiceError em caso de HTTP 500."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        mock_response = MagicMock()
        mock_response.status_code = 500

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            side_effect=httpx.HTTPStatusError(
                "Server error",
                request=MagicMock(),
                response=mock_response,
            ),
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, VoiceError)
            assert result.error == "stt_http_error"
            assert result.details["status_code"] == 500

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_timeout(self):
        """Verifica que retorna VoiceError em caso de timeout."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            side_effect=httpx.TimeoutException("Request timed out"),
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, VoiceError)
            assert result.error == "stt_timeout"
            assert result.details["type"] == "timeout"

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_connection_error(self):
        """Verifica que retorna VoiceError em caso de erro de conexão."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            side_effect=httpx.ConnectError("Connection refused"),
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, VoiceError)
            assert result.error == "stt_connection_error"
            assert result.details["type"] == "connection_error"

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_unexpected_exception(self):
        """Verifica que retorna VoiceError em caso de exceção inesperada."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="test-key",
            voice_id="test-voice",
        )

        with patch.object(
            engine._openai_client.audio.transcriptions,
            "create",
            new_callable=AsyncMock,
            side_effect=RuntimeError("Something unexpected"),
        ):
            result = await engine.safe_speech_to_text(b"fake-audio")

            assert isinstance(result, VoiceError)
            assert result.error == "stt_unexpected_error"
            assert result.details["type"] == "unexpected"


class TestSafeTextToSpeech:
    """Tests for VoiceEngine.safe_text_to_speech (error-handling wrapper)."""

    @pytest.mark.asyncio
    async def test_returns_bytes_on_success(self):
        """Verifica que retorna bytes de áudio quando a API funciona."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        fake_audio = b"\xff\xfb\x90\x00" * 100

        mock_response = MagicMock()
        mock_response.content = fake_audio
        mock_response.raise_for_status = MagicMock()

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
            result = await engine.safe_text_to_speech("Olá mundo")

            assert isinstance(result, bytes)
            assert result == fake_audio

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_http_429(self):
        """Verifica que retorna VoiceError com fallback text_only em caso de HTTP 429."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        mock_response = MagicMock()
        mock_response.status_code = 429
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Rate limit",
            request=MagicMock(),
            response=mock_response,
        )

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
            result = await engine.safe_text_to_speech("Teste")

            assert isinstance(result, VoiceError)
            assert result.error == "tts_rate_limit"
            assert result.details["fallback"] == "text_only"
            assert result.details["status_code"] == 429

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_http_500(self):
        """Verifica que retorna VoiceError com fallback text_only em caso de HTTP 500."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
            "Server Error",
            request=MagicMock(),
            response=mock_response,
        )

        with patch("httpx.AsyncClient.post", new_callable=AsyncMock, return_value=mock_response):
            result = await engine.safe_text_to_speech("Teste")

            assert isinstance(result, VoiceError)
            assert result.error == "tts_http_error"
            assert result.details["fallback"] == "text_only"
            assert result.details["status_code"] == 500

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_timeout(self):
        """Verifica que retorna VoiceError com fallback text_only em caso de timeout."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        with patch(
            "httpx.AsyncClient.post",
            new_callable=AsyncMock,
            side_effect=httpx.TimeoutException("Request timed out"),
        ):
            result = await engine.safe_text_to_speech("Teste")

            assert isinstance(result, VoiceError)
            assert result.error == "tts_timeout"
            assert result.details["fallback"] == "text_only"
            assert result.details["type"] == "timeout"

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_connection_error(self):
        """Verifica que retorna VoiceError com fallback text_only em caso de erro de conexão."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        with patch(
            "httpx.AsyncClient.post",
            new_callable=AsyncMock,
            side_effect=httpx.ConnectError("Connection refused"),
        ):
            result = await engine.safe_text_to_speech("Teste")

            assert isinstance(result, VoiceError)
            assert result.error == "tts_connection_error"
            assert result.details["fallback"] == "text_only"
            assert result.details["type"] == "connection_error"

    @pytest.mark.asyncio
    async def test_returns_voice_error_on_unexpected_exception(self):
        """Verifica que retorna VoiceError com fallback text_only em caso de exceção inesperada."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        with patch(
            "httpx.AsyncClient.post",
            new_callable=AsyncMock,
            side_effect=RuntimeError("Something unexpected"),
        ):
            result = await engine.safe_text_to_speech("Teste")

            assert isinstance(result, VoiceError)
            assert result.error == "tts_unexpected_error"
            assert result.details["fallback"] == "text_only"
            assert result.details["type"] == "unexpected"

    @pytest.mark.asyncio
    async def test_error_message_is_non_empty(self):
        """Verifica que todas as mensagens de erro são não-vazias (Property 10 validation)."""
        engine = VoiceEngine(
            openai_api_key="test-key",
            elevenlabs_api_key="eleven-key",
            voice_id="voice-123",
        )

        errors = [
            httpx.TimeoutException("timeout"),
            httpx.ConnectError("refused"),
            RuntimeError("unexpected"),
        ]

        for error in errors:
            with patch(
                "httpx.AsyncClient.post",
                new_callable=AsyncMock,
                side_effect=error,
            ):
                result = await engine.safe_text_to_speech("Teste")
                assert isinstance(result, VoiceError)
                assert len(result.message) > 0
                assert len(result.error) > 0
