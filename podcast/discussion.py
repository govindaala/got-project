"""Language, voice and editorial-mode configuration for GOT podcast."""
LANGUAGES = {
    "hi-IN": {"name": "Indian Hindi", "prompt": "स्वाभाविक भारतीय हिंदी बोलें। देवनागरी और सरल बोलचाल की भाषा रखें।",
              "voices": ("hi-IN-SwaraNeural", "hi-IN-MadhurNeural")},
    "en-IN": {"name": "Indian English", "prompt": "Speak natural Indian English with clear Indian pronunciation and conversational phrasing.",
              "voices": ("en-IN-NeerjaNeural", "en-IN-PrabhatNeural")},
    "en-US": {"name": "American English", "prompt": "Speak natural American English with clear American pronunciation and conversational phrasing.",
              "voices": ("en-US-AriaNeural", "en-US-GuyNeural")},
}
TONES = {
    "conversational": {"rate": "+0%", "pitch": "+0Hz"},
    "serious": {"rate": "-5%", "pitch": "-2Hz"},
    "humorous": {"rate": "+3%", "pitch": "+2Hz"},
    "energetic": {"rate": "+8%", "pitch": "+2Hz"},
    "calm": {"rate": "-8%", "pitch": "-1Hz"},
    "news": {"rate": "+0%", "pitch": "-1Hz"},
    "debate": {"rate": "+3%", "pitch": "+1Hz"},
}
def language_profile(language):
    return LANGUAGES.get(language, LANGUAGES["hi-IN"])
def voice_profile(tone, speaker):
    return TONES.get(tone, TONES["conversational"])
