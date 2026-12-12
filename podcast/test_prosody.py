import unittest

from prosody import (
    analyze_delivery,
    edge_voice_settings,
    gemini_delivery_style,
    pause_after_chunk,
    silence_pcm,
)


class ProsodyTests(unittest.TestCase):
    def test_question_gets_curious_delivery_and_pause(self):
        profile = analyze_delivery("आपकी राय में यह सही है?", "conversational")
        self.assertEqual(profile["kind"], "question")
        self.assertEqual(profile["label"], "curious")
        self.assertEqual(pause_after_chunk("आपकी राय में यह सही है?", True), 380)

    def test_ellipsis_gets_reflective_delivery(self):
        profile = analyze_delivery("लेकिन असली सवाल तो यह है…", "serious")
        self.assertEqual(profile["kind"], "reflective")
        self.assertEqual(pause_after_chunk("लेकिन असली सवाल तो यह है…", True), 520)

    def test_exclamation_is_emphatic_but_bounded(self):
        profile = analyze_delivery("यह बहुत बड़ा सवाल है!", "conversational")
        settings = edge_voice_settings("conversational", profile)
        self.assertEqual(profile["kind"], "emphasis")
        self.assertEqual(settings, {"rate": "+2%", "pitch": "+1Hz"})

    def test_edge_settings_remain_bounded(self):
        profile = analyze_delivery("सामान्य कथन।", "energetic")
        settings = edge_voice_settings("energetic", profile)
        self.assertEqual(settings["rate"], "+8%")
        self.assertEqual(settings["pitch"], "+2Hz")

    def test_gemini_style_contains_language_and_delivery(self):
        profile = analyze_delivery("क्या यह सही है?", "conversational")
        style = gemini_delivery_style("conversational", "hi-IN", profile)
        self.assertIn("Indian Hindi", style)
        self.assertIn("curious", style)

    def test_silence_pcm_has_expected_48khz_stereo_size(self):
        self.assertEqual(len(silence_pcm(100)), 48000 * 2 * 2 // 10)
        self.assertEqual(silence_pcm(0), b"")

    def test_pause_defaults_are_conservative(self):
        self.assertEqual(pause_after_chunk("सामान्य वाक्य।", False), 300)
        self.assertEqual(pause_after_chunk("सामान्य वाक्य।", True), 420)


if __name__ == "__main__":
    unittest.main()
