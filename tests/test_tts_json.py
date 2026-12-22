"""model/TTS.json: every language has a default voice; every model names its backend and pins its files by size and
sha256 at one revision, with a licence."""
import json
import os
import unittest

from common import ENGINE

SPEC = json.load(open(os.path.join(ENGINE, "model", "TTS.json"), encoding="utf-8"))


class TTSJson(unittest.TestCase):
    def test_pins(self):
        self.assertEqual(set(SPEC["languages"]), {"en", "de"})
        for lang, s in SPEC["languages"].items():
            models = s["models"]
            self.assertIn(s["voice"], [v for m in models.values() for v in m["voices"]], lang)
            self.assertTrue(any(m["backend"] == "kokoro" for m in models.values()), lang)    # the fallback for unlisted voices
            for name, m in models.items():
                self.assertIn(m["backend"], ("kokoro", "pocket"), name)
                self.assertIn(name, m["files"], name)                                       # keyed by its weights file
                self.assertRegex(m["revision"], r"^([0-9a-f]{40}|model-files-v[\d.]+)$", name)   # a commit, or a release tag
                self.assertTrue(m["license"].strip(), name)
                if m["backend"] == "kokoro":
                    self.assertTrue(name.endswith(".onnx") and len(m["files"]) == 2, name)
                else:
                    self.assertEqual(sum(n.endswith(".json") for n in m["files"]), 1, name)
                    self.assertEqual({f"{v}.safetensors" for v in m["voices"]} | {name} | {n for n in m["files"] if n.endswith(".json")},
                                     set(m["files"]), name)
                    self.assertIn("CC BY", m["credit"])
                for fname, f in m["files"].items():
                    self.assertRegex(f["sha256"], r"^[0-9a-f]{64}$", fname)
                    self.assertIsInstance(f["size"], int)
                    self.assertTrue(f["from"].startswith("https://") and "/main/" not in f["from"], fname)
                    self.assertTrue(m["revision"] in f["from"], fname)

    def test_file_names_are_unique_per_language(self):
        """The cache keeps a language's files in one folder."""
        for lang, s in SPEC["languages"].items():
            names = [n for m in s["models"].values() for n in m["files"]]
            self.assertEqual(len(names), len(set(names)), lang)

    def test_gitignore_lets_it_in(self):
        self.assertIn("!model/TTS.json", open(os.path.join(ENGINE, ".gitignore")).read().splitlines())


if __name__ == "__main__":
    unittest.main()
