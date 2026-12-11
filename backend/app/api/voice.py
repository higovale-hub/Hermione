"""Endpoints de processamento de voz."""

import io
import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.core.auth import get_current_user
from app.core.voice import TranscriptionResult, VoiceEngine, VoiceError
from app.models.user import User

logger = logging.getLogger(__name__)

router = APIRouter()


# Module-level voice engine instance (set during app startup via lifespan)
_voice_engine: VoiceEngine | None = None


def get_voice_engine() -> VoiceEngine:
    """Get the global VoiceEngine instance. Used as a FastAPI dependency."""
    global _voice_engine
    if _voice_engine is None:
        _voice_engine = VoiceEngine()
    return _voice_engine


def set_voice_engine(engine: VoiceEngine) -> None:
    """Set the global VoiceEngine instance (called during app startup)."""
    global _voice_engine
    _voice_engine = engine


class TranscriptionResponse(BaseModel):
    """Resposta de transcrição de áudio."""

    text: str
    confidence: float
    language: str = "pt-BR"


class SynthesisRequest(BaseModel):
    """Requisição de síntese de voz."""

    text: str
    voice_id: str | None = None
    mode: str | None = None  # "nerd", "scientist", "mixed" — for adaptive voice settings
    emotion: str | None = None  # "neutral", "happy", "angry", etc. — for emotional TTS


class ErrorResponse(BaseModel):
    """Resposta de erro."""

    error: str
    message: str
    details: dict = {}


@router.post("/transcribe", response_model=TranscriptionResponse)
async def transcribe_audio(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    voice_engine: VoiceEngine = Depends(get_voice_engine),
):
    """Converte áudio em texto (STT) usando Whisper.

    Requer autenticação JWT. Recebe um arquivo de áudio e retorna
    o texto transcrito.
    """
    # Read the uploaded audio file
    audio_bytes = await file.read()

    # Call voice engine with safe error handling
    result = await voice_engine.safe_speech_to_text(audio_bytes)

    if isinstance(result, VoiceError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": result.error,
                "message": result.message,
                "details": result.details,
            },
        )

    # result is TranscriptionResult
    return TranscriptionResponse(
        text=result.text,
        confidence=result.confidence,
        language=result.language,
    )


@router.post("/synthesize")
async def synthesize_speech(
    request: SynthesisRequest,
    current_user: User = Depends(get_current_user),
    voice_engine: VoiceEngine = Depends(get_voice_engine),
):
    """Converte texto em áudio (TTS) usando ElevenLabs.

    Requer autenticação JWT. Recebe texto e retorna áudio sintetizado
    como StreamingResponse (audio/mpeg) ou erro JSON.

    Supports adaptive voice settings via optional mode/emotion parameters.
    If mode/emotion are provided, voice settings (stability, style, etc.)
    are automatically adjusted for more expressive speech.
    """
    from app.core.voice_adapter import annotate_for_tts, preprocess_for_speech

    # Preprocess text for natural speech (remove markdown, emojis)
    clean_text = preprocess_for_speech(request.text)

    # Build voice settings for OpenAI TTS
    voice_settings = None
    if request.mode:
        voice_settings = {"mode": request.mode}

    # Call voice engine with safe error handling
    result = await voice_engine.safe_text_to_speech(clean_text, voice_settings=voice_settings)

    if isinstance(result, VoiceError):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": result.error,
                "message": result.message,
                "details": result.details,
            },
        )

    # result is bytes - return as streaming audio response
    audio_stream = io.BytesIO(result)
    return StreamingResponse(
        audio_stream,
        media_type="audio/mpeg",
        headers={"Content-Disposition": "attachment; filename=response.mp3"},
    )
