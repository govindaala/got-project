import unittest

from prosody import build_prosody_plan, silence_pcm


class ProsodyTests(unittest.TestCase):
    def test_question_and_statement_pauses(self):
        plan = build_prosody_plan("यह सवाल है? यह सामान्य वाक्य है।")
        self.assertEqual(len(plan), 2)
        self.assertEqual(plan[0]["pause_ms"], 430)
        self.assertEqual(plan[0]["emotion"], "curious")
        self.assertEqual(plan[1]["pause_ms"], 300)

    def test_paragraph_boundary_pause(self):
        plan = build_prosody_plan("पहला अनुच्छेद।\n\nदूसरा अनुच्छेद।")
        self.assertEqual(plan[0]["pause_ms"], 650)
        self.assertEqual(plan[0]["pause_reason"], "paragraph")

    def test_emotion_cues(self):
        plan = build_prosody_plan("वाह, क्या विडंबना है। यह गंभीर मामला है।")
        self.assertEqual(plan[0]["emotion"], "wry")
        self.assertEqual(plan[1]["emotion"], "serious")

    def test_silence_pcm_length(self):
        self.assertEqual(len(silence_pcm(100)), 4800 * 4)

    def test_empty_input(self):
        self.assertEqual(build_prosody_plan("  "), [])


if __name__ == "__main__":
    unittest.main()
