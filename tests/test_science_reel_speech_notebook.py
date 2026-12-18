import ast
import json
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "notebooks" / "space_reel_indicf5.ipynb"


def load_notebook_helpers():
    notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
    cells = [c for c in notebook.get("cells", []) if c.get("cell_type") == "code"]
    if len(cells) != 1:
        raise AssertionError(f"Expected one IndicF5 code cell, found {len(cells)}")
    source = "".join(cells[0].get("source", []))
    tree = ast.parse(source, filename=str(NOTEBOOK))
    wanted = {"clean_tts_text", "group_tts_sentences"}
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in wanted]
    if {node.name for node in nodes} != wanted:
        raise AssertionError("Notebook is missing speech-cleaning/grouping helpers")
    namespace = {"re": re}
    module = ast.Module(body=nodes, type_ignores=[])
    exec(compile(module, str(NOTEBOOK), "exec"), namespace)
    return namespace


class IndicF5SpeechPreparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helpers = load_notebook_helpers()

    def test_removes_editorial_brackets_and_markdown(self):
        clean = self.helpers["clean_tts_text"](
            "वाचक: नमस्कार। [दो सेकंड रुकें] **अगला भाग** (धीरे बोलें)।"
        )
        self.assertNotIn("[", clean)
        self.assertNotIn("]", clean)
        self.assertNotIn("**", clean)
        self.assertIn("अगला भाग", clean)
        self.assertIn("धीरे बोलें", clean)

    def test_groups_two_sentences_without_dropping_content(self):
        groups = self.helpers["group_tts_sentences"](
            "पहला वाक्य है। दूसरा वाक्य है। तीसरा वाक्य है। चौथा वाक्य है।", 2
        )
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0], "पहला वाक्य है। दूसरा वाक्य है।")
        self.assertEqual(groups[1], "तीसरा वाक्य है। चौथा वाक्य है।")

    def test_keeps_single_sentence(self):
        self.assertEqual(
            self.helpers["group_tts_sentences"]("एक ही वाक्य है।", 2),
            ["एक ही वाक्य है।"],
        )


if __name__ == "__main__":
    unittest.main()
