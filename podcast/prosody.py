"""Provider-neutral speech pacing and conservative emotion cues for podcast TTS."""
import re

SAMPLE_RATE = 48000
CHANNELS = 2
SAMPLE_WIDTH = 2
BASE_TONE = {"conversational", "serious", "humorous", "energetic", "calm", "news", "debate"}


def _sentences(text):
    value = re.sub(r"[ \t]+", " ", (text or "").strip())
    if not value:
        return []
    return [piece.strip() for piece in re.split(r"(?<=[।.!?！？])\s+", value) if piece.strip()]


def _emotion(sentence, base_tone):
    lowered = sentence.lower()
    if "?" in sentence or "？" in sentence:
        return "curious", "debate" if base_tone == "debate" else "conversational"
    if any(word in lowered for word in ("दुखद", "त्रासदी", "मृत्यु", "गंभीर", "अदालत", "संविधान", "अधिकार")):
        return "serious", "serious"
    if any(word in lowered for word in ("वाह", "कमाल", "जनाब", "विडंबना", "मज़ाक", "व्यंग्य")):
        return "wry", "humorous"
    if sentence.endswith(("!", "！")):
        return "emphatic", "energetic" if base_tone != "calm" else "calm"
    return base_tone, base_tone


def _pause(sentence, paragraph_end=False):
    if paragraph_end:
        return 650, "paragraph"
    if sentence.endswith(("?", "？")):
        return 430, "question"
    if sentence.endswith(("!", "！")):
        return 380, "exclamation"
    if sentence.endswith(("।", ".", "…")):
        return 300, "sentence"
    return 180, "clause"


def build_prosody_plan(text, tone="conversational"):
    """Split spoken text into sentence units with modest, punctuation-led pauses."""
    base = tone if tone in BASE_TONE else "conversational"
    paragraphs = re.split(r"\n\s*\n", (text or "").strip())
    plan = []
    for p_index, paragraph in enumerate(paragraphs):
        sentences = _sentences(paragraph)
        for s_index, sentence in enumerate(sentences):
            emotion, segment_tone = _emotion(sentence, base)
            paragraph_end = s_index == len(sentences) - 1 and p_index < len(paragraphs) - 1
            pause_ms, reason = _pause(sentence, paragraph_end=paragraph_end)
            plan.append({"text": sentence, "emotion": emotion, "tone": segment_tone,
                         "pause_ms": pause_ms, "pause_reason": reason})
    return plan


def silence_pcm(duration_ms):
    """Signed 16-bit stereo silence at 48 kHz."""
    frames = round(SAMPLE_RATE * max(0, int(duration_ms)) / 1000)
    return b"\\x00" * (frames * CHANNELS * SAMPLE_WIDTH)
