"""graph.py: the watch list, the name-search record, the questions ledger and reactions in brief."""
import datetime
import json
import os
import unittest

from common import run, run_json, tmp_home


def add_nodes(home, nodes, edges=()):
    with open(os.path.join(home, "graph", "nodes.jsonl"), "a", encoding="utf-8") as f:
        for n in nodes:
            f.write(json.dumps(n) + "\n")
    with open(os.path.join(home, "graph", "edges.jsonl"), "a", encoding="utf-8") as f:
        for e in edges:
            f.write(json.dumps(e) + "\n")


class Graph(unittest.TestCase):
    def test_watchlist_lists_the_five_watched_names(self):
        rows = run_json("graph.py", "watchlist", home=tmp_home(self))
        self.assertEqual([r["name"] for r in rows], ["Halcyon Mutual", "Corvane Insurance Group", "Brightwater Re",
                                                     "Northmark Insurance Authority", "Claimwise"])
        nia = rows[3]
        self.assertEqual(nia["query"], '"Northmark Insurance Authority" OR "NIA"')
        self.assertIsNone(rows[2]["id"])                                  # not in the graph yet, still searched

    def test_searched_sets_props(self):
        home = tmp_home(self)
        run_json("graph.py", "searched", "Halcyon Mutual", "--date", "2026-03-02", "--hits", "3", home=home)
        row = run_json("graph.py", "watchlist", home=home)[0]
        self.assertEqual((row["name_searched"], row["name_search_hits"]), ("2026-03-02", 3))
        self.assertIn("error", run_json("graph.py", "searched", "Brightwater Re", home=home))
        self.assertIn("error", run_json("graph.py", "searched", "Claimwise", "--hits", "many", home=home))
        self.assertIn("error", run_json("graph.py", "searched", "Claimwise", "--date", home=home))

    def test_brief_questions_answers_reactions(self):
        home = tmp_home(self)
        today = datetime.date.today()
        d = lambda k: (today - datetime.timedelta(days=k)).isoformat()
        q = lambda i, **p: {"id": f"question:{i}", "type": "Question", "name": f"Question {i}?", "props": {"qid": i, **p}}
        add_nodes(home, [
            q("once", asked=[d(1)], status="open"),
            q("twice", asked=[d(8), d(1)], status="open"),
            q("weekly", asked=[d(15), d(8), d(1)], status="open", repeat="weekly"),
            q("weekly-due", asked=[d(14), d(7)], status="open", repeat="weekly"),
            q("weekly-bad", asked=[None], status="open", repeat="weekly"),           # a malformed node can't crash brief
            q("done", asked=[d(3)], status="answered", answer="Yes", answered_on=d(2), acted="audio stays on"),
            q("old", asked=[d(90)], status="answered", answer="No", answered_on=d(80)),
            {"id": "story:s1", "type": "Story", "name": "S1", "props": {"date": d(2), "kicker": "People moves", "reactions": {"more": 1}}},
            {"id": "story:s0", "type": "Story", "name": "S0", "props": {"date": d(40), "kicker": "People moves", "reactions": {"less": 1}}},
        ], [{"id": "e:t1", "src": "story:s1", "rel": "ABOUT", "dst": "company:claimwise"}])
        b = run_json("graph.py", "brief", home=home)
        self.assertEqual({x["qid"]: x["status"] for x in b["open_questions"]},
                         {"once": "open", "twice": "unanswered", "weekly": "open", "weekly-due": "open", "weekly-bad": "open"})
        self.assertEqual({x["qid"]: x.get("due") for x in b["open_questions"]},
                         {"once": None, "twice": None, "weekly": False, "weekly-due": True, "weekly-bad": True})
        self.assertEqual([(a["qid"], a["acted"]) for a in b["recent_answers"]], [("done", "audio stays on")])
        self.assertEqual(b["reactions_30d"], {"by_kicker": {"People moves": {"more": 1}}, "by_entity": {"Claimwise": {"more": 1}}})


if __name__ == "__main__":
    unittest.main()
