"""tools/drift.py: the CUSUM tripwire on run manifests, its false-alarm rate and its attribution. Every number is
synthetic and seeded; versions and model names are made up."""
import json
import math
import os
import random
import statistics
import sys
import unittest

from common import ENGINE, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import drift  # noqa: E402


def manifest(out, engine="v9.1.0", model="model-a", alarms=0, ok=True):
    """A run whose only charted value is the editor's output tokens (log scale), with compactions and errors constant."""
    if not ok:
        return {"ok": False, "reason": "unknown transcript format", "claude_code_version": "9.9.9"}
    return {"ok": True, "engine": {"version": engine}, "harness": {"version": "9.9.9"},
            "roles": {"editor": {"agents": 1, "served": [model], "prompt_sha256": ["p" * 64],
                                 "tokens": {"output": int(round(math.expm1(out)))}}},
            "compactions": {"count": 0}, "failures": {"tool_errors": {}}, "alarms": [{"alarm": "canary"}] * alarms}


def days(n, start=0):
    return ["2031-%02d-%02d" % (1 + (i // 28), 1 + i % 28) for i in range(start, start + n)]


def stream(values, **kw):
    return [(d, "issue", {"manifest": manifest(v, **kw)}) for d, v in zip(days(len(values)), values)]


class Simulation(unittest.TestCase):
    """The round-2 simulation, through the shipped check: 20-run baseline, then 100 in-control runs."""

    def first_alarm(self, rng, shift, horizon=100):
        vals = [8 + 0.3 * rng.gauss(0, 1) for _ in range(drift.BASELINE)] + \
               [8 + 0.3 * (rng.gauss(0, 1) + shift) for _ in range(horizon)]
        hits = [a for a in drift.check(stream(vals))["alarms"] if (a["role"], a["feature"]) == ("editor", "tokens_out")]
        return days(len(vals)).index(hits[0]["date"]) - drift.BASELINE + 1 if hits else None

    def test_about_four_percent_false_alarms_per_hundred_runs(self):
        rng = random.Random(20261222)
        reps = 600
        rate = sum(self.first_alarm(rng, 0) is not None for _ in range(reps)) / reps
        self.assertTrue(0.015 <= rate <= 0.075, rate)          # ~0.04; k=0.5, h=5 gives ~0.46 here

    def test_a_two_sd_shift_is_caught_in_about_six_runs(self):
        rng = random.Random(7)
        found = [self.first_alarm(rng, 2.0) for _ in range(200)]
        self.assertTrue(all(found), "every 2 sd shift is caught within 100 runs")
        self.assertIn(statistics.median(found), (5, 5.5, 6, 6.5, 7))

    def test_the_constant_features_never_alarm_in_control(self):
        r = drift.check(stream([8.0] * 60))
        self.assertEqual((r["alarms"], r["charts"]), ([], 4))      # tokens_out, compactions, tool_errors, alarms


class Attribution(unittest.TestCase):
    def runs(self, change):
        rng = random.Random(3)
        base = [8 + 0.3 * rng.gauss(0, 1) for _ in range(30)]
        after = [8 + 0.3 * (rng.gauss(0, 1) + 2.5) for _ in range(30)]
        out = stream(base + after)
        if change:
            for d, _, log in out[30:]:
                log["manifest"]["engine"]["version"] = "v9.2.0"
        return out

    def test_a_shift_with_an_engine_release_names_the_release(self):
        r = drift.check(self.runs(True))
        self.assertEqual([(c["date"], c["role"], c["dims"]) for c in r["changes"]],
                         [(days(1, 30)[0], role, {"engine": ["v9.1.0", "v9.2.0"]}) for role in ("editor", "run")])
        up = [a for a in r["alarms"] if a["feature"] == "tokens_out"]
        self.assertTrue(up and all(a["direction"] == "up" and a["attributed"] == ["engine"] for a in up), up)
        self.assertEqual(up[0]["changed"], {"engine": ["v9.1.0", "v9.2.0"]})
        self.assertLessEqual(days(60).index(up[0]["date"]) - 30, 6)
        # the release's own 20 runs become the new baseline: the shift is the new normal, no alarm after it
        self.assertTrue(all(days(60).index(a["date"]) < 50 for a in up), up)

    def test_the_same_shift_without_a_change_is_input(self):
        r = drift.check(self.runs(False))
        up = [a for a in r["alarms"] if a["feature"] == "tokens_out"]
        self.assertTrue(up and all(a["attributed"] == "input" and "changed" not in a for a in up), up)
        self.assertEqual(r["changes"], [])
        self.assertGreater(days(60).index(up[-1]["date"]), 50)      # no rebaseline without a manifest change

    def test_a_new_stream_warms_up_and_a_failed_manifest_is_skipped(self):
        runs = stream([8.0] * 12) + [("2031-02-01", "issue", {"manifest": manifest(0, ok=False)}), ("2031-02-02", "issue", {})]
        r = drift.check(runs)
        self.assertEqual((r["runs"], r["manifests"], r["charts"], r["alarms"]), (14, 12, 0, []))
        self.assertIn({"kind": "issue", "role": "editor", "runs": 12, "of": 20, "charting": False}, r["warming"])

    def test_features_of_a_full_manifest(self):
        m = {"ok": True, "roles": {"reporter": {"agents": 2, "tokens": {"input": 10, "cache_read": 90, "cache_write": 0, "output": 40},
                                                "tools": {"Bash": 3, "Read": 1}},
                                   "desk-check": {"agents": 1, "tokens": {}, "tools": {}}},
             "items": {"printed": [{"desk_check": 2, "rival_read": 0}, {"desk_check": 0, "rival_read": 1}],
                       "refusals": [{"item": "x"}] * 3},
             "compactions": {"count": 1}, "failures": {"tool_errors": {"Bash": 2}}, "alarms": []}
        f = drift.features(m)
        self.assertEqual(f["reporter"], {"tokens_in": math.log1p(50), "tokens_out": math.log1p(20), "tool:Bash": 0.75,
                                         "tool:Read": 0.25, "refusals": math.log1p(3)})
        self.assertEqual(f["desk-check"], {"fixes_per_item": 1.0})
        self.assertNotIn("rival-read", f)          # no rival read ran: no chart for it
        self.assertEqual(f["run"], {"compactions": math.log1p(1), "tool_errors": math.log1p(2), "alarms": 0.0})
        self.assertEqual(drift.value({"tool:Bash": 1.0}, "tool:Read"), 0.0)       # a tool not called is a share of 0
        self.assertIsNone(drift.value({"tokens_out": 1.0}, "tool:Read"))


class Cli(unittest.TestCase):
    def test_check_reads_the_run_logs(self):
        home = tmp_home(self)
        for d, kind, log in stream([8.0] * 21):
            with open(os.path.join(home, "runs", "%s-%s.json" % (d, kind)), "w") as f:
                json.dump(log, f)
        r = json.loads(run("drift.py", "check", "--since", "2031-01-02", home=home, check=True).stdout)
        self.assertEqual((r["ok"], r["manifests"], r["charts"], r["alarms"]), (True, 21, 4, []))
