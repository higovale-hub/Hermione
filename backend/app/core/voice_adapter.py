"""Voice Adapter - Dynamic TTS settings based on personality mode and emotion.

Adjusts ElevenLabs voice parameters (stability, similarity_boost, style, speed)
based on the current conversation mode (nerd/scientist/mixed) and detected emotion.
"""

import re
import logging

logger = logging.getLogger(__name__)


# ============================================================
# VOICE SETTINGS PRESETS
# ============================================================

# Base settings (neutral)
BASE_SETTINGS = {
    "stability": 0.50,
    "similarity_boost": 0.75,
    "style": 0.50,
}

# Mode-specific settings
MODE_SETTINGS = {
    "nerd": {
        "stability": 0.35,
        "similarity_boost": 0.70,
        "style": 0.75,
    },
    "scientist": {
        "stability": 0.55,
        "similarity_boost": 0.80,
        "style": 0.45,
    },
    "mixed": {
        "stability": 0.45,
        "similarity_boost": 0.75,
        "style": 0.60,
    },
}

# Emotion-specific overrides (applied on top of mode)
EMOTION_SETTINGS = {
    "neutral": {
        "stability": 0.50,
        "style": 0.50,
    },
    "happy": {
        "stability": 0.35,
        "style": 0.70,
    },
    "angry": {
        "stability": 0.25,
        "style": 0.85,
    },
    "curious": {
        "stability": 0.40,
        "style": 0.60,
    },
    "serious": {
        "stability": 0.60,
        "style": 0.40,
    },
    "sarcastic": {
        "stability": 0.30,
        "style": 0.75,
    },
    "caring": {
        "stability": 0.55,
        "style": 0.55,
    },
}


# ============================================================
# EMOTION DETECTION (rule-based for mock mode, LLM-assisted for full mode)
# ============================================================

# Emotion indicators in generated response text
EMOTION_PATTERNS = {
    "angry": [
        r"calma lá", r"respeita", r"opa\b", r"como ousa", r"desaforo",
        r"😤", r"😡", r"primeiro:", r"roubo",
    ],
    "happy": [
        r"incrível", r"adorei", r"massa", r"chef.?s kiss", r"🤌",
        r"💜", r"empolgad", r"que legal", r"maravilh",
        r"MENGÃO", r"🔴⚫",
    ],
    "sarcastic": [
        r"meio bosta", r"clássico", r"óbvio", r"parabéns.*ironia",
        r"fanfic", r"tipo quando", r"irreversível",
        r"😏", r"💅",
    ],
    "curious": [
        r"me conta", r"develop", r"interessante", r"nunca pensei",
        r"hmm", r"🤔", r"quer saber",
    ],
    "serious": [
        r"importante", r"cuidado", r"atenção", r"não sou médi",
        r"consultar.*profissional", r"fonte:", r"estud",
    ],
    "caring": [
        r"sinto muito", r"posso ajudar", r"fico aqui", r"tá tudo bem",
        r"tô aqui pra", r"force", r"❤️",
    ],
}


def detect_emotion(response_text: str, mode: str = "nerd") -> str:
    """Detect emotion from generated response text using pattern matching.

    Args:
        response_text: The text Hermione will say.
        mode: Current personality mode for bias.

    Returns:
        Detected emotion string.
    """
    text_lower = response_text.lower()

    scores = {}
    for emotion, patterns in EMOTION_PATTERNS.items():
        score = sum(1 for p in patterns if re.search(p, text_lower))
        if score > 0:
            scores[emotion] = score

    if not scores:
        # Default emotion based on mode
        if mode == "scientist":
            return "serious"
        return "neutral"

    # Return highest-scoring emotion
    return max(scores, key=scores.get)


# ============================================================
# VOICE SETTINGS BUILDER
# ============================================================

def get_voice_settings(mode: str = "nerd", emotion: str = "neutral") -> dict:
    """Build voice settings dict for ElevenLabs TTS.

    Combines mode base settings with emotion overrides.

    Args:
        mode: Personality mode ("nerd", "scientist", "mixed").
        emotion: Detected emotion ("neutral", "happy", "angry", etc.).

    Returns:
        Dict with stability, similarity_boost, style keys.
    """
    # Start with mode settings
    settings = MODE_SETTINGS.get(mode, BASE_SETTINGS).copy()

    # Apply emotion overrides (partial — only override specified keys)
    emotion_overrides = EMOTION_SETTINGS.get(emotion, {})
    for key, value in emotion_overrides.items():
        if key in settings:
            # Blend: 60% mode + 40% emotion for smooth transition
            settings[key] = settings[key] * 0.6 + value * 0.4

    return {
        "stability": round(settings["stability"], 2),
        "similarity_boost": round(settings["similarity_boost"], 2),
        "style": round(settings.get("style", 0.5), 2),
    }


def annotate_for_tts(response_text: str, mode: str = "nerd") -> dict:
    """Annotate a response with emotion and voice settings for TTS.

    Args:
        response_text: The generated response text.
        mode: Current personality mode.

    Returns:
        Dict with text, emotion, voice_settings, ready for TTS engine.
    """
    emotion = detect_emotion(response_text, mode)
    voice_settings = get_voice_settings(mode, emotion)

    return {
        "text": response_text,
        "emotion": emotion,
        "mode": mode,
        "voice_settings": voice_settings,
    }


# ============================================================
# TEXT PREPROCESSING FOR NATURAL SPEECH
# ============================================================

def preprocess_for_speech(text: str) -> str:
    """Preprocess text for more natural TTS output.

    - Removes markdown formatting (bold, italic, headers)
    - Adds natural pause markers
    - Handles emoji (removes for TTS)
    - Preserves sentence structure
    """
    # Remove markdown bold/italic
    text = re.sub(r'\*\*(.+?)\*\*', r'\1', text)
    text = re.sub(r'\*(.+?)\*', r'\1', text)

    # Remove headers
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)

    # Remove bullet points (keep the text)
    text = re.sub(r'^[\-•]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\d+\.\s+', '', text, flags=re.MULTILINE)

    # Remove emojis (TTS can't pronounce them)
    text = re.sub(
        r'[\U0001F600-\U0001F64F\U0001F300-\U0001F5FF\U0001F680-\U0001F6FF'
        r'\U0001F1E0-\U0001F1FF\U00002702-\U000027B0\U000024C2-\U0001F251'
        r'\U0001f900-\U0001f9FF\U0001fa00-\U0001fa6f\U0001fa70-\U0001faff'
        r'\U00002600-\U000026FF\U0000FE00-\U0000FE0F]+',
        '', text
    )

    # Remove code blocks
    text = re.sub(r'```[\s\S]*?```', '', text)
    text = re.sub(r'`(.+?)`', r'\1', text)

    # Clean up excessive whitespace
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = text.strip()

    return text
