import unittest
from discussion import language_profile, voice_profile

class PodcastDiscussionSettingsTests(unittest.TestCase):
    def test_hindi_uses_existing_neural_voices(self):
        self.assertEqual(language_profile("hi-IN")["voices"], ("hi-IN-SwaraNeural", "hi-IN-MadhurNeural"))
    def test_indian_english_voices_are_distinct(self):
        self.assertEqual(language_profile("en-IN")["voices"], ("en-IN-NeerjaNeural", "en-IN-PrabhatNeural"))
    def test_american_english_voices_are_distinct(self):
        self.assertEqual(language_profile("en-US")["voices"], ("en-US-AriaNeural", "en-US-GuyNeural"))
    def test_tone_controls_rate_and_pitch(self):
        calm, energetic = voice_profile("calm", "HOST"), voice_profile("energetic", "GUEST")
        self.assertNotEqual(calm["rate"], energetic["rate"])
        self.assertNotEqual(calm["pitch"], energetic["pitch"])

if __name__ == "__main__":
    unittest.main()
