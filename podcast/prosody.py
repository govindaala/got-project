"""Provider-neutral prosody heuristics for natural podcast speech.

These are conservative starting values, not universal linguistic standards.
The actual TTS provider remains responsible for natural sentence intonation.
"""
import re

# All values are deliberately restrained to avoid theatrical or distracting delivery.
DELIVERY = {
    "question": {
        "label": "curious",
        "edge_rate_delta": 0,
        "edge_pitch_delta": 1,
        "pause_ms": 380,
        "gemini": "curious, attentive delivery with a subtle upward inflection; do not sound theatrical",
    },
    "emphasis": {
        "label": "emphatic",
        "edge_rate_delta": 2,
        "edge_pitch_delta": 1,
        "pause_ms": 360,
        "gemini": "confident, emphatic but controlled delivery; stress the key point without shouting",
    },
    "reflective": {
        "label": "reflective",
        "edge_rate_delta": -3,
        "edge_pitch_delta": -1,
        "pause_ms": 520,
        "gemini": "thoughtful, reflective delivery with a measured pace and natural pause",
    },
    "neutral": {
        "label": "natural",
        "edge_rate_delta": 0,
        "edge_pitch_delta": 0,
        "pause_ms": 300,
        "gemini": "natural conversational delivery with clear diction and varied but restrained intonation",
    },
}

BASE_GEMINI_STYLES = {
    "conversational": "warm, natural podcast conversation",
    "serious": "serious, measured and composed",
    "humorous": "lightly witty and expressive, without exaggeration",
    "energetic": "lively and engaging, without shouting",
    "calm": "calm, unhurried and reassuring",
    "news": "clear, composed newsreader delivery",
    "debate": "confident, emphatic debate delivery without aggression",
}


def analyze_delivery(text, base_tone="conversational"):
    """Infer a restrained turn-level delivery cue from the final sentence."""
    value = (text or "").strip()
    if not value:
        kind = "neutral"
    elif re.search(r"(?:\.\.\.|…)[\"'”’)]*$", value):
        kind = "reflective"
    elif re.search(r"[?？][\"'”’)]*$", value):
        kind = "question"
    elif re.search(r"[!！][\"'”’)]*$", value):
        kind = "emphasis"
    else:
        kind = "neutral"

    profile = DELIVERY[kind].copy()
    profile["kind"] = kind
    profile["base_tone"] = base_tone if base_tone in BASE_GEMINI_STYLES else "conversational"
    return profile


def edge_voice_settings(base_tone, delivery):
    """Return bounded Edge rate/pitch settings combining the selected tone and delivery."""
    tone_settings = {
        "conversational": (0, 0),
        "serious": (-5, -2),
        "humorous": (3, 2),
        "energetic": (8, 2),
        "calm": (-8, -1),
        "news": (0, -1),
        "debate": (3, 1),
    }
    rate, pitch = tone_settings.get(base_tone, tone_settings["conversational"])
    rate += int(delivery.get("edge_rate_delta", 0))
    pitch += int(delivery.get("edge_pitch_delta", 0))
    rate = max(-12, min(12, rate))
    pitch = max(-4, min(4, pitch))
    return {"rate": f"{rate:+d}%", "pitch": f"{pitch:+d}Hz"}


def gemini_delivery_style(base_tone, language, delivery):
    """Build a concise Gemini 3.8 style instruction; no instruction is spoken aloud."""
    language_name = {
        "hi-IN": "natural Indian Hindi",
        "en-IN": "natural Indian English",
        "en-US": "natural American English",
    }.get(language, "the selected language")
    base = BASE_GEMINI_STYLES.get(base_tone, BASE_GEMINI_STYLES["conversational"])
    return (
        f"{base} in {language_name}; {delivery['gemini']}. "
        "Keep the speaker identity consistent, articulate names clearly, "
        "vary pitch naturally, and avoid exaggerated acting."
    )


def pause_after_chunk(text, is_last=False):
    """Conservative silence duration appended after a synthesized chunk/turn."""
    value = (text or "").rstrip()
    if re.search(r"(?:\.\.\.|…)[\"'”’)]*$", value):
        return max(520, DELIVERY["reflective"]["pause_ms"])
    if re.search(r"[?？][\"'”’)]*$", value):
        return DELIVERY["question"]["pause_ms"]
    if re.search(r"[!！][\"'”’)]*$", value):
        return DELIVERY["emphasis"]["pause_ms"]
    if re.search(r"[।.!][\"'”’)]*$", value):
        return 420 if is_last else DELIVERY["neutral"]["pause_ms"]
    return 260 if not is_last else 420


def silence_pcm(milliseconds):
    """48 kHz, stereo, signed 16-bit PCM silence."""
    frames = max(0, int(48000 * milliseconds / 1000))
    return b"\\x00" * (frames * 2 * 2)
