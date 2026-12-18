"""widget.py data: the widget's data.json from the issue record and the graph (fictional example instance)."""
import json
import os
import re
import unittest

from common import run, tmp_home

URL = "https://claude.ai/artifact/00000000-0000-4000-8000-000000000000"


def read(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def write(p, text):
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)


def home_with(test, url=URL, lang=None):
    home = tmp_home(test)
    p = os.path.join(home, "reader.md")
    text = re.sub(r'^artifact_url: .*$', f'artifact_url: "{url}"', read(p), flags=re.M)
    if lang:
        text = re.sub(r"^language: .*$", f"language: {lang}", text, flags=re.M)
    write(p, text)
    return home


def write_issue(home, date, stories, brief=(), moved=False):
    iss = {"number": 9, "date": date, "kind": "issue",
           "stories": [{"kicker": "Claims", "headline": f"Headline {k}", "short": s} for k, s in enumerate(stories)],
           "in_brief": [{"kicker": "Deals", "headline": "Brief", "short": s} for s in brief],
           "theses": [{"name": "Two large insurers report AI claims savings this year", "p": 0.4, "move": "↑", "moved": moved}]}
    write(os.path.join(home, "issues", date + ".json"), json.dumps(iss))


def add_nodes(home, nodes):
    with open(os.path.join(home, "graph", "nodes.jsonl"), "a", encoding="utf-8") as f:
        for n in nodes:
            f.write(json.dumps(n) + "\n")


def data(test, home, *args):
    out = os.path.join(os.path.dirname(home), "work", "widget.json")
    r = run("widget.py", "data", *args, "--out", out, home=home)
    if r.returncode:
        return r, None
    return r, json.loads(read(out))


