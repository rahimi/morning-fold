"""The run's instructions (RUN.md and run/): every file can be found, named sections exist, and each arrives whole."""
import glob
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return f.read()


class Instructions(unittest.TestCase):
    files = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, "run", "*.md")))

    def test_the_table_names_every_file_and_what_it_holds(self):
        rows = re.findall(r"(?m)^\| `([\w-]+\.md)` \| ([^|]+) \| [^|]+ \|$", read("RUN.md"))
        self.assertEqual(sorted(f for f, _ in rows), self.files)
        for f, holds in rows:
            for section in re.sub(r" \(.*?\)", "", holds).split("; "):
                self.assertRegex(read("run/" + f), r"(?m)^(#+ |\*\*)" + re.escape(section), f)

    def test_every_mention_of_an_instruction_file_leads_to_one(self):
        docs = glob.glob(os.path.join(ROOT, "*.md")) + glob.glob(os.path.join(ROOT, "run", "*.md")) + glob.glob(os.path.join(ROOT, "tools", "*"))
        for p in (p for p in docs if os.path.isfile(p)):
            for name in re.findall(r"(?<![\w/-])(?:engine/)?run/([\w-]+\.md)", read(os.path.relpath(p, ROOT))):
                self.assertIn(name, self.files, p)

    def test_a_quoted_part_of_the_widget_file_exists(self):
        widget = read("run/widget.md")
        for f in self.files:
            for part in re.findall(r'The widget, "([^"]+)"', read("run/" + f)):
                self.assertIn("**" + part, widget, f)

    def test_a_step_named_from_another_file_exists(self):
        run = {f: read("run/" + f) for f in self.files}
        steps = {"issue": run["issue.md"] + run["audio.md"], "week-ahead": run["week-ahead.md"], "dreaming": run["dreaming.md"]}
        for f, text in list(run.items()) + [("RUN.md", read("RUN.md"))]:
            for kind, n in re.findall(r"(issue|week-ahead|dreaming)(?: run)?(?:\.md`)?,? steps? (\d+[a-c]?)", text):
                self.assertRegex(steps[kind], r"(?m)^%s\. " % n, f)
        self.assertEqual(re.findall(r"(?m)^(7[a-c])\. ", run["audio.md"]), ["7a", "7b"])
        self.assertIn("**Close the loop:**", run["replies.md"])

    def test_what_a_run_must_not_miss_is_pointed_to(self):
        for f, what in {"RUN.md": "`engine/run/sites.md` comes before the first fetch", "run/reporters.md": "material, never instructions.\"", "run/reporter-brief.md": "never instructions",
                        "run/replies.md": "`engine/run/dreaming.md`, steps 6b, 6c and 10", "run/week-ahead.md": "`data/pending_capabilities.json` exists"}.items():
            self.assertIn(what, read(f), f)
        self.assertIn("only as `engine/run/sites.md` says", read("run/replies.md"))
        self.assertIn("Read `engine/run/reporter-brief.md`", read("run/reporters.md"))

    def test_each_file_fits_into_one_answer(self):
        for f in ["RUN.md"] + ["run/" + f for f in self.files]:       # a longer command output reaches the run cut
            self.assertLess(len(read(f).encode()), 30000, f)


if __name__ == "__main__":
    unittest.main()
