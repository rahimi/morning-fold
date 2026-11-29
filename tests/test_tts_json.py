"""model/TTS.json: every language pins its files by size and sha256, a revision and a licence."""
import json
import os
import re
import unittest

from common import ENGINE


class TTSJson(unittest.TestCase):
    def test_pins(self):
        spec = json.load(open(os.path.join(ENGINE, "model", "TTS.json"), encoding="utf-8"))
        self.assertEqual(set(spec["languages"]), {"en", "de"})
        for lang, s in spec["languages"].items():
            self.assertRegex(s["revision"], r"^([0-9a-f]{40}|model-files-v[\d.]+)$", lang)   # a commit, or a release tag
            self.assertTrue(s["license"].strip(), lang)
            self.assertIn(s["voice"], s["voices"])
            self.assertEqual(sum(n.endswith(".onnx") for n in s["files"]), 1, lang)
            for name, f in s["files"].items():
                self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$", name)
                self.assertIsInstance(f["size"], int)
                self.assertTrue(f["from"].startswith("https://") and "/main/" not in f["from"], name)
                self.assertTrue(s["revision"] in f["from"], name)

    def test_gitignore_lets_it_in(self):
        self.assertIn("!model/TTS.json", open(os.path.join(ENGINE, ".gitignore")).read().splitlines())


if __name__ == "__main__":
    unittest.main()