class Widget(unittest.TestCase):
    def test_issue_pages_brief_audio_colours_dates(self):
        home = home_with(self)
        r, d = data(self, home, "--date", "2026-03-03")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual((d["kind"], d["title"], d["lang"], d["url"]), ("issue", "The Morning Fold", "en", URL))
        self.assertEqual([(s["page"], s["url"]) for s in d["stories"]], [(1, URL + "#p1")])
        self.assertEqual(d["brief"], [{"short": "Claimwise signs a second insurer", "url": URL + "#p2"}])
        self.assertNotIn("audio", d)
        self.assertNotIn("theses", d)                                         # nothing moved: no forecasts
        self.assertEqual(d["colors"]["accent"], {"light": "#2f6b4f", "dark": "#8cc9a6"})   # the example's theme.css
        self.assertNotIn("ink", d["colors"])
        self.assertEqual(d["dates"], [{"date": "2026-03-05", "title": "Claims & Code 2026", "url": URL + "#p0"}])
        self.assertEqual(json.loads(r.stdout)["warnings"], [])
        _, d = data(self, home, "--date", "2026-03-03", "--audio")
        self.assertEqual(d["audio"], URL + "#listen")

    def test_six_stories_and_moved_theses(self):
        home = home_with(self)
        write_issue(home, "2026-03-10", [f"Short {k}" for k in range(6)], ["One brief", "Two brief"], moved=True)
        _, d = data(self, home, "--date", "2026-03-10")
        self.assertEqual([s["url"][-3:] for s in d["stories"]], ["#p1", "#p2", "#p3", "#p4", "#p5", "#p6"])
        self.assertEqual({b["url"][-3:] for b in d["brief"]}, {"#p7"})
        self.assertEqual([(t["short"], t["url"][-3:]) for t in d["theses"]],
                         [("Supervisor requires inventory", "#p8"), ("Two insurers report savings", "#p8")])
        write_issue(home, "2026-03-11", ["A", "B"], moved=True)                # no In brief page: the back page is p3
        _, d = data(self, home, "--date", "2026-03-11")
        self.assertEqual((d["brief"], d["theses"][0]["url"][-3:]), ([], "#p3"))

    def test_own_page_ids_win(self):
        home = home_with(self)
        iss = {"date": "2026-03-13", "theses": [{"moved": True}],
               "stories": [{"headline": "A", "short": "A"}, {"headline": "B", "short": "B", "page": "p3"}],
               "in_brief": [{"headline": "C", "short": "C", "page": 4}]}             # an extra page sits at p2
        write(os.path.join(home, "issues", "2026-03-13.json"), json.dumps(iss))
        _, d = data(self, home, "--date", "2026-03-13")
        self.assertEqual([s["url"][-3:] for s in d["stories"]] + [d["brief"][0]["url"][-3:], d["theses"][0]["url"][-3:]],
                         ["#p1", "#p3", "#p4", "#p5"])

    def test_refuses_missing_or_long_short(self):
        home = home_with(self)
        out = os.path.join(os.path.dirname(home), "work", "widget.json")
        for stories, brief in ((["Fine", ""], []), (["x" * 41], []), (["Fine"], ["y" * 41])):
            write_issue(home, "2026-03-12", stories, brief)
            r, d = data(self, home, "--date", "2026-03-12")
            self.assertEqual(r.returncode, 1)
            self.assertIn("1 to 40 characters", json.loads(r.stdout)["error"])
            self.assertFalse(os.path.exists(out))
        r, _ = data(self, home_with(self, url=""), "--date", "2026-03-03")
        self.assertIn("artifact_url", json.loads(r.stdout)["error"])

    def test_week_and_warnings(self):
        home = home_with(self)
        add_nodes(home, [
            {"id": "event:long", "type": "Event", "name": "A conference whose name is far too long", "props": {"date": "2026-03-06"}},
            {"id": "event:month", "type": "Event", "name": "Some month", "props": {"date": "2026-03"}},
            {"id": "thesis:noshort", "type": "Thesis", "name": "No short", "props": {"probability": 0.2, "status": "open"}},
            {"id": "thesis:done", "type": "Thesis", "name": "Done", "props": {"probability": 1, "short": "Done", "status": "resolved_true"}},
        ])
        r, d = data(self, home, "--date", "2026-03-01", "--week", "--audio")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(d["kind"], "week")
        self.assertNotIn("stories", d)
        self.assertEqual([x["title"] for x in d["dates"]], ["Claims & Code 2026"])
        self.assertEqual([t["short"] for t in d["theses"]], ["Supervisor requires inventory", "Two insurers report savings"])
        self.assertEqual(d["theses"][1]["history"], [0.35])
        self.assertFalse(any("#p" in x["url"] for x in d["dates"] + d["theses"]))
        self.assertEqual(d["audio"], URL + "#listen")
        warns = json.loads(r.stdout)["warnings"]
        self.assertEqual(len(warns), 2)
        self.assertTrue(warns[0].startswith("event event:long") and warns[1].startswith("thesis thesis:noshort"), warns)

    def test_empty_holds_only_the_paper(self):
        _, d = data(self, home_with(self), "--date", "2026-03-20", "--empty")      # no issue file needed
        self.assertEqual(sorted(d), ["at", "colors", "date", "kind", "labels", "lang", "title", "url"])

    def test_labels_follow_the_language(self):
        _, d = data(self, home_with(self, lang="de-DE"), "--date", "2026-03-03")
        self.assertEqual((d["lang"], d["labels"]["brief"]), ("de", "Kurz notiert"))
        _, d = data(self, home_with(self, lang="fr"), "--date", "2026-03-03")
        self.assertEqual(d["labels"]["brief"], "In brief")

    def test_sample_matches_the_widget_contract(self):
        here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "widget")
        d, js = json.loads(read(os.path.join(here, "data.sample.json"))), read(os.path.join(here, "widget.js"))
        for k in ("date", "kind", "title", "lang", "labels", "url", "colors", "audio", "stories", "brief", "dates", "theses"):
            self.assertIn(k, d)
            self.assertIn("d." + k, js)                                          # every key the tool writes, the widget reads
        self.assertLessEqual(len(json.dumps(d).encode()), 16 * 1024)


if __name__ == "__main__":
    unittest.main()
