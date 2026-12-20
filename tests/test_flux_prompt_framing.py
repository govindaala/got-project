import unittest

import z_image_full_pipeline as pipeline


class FluxPromptFramingTests(unittest.TestCase):
    def test_adds_camera_and_spatial_direction_when_missing(self):
        source = "A detailed documentary view of a farmer irrigating a wheat field. " * 8
        result = pipeline._complete_prompt_framing(source, "shot_08")
        lowered = result.casefold()
        self.assertTrue(any(x in lowered for x in ("camera", "shot", "angle", "wide")))
        self.assertTrue(any(x in lowered for x in ("foreground", "midground", "background", "composition")))
        self.assertIn(source.strip(), result)

    def test_does_not_duplicate_existing_framing(self):
        source = (
            "Camera angle: close-up at eye level. Foreground soil, midground roots, "
            "background field. " + "Detailed realistic textures and natural light. " * 12
        )
        result = pipeline._complete_prompt_framing(source, "shot_09")
        self.assertEqual(result, source.strip())


if __name__ == "__main__":
    unittest.main()
