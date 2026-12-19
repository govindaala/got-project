import unittest
from unittest.mock import patch

import space_reel_pipeline as pipeline


class ShotPlanTests(unittest.TestCase):
    def test_normalize_scene_into_machine_readable_shots(self):
        plan = pipeline._normalize_visual_plan({"scenes": [{
            "scene_no": 2,
            "asset_type": "image",
            "narration_excerpt": "Neurons form a network.",
            "search_query": "fluorescent neurons microscopy",
            "alternate_search_queries": ["neuron cell culture"],
            "visual_description": "Fluorescent neurons under microscope"
        }]})
        shot = plan["scenes"][0]["shots"][0]
        self.assertEqual(shot["shot_id"], "02A")
        self.assertEqual(shot["asset_type"], "image")
        self.assertEqual(shot["search_queries"][0], "fluorescent neurons microscopy")
        self.assertEqual(plan["image_search_queries"], ["fluorescent neurons microscopy"])

    def test_keeps_multiple_shots_separate(self):
        plan = pipeline._normalize_visual_plan({"scenes": [{
            "scene_no": 3,
            "narration_excerpt": "Compare silicon and brain.",
            "shots": [
                {"shot_id": "03A", "asset_type": "image", "search_queries": ["CPU processor closeup", "silicon chip macro"]},
                {"shot_id": "03B", "asset_type": "video", "search_queries": ["neurons firing microscopy", "neural activity video"]}
            ]
        }]})
        self.assertEqual([x["shot_id"] for x in plan["scenes"][0]["shots"]], ["03A", "03B"])
        self.assertEqual(plan["image_search_queries"], ["CPU processor closeup"])
        self.assertEqual(plan["video_search_queries"], ["neurons firing microscopy"])

    def test_search_is_called_once_per_shot_and_provenance_is_preserved(self):
        script = {"visual_plan": {"scenes": [{
            "scene_no": 4, "shots": [
                {"shot_id": "04A", "asset_type": "image", "search_queries": ["2D neuron culture petri dish", "flat neuron culture"]},
                {"shot_id": "04B", "asset_type": "image", "search_queries": ["3D neural scaffold", "hydrogel lattice neurons"]}
            ]
        }]}}
        calls = []
        def fake_collect(query, alternates, **kwargs):
            calls.append((query, kwargs))
            return [{"url": "https://example.test/" + str(len(calls)), "file": "space_reels_output/media/" + str(len(calls)) + ".jpg",
                     "sha256": str(len(calls)), "media_type": "image", "title": query}]
        with patch.object(pipeline, "collect_media", side_effect=fake_collect):
            result = pipeline.collect_media_for_scenes(script, {"results": []})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][1]["file_prefix"], "scene_004_shot_01")
        self.assertEqual(calls[1][1]["file_prefix"], "scene_004_shot_02")
        self.assertEqual([x["shot_id"] for x in result], ["04A", "04B"])
        self.assertEqual([x["scene_no"] for x in result], [4, 4])


if __name__ == "__main__":
    unittest.main()
