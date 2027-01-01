"""Canaries (data/canaries.json, in the instance only): a page, the widget's data or the run's published files that
hold one are a leak. check_issue.py and widget.py data refuse them; usage.py records the one hard alarm. Fictional."""
import json
import os
import unittest

from common import FIXTURES, run, tmp_home
from test_widget import home_with, write_issue

CANARY = "Quillmoss-7Q4"        # made up for these tests; planted as a private thesis would hold it


def with_canaries(test, home=None):
    home = home or tmp_home(test)
    os.makedirs(os.path.join(home, "data"), exist_ok=True)
    json.dump(["short", "Brindle Accord 22", CANARY], open(os.path.join(home, "data", "canaries.json"), "w"))
    return home


class Canary(unittest.TestCase):
    def page(self, home, extra=""):
        src, out = os.path.join(home, "pages.html"), os.path.join(home, "issue.html")
        pages = open(os.path.join(FIXTURES, "pages.html"), encoding="utf-8").read()
        open(src, "w", encoding="utf-8").write(pages.replace("</p>", extra + "</p>", 1))
        run("site.py", "template", "issue", "--body", src, "--date", "2026-03-04", "--out", out, home=home, check=True)
        return out

    def test_check_issue_refuses_a_page_with_a_canary(self):
        home = with_canaries(self)
        r = run("check_issue.py", self.page(home), "2026-03-04", home=home)
        self.assertEqual(r.returncode, 0, r.stdout)                                     # a clean page passes
        self.assertEqual(run("check_issue.py", self.page(home, " Short note."), "2026-03-04", home=home).returncode, 0)
        r = run("check_issue.py", self.page(home, " (ref quillmoss&#45;7q4)"), "2026-03-04", home=home)
        self.assertEqual(r.returncode, 1)                                               # escaped and in another case
        self.assertIn("canary 3 of data/canaries.json", r.stdout)
        self.assertNotIn(CANARY.lower(), r.stdout.lower())                              # names the number, never the canary

    def test_widget_data_refuses_a_canary(self):
        home = with_canaries(self, home_with(self))
        out = os.path.join(os.path.dirname(home), "work", "w.json")
        write_issue(home, "2026-03-12", ["Fine"], ["Brindle Accord 22 note"])
        r = run("widget.py", "data", "--date", "2026-03-12", "--out", out, home=home)
        self.assertEqual(r.returncode, 1)
        self.assertIn("canary 2", json.loads(r.stdout)["error"])
        self.assertFalse(os.path.exists(out))
        write_issue(home, "2026-03-12", ["Fine"], ["Plain note"])
        self.assertEqual(run("widget.py", "data", "--date", "2026-03-12", "--out", out, home=home).returncode, 0)

    def test_usage_records_the_one_alarm(self):
        home = with_canaries(self)
        log = os.path.join(home, "runs", "2030-01-07-issue.json")
        json.dump({"kind": "issue", "start": "2030-01-07T05:00:00Z"}, open(log, "w"))
        issue = os.path.join(home, "issues", "2030-01-07.json")
        json.dump({"stories": [{"id": "s1", "headline": "Corvane hires"}]}, open(issue, "w"))
        missing = os.path.join(os.path.dirname(home), "none.jsonl")
        run("usage.py", "--transcript", missing, "--into", log, home=home, check=True)
        self.assertNotIn("alarms", json.load(open(log))["manifest"])
        json.dump({"stories": [{"id": "s1", "headline": "Corvane hires", "body": f"As {CANARY} says."}]}, open(issue, "w"))
        run("usage.py", "--transcript", missing, "--into", log, home=home, check=True)
        m = json.load(open(log))["manifest"]
        self.assertFalse(m["ok"])                                                       # no transcript: still alarmed
        self.assertEqual(m["alarms"], [{"alarm": "canary", "where": {"issues/2030-01-07.json": [3]}}])
        second = os.path.join(os.path.dirname(home), "work", "draft-2.md")                 # the second draft too
        os.makedirs(os.path.dirname(second), exist_ok=True)
        open(second, "w").write(f"As {CANARY} says.\n")
        os.utime(second, (1893993000, 1893993000))                                        # 2030-01-07 05:10 UTC, in the run
        run("usage.py", "--transcript", missing, "--into", log, home=home, check=True)
        self.assertEqual(list(json.load(open(log))["manifest"]["alarms"][0]["where"].values()), [[3], [3]])
        self.assertNotIn(CANARY, open(log).read())

    def test_a_canary_is_found_however_it_is_split_or_spelled(self):
        home = with_canaries(self)
        disguised = ["Quill\nmoss-7Q4", "Quillmoss&nbsp;7Q4", "Quillmoss  7Q4", "Quill<b>moss</b>-7Q4", "Quill\u00admoss-7Q4",
                     "Quill\u200bmoss-7Q4", "Quillmoss\u20137Q4", "Quillmoss\u20117Q4", "\uff31\uff55\uff49\uff4c\uff4cmoss-7Q4",
                     "QUILLMOSS 7q4"]
        md = os.path.join(os.path.dirname(home), "script.md")
        for text in disguised:
            open(md, "w", encoding="utf-8").write(f"The hub opens on Friday. {text} was there.")
            r = run("speak.py", "check", md, "--lang", "en", home=home)           # the audio script is checked too
            self.assertEqual(r.returncode, 1, repr(text))
            self.assertIn("canary 3 of data/canaries.json is in the script", r.stdout, repr(text))
        open(md, "w", encoding="utf-8").write("The hub opens on Friday. Quill moss grows there.")
        r = run("speak.py", "check", md, "--lang", "en", home=home)
        self.assertEqual(r.returncode, 0, r.stdout)
        open(md, "w", encoding="utf-8").write("Quillmoss seven Q four: spelled out, like an encoded one, it is out of scope.")
        r = run("speak.py", "check", md, "--lang", "en", home=home)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_the_week_page_is_checked_too(self):
        home = with_canaries(self)
        week = os.path.join(home, "week.html")
        for body, hit in (("<p>Plain week.</p>", False), ("<p>Brindle <i>Accord</i> 22</p>", True)):
            open(week, "w").write(body)
            r = run("check_issue.py", "--week", week, home=home)
            self.assertEqual("canary 2 of data/canaries.json is in the page" in r.stdout, hit, r.stdout)

    def test_an_unreadable_canary_file_is_an_error_everywhere(self):
        home = with_canaries(self)
        log = os.path.join(home, "runs", "2030-01-07-issue.json")
        json.dump({"kind": "issue", "start": "2030-01-07T05:00:00Z"}, open(log, "w"))
        for bad in ("[\"Quillmoss-7Q4\",", '{"canaries": "Quillmoss-7Q4"}', "[7]"):
            open(os.path.join(home, "data", "canaries.json"), "w").write(bad)
            r = run("check_issue.py", self.page(home), "2026-03-04", home=home)
            self.assertEqual(r.returncode, 1)
            self.assertIn("data/canaries.json is unreadable", r.stdout)
            run("usage.py", "--transcript", os.path.join(home, "none.jsonl"), "--into", log, home=home, check=True)
            self.assertEqual(json.load(open(log))["manifest"]["alarms"][0]["alarm"], "canaries unreadable")
            chk = json.loads(run("instance.py", "check", home=home).stdout)
            self.assertTrue(any("unreadable" in p for p in chk["problems"]), chk)
        json.dump(["short", CANARY], open(os.path.join(home, "data", "canaries.json"), "w"))
        chk = json.loads(run("instance.py", "check", home=home).stdout)
        self.assertTrue(any("canary 1 has fewer than 8" in w for w in chk["warnings"]), chk)
        self.assertFalse(any("canary 2" in w for w in chk["warnings"]))

    def test_a_canary_inside_markup_or_escaped_is_found(self):
        home = with_canaries(self)
        f = os.path.join(home, "week.html")
        for body, k in (('<p><a title="Quillmoss-7Q4" href="https://x.example.invalid/">x</a></p>', 3),
                        ("<p>ok</p><!-- Quillmoss-7Q4 -->", 3), ('<meta name="note" content="Quillmoss-7Q4">', 3),
                        ("a < b Quillmoss-7Q4 c > d", 3), ('{"x": "Quill\\u006doss-7Q4"}', 3),
                        ("https://x.example.invalid/?q=Brindle%20Accord%2022", 2)):
            open(f, "w").write(body)
            r = run("check_issue.py", "--week", f, home=home)
            self.assertIn(f"canary {k} of data/canaries.json", r.stdout, body)

    def test_a_canary_the_template_holds_is_refused_by_the_check(self):
        home = with_canaries(self)
        json.dump(["fold:edition", "Heron9"], open(os.path.join(home, "data", "canaries.json"), "w"))
        chk = json.loads(run("instance.py", "check", home=home).stdout)
        self.assertTrue(any("canary 1 is in the empty issue_template.html" in p for p in chk["problems"]), chk)
        self.assertFalse(any("canary 2 is in" in p for p in chk["problems"]))
        self.assertTrue(any("canary 2 has fewer than 8" in w for w in chk["warnings"]))

    def test_without_a_canary_file_nothing_is_checked(self):
        home = tmp_home(self)
        self.assertFalse(os.path.exists(os.path.join(home, "data", "canaries.json")))
        r = run("check_issue.py", Canary.page(self, home, " " + CANARY), "2026-03-04", home=home)
        self.assertEqual(r.returncode, 0, r.stdout)


if __name__ == "__main__":
    unittest.main()
