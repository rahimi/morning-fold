"""graph.py brief: the JSON with the rules in full, and the same as text in pages a Bash answer can hold."""
import datetime
import json
import os
import subprocess
import sys
import unittest

from common import ENGINE, run, run_json, tmp_home
from test_graph import add_nodes

LIMIT = 25_000      # bytes: what a Bash answer is measured in
KEYS = ["today", "last_issue", "reader", "printed_last_7_days", "rules", "open_theses", "open_questions", "recent_answers",
        "reactions_30d", "facts_since_last_issue", "facts_since_count", "most_connected", "sources", "graph"]


def day(back):
    return (datetime.datetime.now(datetime.timezone.utc).date() - datetime.timedelta(days=back)).isoformat()


class Brief(unittest.TestCase):
    def setUp(self):
        self.home = tmp_home(self)
        self.file = os.path.join(os.path.dirname(self.home), "brief.json")

    def big(self):
        """An invented paper with more than a page of everything: 60 long rules, 120 new facts, a paragraph over a page."""
        self.rules = {f"Lesson {k} on glass claims": f"Lesson {k}: " + f"weigh invented figure {k} against the filing. " * (k % 20 + 1) + f"End {k}."
                      for k in range(60)}
        nodes = [{"id": f"rule:{k}", "type": "Rule", "name": n, "text": t, "props": {"helpful": k}}
                 for k, (n, t) in enumerate(self.rules.items())]
        nodes += [{"id": f"company:harrow-{k}", "type": "Company", "name": f"Harrow Mutual {k}"} for k in range(121)]
        nodes += [{"id": "issue:last", "type": "Issue", "name": "Issue", "props": {"date": day(1), "number": 7}},
                  {"id": "article:harrow", "type": "Article", "name": "Harrow"}]
        add_nodes(self.home, nodes, [
            {"id": f"e:new{k}", "src": f"company:harrow-{k}", "rel": "PARTNERED_WITH", "dst": "company:harrow-120", "created": day(0),
             "valid_from": day(k % 9), "confidence": 0.7, "source": "article:harrow", "quote": f"Harrow {k} said\nit signed " + "x" * 90}
            for k in range(120)])
        self.long = " ".join(f"word{k}" for k in range(6000))       # one line of 50,000 characters
        with open(os.path.join(self.home, "reader.md"), "a") as f:
            f.write("\n" + self.long + "\n")

    def pages(self):
        """Every page, each found by running the command the one before it ends with, as it stands there."""
        text = run("graph.py", "brief", "--out", self.file, home=self.home, check=True).stdout
        got = [text]
        while ", next: " in text.splitlines()[-1]:
            cmd = text.splitlines()[-1].split(", next: ", 1)[1].replace("python3", sys.executable, 1)
            text = subprocess.run(cmd, shell=True, capture_output=True, text=True, check=True, cwd=self.home,
                                  env={**os.environ, "MORNING_FOLD_HOME": self.home}).stdout
            got.append(text)
            self.assertLess(len(got), 20)
        return got

    def test_a_large_brief_arrives_whole_in_pages(self):
        self.big()
        pages = self.pages()
        self.assertGreater(len(pages), 3)
        self.assertLessEqual(max(len(p.encode()) for p in pages), LIMIT)
        self.assertTrue(pages[-1].splitlines()[-1].endswith(f"page {len(pages)} of {len(pages)}, the last"))
        lines = [x for p in pages for x in p.splitlines()[:-2]]         # without the foot and the blank line before it
        for name, text in self.rules.items():
            self.assertEqual(sum(x.startswith(f"- {name}: {text} (helpful ") for x in lines), 1, name)
        self.assertEqual(" ".join(x.strip() for x in lines if x.strip().startswith("word")), self.long)   # split at spaces, nothing lost
        facts = [x for x in lines if "—PARTNERED_WITH→" in x]
        self.assertEqual((len(facts), len(set(facts))), (40, 40))
        for part in (day(0), "Harrow Mutual 120", "0.7", "article:harrow", 'said it signed x'):       # one line per fact
            self.assertIn(part, facts[0])
        self.assertTrue(any("40 of 120 shown" in x and x.endswith("80 more") for x in lines))

    def test_the_limit_counts_bytes_and_cuts_between_characters(self):
        rules = {f"Урок {k}": "проверяй цифру по отчёту " * 20 + f"конец {k}" for k in range(40)}         # two bytes a letter
        solid = "保険" * 9000                                                                             # one line, no space, 54,000 bytes
        add_nodes(self.home, [{"id": f"rule:ru{k}", "type": "Rule", "name": n, "text": t} for k, (n, t) in enumerate(rules.items())])
        with open(os.path.join(self.home, "reader.md"), "a", encoding="utf-8") as f:
            f.write("\n" + solid + "\n")
        pages = self.pages()
        self.assertLessEqual(max(len(p.encode()) for p in pages), LIMIT)
        lines = [x for p in pages for x in p.splitlines()[:-2]]
        self.assertEqual(sum(x.startswith(f"- {n}: {t} (") for x in lines for n, t in rules.items()), 40)
        self.assertEqual("".join(x for x in lines if x.startswith("保") or x.startswith("険")), solid)

    def test_an_open_question_shows_its_qid(self):
        add_nodes(self.home, [{"id": "question:shorter-issue", "type": "Question", "name": "Shorter?", "props": {"qid": "q-len-7"}}])
        line = next(x for p in self.pages() for x in p.splitlines() if x.startswith("- question:shorter-issue"))
        self.assertIn(" qid q-len-7 ", line)

    def test_the_sections_come_in_the_order_a_run_needs_them(self):
        heads = [x.split()[1].rstrip(":") for p in self.pages() for x in p.splitlines() if x.startswith("=== ")]
        self.assertEqual(heads, ["reader", "rules", "open_questions", "recent_answers", "open_theses", "printed_last_7_days",
                                 "reactions_30d", "facts_since_last_issue", "most_connected", "sources"])

    def test_the_file_is_the_json_that_brief_alone_prints(self):
        self.big()
        run("graph.py", "brief", "--out", self.file, home=self.home, check=True)
        alone = run("graph.py", "brief", home=self.home, check=True).stdout
        self.assertEqual(open(self.file, encoding="utf-8").read(), alone)
        b = json.loads(alone)
        self.assertEqual(list(b), KEYS)             # what older prompts and replays read
        self.assertEqual({r["name"]: r["why"] for r in b["rules"] if r["name"] in self.rules}, self.rules)      # in full
        self.assertEqual((len(b["facts_since_last_issue"]), b["facts_since_count"]), (40, 120))

    def test_a_retired_rule_is_in_neither(self):
        add_nodes(self.home, [{"id": f"rule:{s}", "type": "Rule", "name": f"A {s} lesson", "text": "x", "props": {"status": s}}
                              for s in ("retired", "active")])
        names = [r["name"] for r in run_json("graph.py", "brief", home=self.home)["rules"]]
        self.assertEqual(("A active lesson" in names, "A retired lesson" in names), (True, False))
        text = "".join(self.pages())
        self.assertEqual(("A active lesson" in text, "A retired lesson" in text), (True, False))

    def test_a_cut_text_says_so(self):
        add_nodes(self.home, [{"id": "question:q", "type": "Question", "name": "Shorter?", "text": "w" * 300, "props": {"qid": "q"}}])
        q = run_json("graph.py", "brief", home=self.home)["open_questions"][0]
        self.assertEqual(q["why"], "w" * 199 + "…")

    def test_a_wrong_page_or_file_is_an_error(self):
        for args in (("--page", "0"), ("--page", "9"), ("--page", "two"), ("--page",), ("--out",), ("--out", "--page", "1")):
            self.assertIn("error", run_json("graph.py", "brief", *args, home=self.home), args)


if __name__ == "__main__":
    unittest.main()
