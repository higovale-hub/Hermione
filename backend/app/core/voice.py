"""Voice Engine - Processamento de voz (STT + TTS)."""

import io
import logging

import httpx
import openai
from pydantic import BaseModel

from app.config import settings

logger = logging.getLogger(__name__)


class TranscriptionResult(BaseModel):
    """Resultado da transcrição de áudio."""

    text: str
    confidence: float
    language: str


class VoiceError(BaseModel):
    """Erro retornado pelo Voice Engine."""

    error: str
    message: str
    details: dict = {}


class VoiceEngine:
    """Gerencia conversão de voz para texto e texto para voz."""

    def __init__(
        self,
        openai_api_key: str | None = None,
        elevenlabs_api_key: str | None = None,
        voice_id: str | None = None,
    ):
        self.openai_api_key = openai_api_key or settings.openai_api_key
        self.elevenlabs_api_key = elevenlabs_api_key or settings.elevenlabs_api_key
        self.voice_id = voice_id or settings.elevenlabs_voice_id
        self._openai_client = openai.AsyncOpenAI(api_key=self.openai_api_key)

    async def speech_to_text(
        self, audio_bytes: bytes, language: str = "pt"
    ) -> TranscriptionResult:
        """Converte áudio em texto usando OpenAI Whisper API.

        Args:
            audio_bytes: Bytes do arquivo de áudio.
            language: Código do idioma para transcrição (padrão: "pt").

        Returns:
            TranscriptionResult com texto transcrito, confiança e idioma.

        Raises:
            Exception: Se a API do Whisper retornar erro.
        """
        audio_file = io.BytesIO(audio_bytes)
        audio_file.name = "audio.webm"

        transcription = await self._openai_client.audio.transcriptions.create(
            model="whisper-1",
            file=audio_file,
            language=language,
        )

        return TranscriptionResult(
            text=transcription.text,
            confidence=1.0,  # Whisper não retorna confiança; usar 1.0 como padrão
            language=language,
        )

    async def text_to_speech(self, text: str, voice_settings: dict | None = None) -> bytes:
        """Converte texto em áudio usando OpenAI TTS API.

        Args:
            text: Texto para sintetizar em áudio.
            voice_settings: Optional dict. Supports 'voice' key to select voice
                           (alloy, echo, fable, nova, onyx, shimmer).
                           Also supports 'speed' (0.25 to 4.0).

        Returns:
            Bytes do áudio em formato mp3.

        Raises:
            Exception: Se a API da OpenAI retornar erro.
        """
        # Select voice based on settings or default to 'shimmer' (suave, natural em PT-BR)
        voice = "shimmer"
        speed = 1.0

        if voice_settings:
            voice = voice_settings.get("voice", "shimmer")
            speed = voice_settings.get("speed", 1.0)
            # Map personality modes to voices if no explicit voice
            mode = voice_settings.get("mode")
            if mode and "voice" not in voice_settings:
                voice_map = {
                    "nerd": "shimmer",     # Expressiva e suave
                    "scientist": "alloy",  # Mais neutra, profissional
                    "mixed": "shimmer",    # Versátil
                }
                voice = voice_map.get(mode, "shimmer")

        response = await self._openai_client.audio.speech.create(
            model="tts-1",
            voice=voice,
            input=text,
            speed=speed,
            response_format="mp3",
        )

        return response.content

    async def safe_speech_to_text(
        self, audio_bytes: bytes, language: str = "pt"
    ) -> TranscriptionResult | VoiceError:
        """Converte áudio em texto com tratamento de erros.

        Wrapper seguro de speech_to_text que captura exceções e retorna
        VoiceError descritivo em vez de propagar exceções.

        Args:
            audio_bytes: Bytes do arquivo de áudio.
            language: Código do idioma para transcrição (padrão: "pt").

        Returns:
            TranscriptionResult em caso de sucesso, ou VoiceError em caso de falha.
        """
        try:
            return await self.speech_to_text(audio_bytes, language)
        except openai.RateLimitError as e:
            logger.warning("Whisper API rate limit exceeded: %s", e)
            return VoiceError(
                error="stt_rate_limit",
                message="Limite de requisições da API de transcrição excedido. Tente novamente em alguns instantes.",
                details={"type": "rate_limit", "original_error": str(e)},
            )
        except openai.APIError as e:
            logger.error("Whisper API error: %s", e)
            return VoiceError(
                error="stt_api_error",
                message="Erro na API de transcrição de áudio. Tente novamente.",
                details={"type": "api_error", "original_error": str(e)},
            )
        except httpx.HTTPStatusError as e:
            status_code = e.response.status_code
            if status_code == 429:
                logger.warning("Whisper API HTTP 429 rate limit: %s", e)
                return VoiceError(
                    error="stt_rate_limit",
                    message="Limite de requisições da API de transcrição excedido. Tente novamente em alguns instantes.",
                    details={"type": "rate_limit", "status_code": status_code, "original_error": str(e)},
                )
            logger.error("Whisper API HTTP error %d: %s", status_code, e)
            return VoiceError(
                error="stt_http_error",
                message=f"Erro do servidor de transcrição (HTTP {status_code}). Tente novamente.",
                details={"type": "http_error", "status_code": status_code, "original_error": str(e)},
            )
        except httpx.TimeoutException as e:
            logger.warning("Whisper API timeout: %s", e)
            return VoiceError(
                error="stt_timeout",
                message="Tempo limite excedido ao transcrever áudio. Tente novamente.",
                details={"type": "timeout", "original_error": str(e)},
            )
        except httpx.ConnectError as e:
            logger.error("Whisper API connection error: %s", e)
            return VoiceError(
                error="stt_connection_error",
                message="Não foi possível conectar ao serviço de transcrição. Verifique sua conexão.",
                details={"type": "connection_error", "original_error": str(e)},
            )
        except Exception as e:
            logger.exception("Unexpected error during speech-to-text: %s", e)
            return VoiceError(
                error="stt_unexpected_error",
                message="Erro inesperado na transcrição de áudio. Tente novamente.",
                details={"type": "unexpected", "original_error": str(e)},
            )

    async def safe_text_to_speech(self, text: str, voice_settings: dict | None = None) -> bytes | VoiceError:
        """Converte texto em áudio com tratamento de erros e fallback.

        Wrapper seguro de text_to_speech que captura exceções e retorna
        VoiceError indicando fallback para modo texto.

        Args:
            text: Texto para sintetizar em áudio.
            voice_settings: Optional dict with dynamic voice parameters.

        Returns:
            Bytes do áudio em caso de sucesso, ou VoiceError indicando
            fallback para modo texto em caso de falha.
        """
        try:
            return await self.text_to_speech(text, voice_settings=voice_settings)
        except openai.RateLimitError as e:
            logger.warning("OpenAI TTS rate limit exceeded: %s", e)
            return VoiceError(
                error="tts_rate_limit",
                message="Limite de requisições de síntese de voz excedido. Resposta disponível apenas em texto.",
                details={"type": "rate_limit", "fallback": "text_only", "original_error": str(e)},
            )
        except openai.APIError as e:
            logger.error("OpenAI TTS API error: %s", e)
            return VoiceError(
                error="tts_api_error",
                message="Erro na API de síntese de voz. Resposta disponível apenas em texto.",
                details={"type": "api_error", "fallback": "text_only", "original_error": str(e)},
            )
        except httpx.TimeoutException as e:
            logger.warning("OpenAI TTS timeout: %s", e)
            return VoiceError(
                error="tts_timeout",
                message="Tempo limite excedido na síntese de voz. Resposta disponível apenas em texto.",
                details={"type": "timeout", "fallback": "text_only", "original_error": str(e)},
            )
        except httpx.ConnectError as e:
            logger.error("OpenAI TTS connection error: %s", e)
            return VoiceError(
                error="tts_connection_error",
                message="Não foi possível conectar ao serviço de síntese de voz. Resposta disponível apenas em texto.",
                details={"type": "connection_error", "fallback": "text_only", "original_error": str(e)},
            )
        except Exception as e:
            logger.exception("Unexpected error during text-to-speech: %s", e)
            return VoiceError(
                error="tts_unexpected_error",
                message="Erro inesperado na síntese de voz. Resposta disponível apenas em texto.",
                details={"type": "unexpected", "fallback": "text_only", "original_error": str(e)},
            )

    async def detect_wake_word(self, audio_stream) -> bool:
        """Detecta wake word 'Hermione' no stream de áudio."""
        # TODO: Implementar com Porcupine/Picovoice
        return False
