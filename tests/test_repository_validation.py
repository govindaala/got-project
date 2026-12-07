import ast
import os
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


class RepositoryValidationTests(unittest.TestCase):
    def test_all_python_files_compile(self):
        ignored = {".git", "__pycache__"}
        for path in ROOT.rglob("*.py"):
            if any(part in ignored for part in path.parts):
                continue
            with self.subTest(path=str(path.relative_to(ROOT))):
                source = path.read_text(encoding="utf-8")
                compile(source, str(path), "exec")

    def test_editorial_presets_are_loaded_from_scripts_md(self):
        from main import choose_fact

        with patch.dict(os.environ, {"CONTENT_PRESET": "delimitation_critical_2026"}):
            fact = choose_fact()
        self.assertTrue(fact.get("script"))
        self.assertTrue(fact.get("visual_scenes"))
        self.assertIn("परिसीमन", fact.get("topic", ""))


if __name__ == "__main__":
    unittest.main()
