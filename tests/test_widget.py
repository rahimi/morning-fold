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
        self.assertEqual(d["brief"], [{"short": "Tallyfern signs a second insurer", "url": URL + "#p2"}])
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

    def test_back_page_wins_for_theses(self):
        home = home_with(self)
        iss = {"date": "2026-03-13", "back_page": "p9", "theses": [{"moved": True}], "stories": [{"headline": "A", "short": "A"}]}
        write(os.path.join(home, "issues", "2026-03-13.json"), json.dumps(iss))
        _, d = data(self, home, "--date", "2026-03-13")
        self.assertEqual({t["url"][-3:] for t in d["theses"]}, {"#p9"})

    def test_dates_window_running_events_caps_and_order(self):
        home = home_with(self)
        ev = lambda i, date, **p: {"id": f"event:{i}", "type": "Event", "name": f"E {i}", "props": {"date": date, **p}}
        add_nodes(home, [ev("past", "2026-03-02"), ev("running", "2026-03-02", end_date="2026-03-04"),
                         ev("ended", "2026-03-01", end_date="2026-03-02"), ev("timed", "2026-03-06T09:30"), ev("bad", "2026-02-30"), ev("word", "soon")]
                        + [ev(f"z{k:02d}", "2026-03-20") for k in range(12)])
        r, d = data(self, home, "--date", "2026-03-03")
        titles = [x["title"] for x in d["dates"]]
        self.assertEqual(titles[:4], ["E running", "Claims & Code 2026", "E timed", "E z00"])   # by date, then title
        self.assertEqual(len(titles), 12)                                                      # capped
        self.assertEqual(d["dates"][0], {"date": "2026-03-03", "title": "E running", "url": URL + "#p0", "end": "2026-03-04"})
        self.assertEqual(d["dates"][2]["date"], "2026-03-06")
        self.assertNotIn("E past", titles)
        self.assertNotIn("E ended", titles)
        warns = json.loads(r.stdout)["warnings"]
        self.assertEqual(sorted(w.split(":")[1] for w in warns if w.startswith("event")), ["bad", "word"])

    def test_window_is_21_days(self):
        home = home_with(self)
        add_nodes(home, [{"id": "event:d20", "type": "Event", "name": "Day 20", "props": {"date": "2026-03-23"}},
                         {"id": "event:d21", "type": "Event", "name": "Day 21", "props": {"date": "2026-03-24"}}])
        _, d = data(self, home, "--date", "2026-03-03")
        self.assertEqual([x["title"] for x in d["dates"]], ["Claims & Code 2026", "Day 20"])

    def test_theses_move_history_order_and_long_short(self):
        home = home_with(self)
        hist = [{"date": f"2026-02-{k + 1:02d}", "probability": round(0.1 + k * 0.02, 2)} for k in range(15)]
        add_nodes(home, [{"id": "thesis:aa", "type": "Thesis", "name": "Aa first by name",
                          "props": {"short": "Aa", "probability": 0.38, "history": hist, "status": "open"}},
                         {"id": "thesis:long", "type": "Thesis", "name": "Long",
                          "props": {"short": "x" * 31, "probability": 0.2, "status": "open"}}])
        r, d = data(self, home, "--date", "2026-03-01", "--week")
        self.assertEqual([t["short"] for t in d["theses"]], ["Aa", "Supervisor requires inventory", "Two insurers report savings"])
        aa = d["theses"][0]
        self.assertEqual((len(aa["history"]), aa["history"][0], aa["history"][-1]), (12, 0.16, 0.38))
        self.assertEqual((aa["p"], aa["move"]), (0.38, 0.02))                     # the last two history points
        self.assertTrue(any(w.startswith("thesis thesis:long") for w in json.loads(r.stdout)["warnings"]))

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

    def test_sun_from_theme_css_reaches_the_widget(self):
        home = home_with(self)
        p = os.path.join(home, "site", "theme.css")
        write(p, read(p).replace("--accent:#2f6b4f;", "--accent:#2f6b4f; --sun:#c25a2a;")
              .replace(':root[data-theme="dark"]{', ':root[data-theme="dark"]{ --sun:#f2b27a;'))
        _, d = data(self, home, "--date", "2026-03-20", "--empty")
        self.assertEqual(d["colors"]["sun"], {"light": "#c25a2a", "dark": "#f2b27a"})

    def test_labels_follow_the_language(self):
        _, d = data(self, home_with(self, lang="de-DE"), "--date", "2026-03-03")
        self.assertEqual((d["lang"], d["labels"]["brief"]), ("de", "Kurz notiert"))
        _, d = data(self, home_with(self, lang="fr"), "--date", "2026-03-03")
        self.assertEqual(d["labels"]["brief"], "In brief")

    def test_sample_matches_the_widget_contract(self):
        here = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "site", "widget")
        d, js = json.loads(read(os.path.join(here, "data.sample.json"))), read(os.path.join(here, "widget.js"))
        for k in ("date", "kind", "title", "lang", "labels", "url", "colors", "audio", "stories", "brief", "dates", "theses"):
            if k != "colors":                                                    # the sample shows the default look
                self.assertIn(k, d)
            self.assertIn("d." + k, js)                                          # every key the tool writes, the widget reads
        self.assertLessEqual(len(json.dumps(d).encode()), 16 * 1024)


if __name__ == "__main__":
    unittest.main()
