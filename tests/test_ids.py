"""Ids through the run (run/issue.md): items, reporter batches, candidates, printed items and checks join in the run's record."""
import hashlib
import json
import os
import unittest

from common import FIXTURES, run, tmp_home
from test_graph import upsert

FIXTURE = os.path.join(FIXTURES, "transcript", "a0000000-0000-4000-8000-000000000001.jsonl")   # reporter: batch A, desk-check: draft
URL = "https://example.com/policy-desk/halcyon-glass-claims"     # archived in the example instance
ITEM = hashlib.sha1(URL.encode()).hexdigest()[:12]
DURING = 1893993000      # 2030-01-07 05:10 UTC, while the fixture's run ran


class Ids(unittest.TestCase):
    def setUp(self):
        self.home = tmp_home(self)
        self.work = os.path.join(os.path.dirname(self.home), "work")

    def refuse(self):
        res = upsert(self, self.home, {"edges": [{"src": "Halcyon Mutual", "rel": "LAUNCHED", "dst": "Tallyfern", "confidence": 0.8,
                                                  "source": "article:halcyon-glass-claims", "quote": "words the article never printed"}]})
        self.assertIn("quote not found", json.dumps(res))

    def test_a_refused_quote_is_recorded_with_its_item(self):
        self.refuse()
        rows = [json.loads(x) for x in open(os.path.join(self.work, "refusals.jsonl"))]
        self.assertEqual([(r["item"], r["source"], r["quote"]) for r in rows],
                         [(ITEM, "article:halcyon-glass-claims", "words the article never printed")])

    def test_the_record_joins_printed_items_checks_and_refusals_to_their_agents(self):
        self.refuse()
        rows = [json.loads(x) | {"at": "2030-01-07T05:10:00Z"} for x in open(os.path.join(self.work, "refusals.jsonl"))]
        open(os.path.join(self.work, "refusals.jsonl"), "w").write("".join(json.dumps(r) + "\n" for r in rows))
        os.utime(os.path.join(self.work, "refusals.jsonl"), (DURING, DURING))
        json.dump({"stories": [{"id": "s1", "from": {"candidate": "c1", "agent": "reporter: batch A"}, "my_read": "x"},
                               {"id": "s2", "from": {"candidate": "c2", "agent": "reporter: batch Z"}},
                               {"headline": "no ids: an older issue"}],
                   "in_brief": [{"id": "b1", "from": {"candidate": "c3", "agent": None}}]},
                  open(os.path.join(self.home, "issues", "2030-01-07.json"), "w"))
        log = os.path.join(self.home, "runs", "2030-01-07-issue.json")
        json.dump({"kind": "issue", "start": "2030-01-07T05:00:00Z",
                   "reporters": [{"agent": "reporter: batch A", "items": [ITEM, "000000000000"]}],
                   "candidates": [{"id": "c1", "items": [ITEM]}, {"id": "c2", "items": []}, {"id": "c3"}],
                   "desk_check": [{"item": "s1", "what": "a"}, {"item": "s1", "what": "b"}, {"item": "b1", "what": "c"}],
                   "rival_read": [{"item": "s1", "what": "d"}]}, open(log, "w"))
        r = run("usage.py", "--transcript", FIXTURE, "--into", log, home=self.home)
        self.assertEqual(r.returncode, 0, r.stderr)
        items = json.load(open(log))["manifest"]["items"]
        self.assertEqual(items["printed"], [
            {"id": "s1", "candidate": "c1", "agent": "reporter: batch A", "agent_id": "r1", "model": "claude-sonnet-5-5",
             "desk_check": 2, "rival_read": 1},
            # an agent the session doesn't hold, and a missing attribution: null, never guessed
            {"id": "s2", "candidate": "c2", "agent": "reporter: batch Z", "agent_id": None, "model": None,
             "desk_check": 0, "rival_read": 0},
            {"id": None, "candidate": None, "agent": None, "agent_id": None, "model": None, "desk_check": None, "rival_read": None},
            {"id": "b1", "candidate": "c3", "agent": None, "agent_id": None, "model": None, "desk_check": 1, "rival_read": 0}])
        self.assertEqual(items["refusals"], [{"item": ITEM, "source": "article:halcyon-glass-claims",
                                              "agent": "reporter: batch A", "printed": "s1"}])

    def test_old_run_logs_with_text_checks_still_join(self):
        json.dump({"stories": [{"id": "s1"}]}, open(os.path.join(self.home, "issues", "2030-01-07.json"), "w"))
        log = os.path.join(self.home, "runs", "2030-01-07-issue.json")
        json.dump({"kind": "issue", "start": "2030-01-07T05:00:00Z", "desk_check": "fixed two things",
                   "candidates": "none"}, open(log, "w"))
        run("usage.py", "--transcript", FIXTURE, "--into", log, home=self.home)
        items = json.load(open(log))["manifest"]["items"]
        self.assertEqual((items["printed"][0]["desk_check"], items["printed"][0]["agent_id"], items["refusals"]), (0, None, []))


if __name__ == "__main__":
    unittest.main()
