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

    def first_alarm(self, rng, shift, horizon=100, release_every=0):
        vals = [8 + 0.3 * rng.gauss(0, 1) for _ in range(drift.BASELINE)] + \
               [8 + 0.3 * (rng.gauss(0, 1) + shift) for _ in range(horizon)]
        runs = stream(vals)
        for i, (_, _, log) in enumerate(runs):      # a new engine every few runs, as a paper on release candidates has
            if release_every:
                log["manifest"]["engine"]["version"] = "v9.%d.0" % (i // release_every)
        hits = [a for a in drift.check(runs)["alarms"] if (a["role"], a["feature"]) == ("editor", "tokens_out")]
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

    def test_releases_every_three_runs_neither_stop_the_charts_nor_raise_false_alarms(self):
        rng = random.Random(11)
        reps = 600
        rate = sum(self.first_alarm(rng, 0, release_every=3) is not None for _ in range(reps)) / reps
        self.assertTrue(0.015 <= rate <= 0.075, rate)
        found = [self.first_alarm(rng, 2.0, release_every=3) for _ in range(100)]
        self.assertTrue(all(found))

    def test_a_count_too_rare_for_its_baseline_is_not_charted_and_a_charted_one_stays_near_four_percent(self):
        def rate(lam, reps, seed):
            rng, fired, charted = random.Random(seed), 0, 0
            for _ in range(reps):
                runs = []
                for d in days(120):
                    m = manifest(8.0)
                    m["roles"]["desk-check"] = {"agents": 1, "served": ["model-d"], "tokens": {}}
                    fixes = sum(rng.random() < lam / 8 for _ in range(8))      # 8 printed items, lam fixes a run
                    m["items"] = {"printed": [{"desk_check": int(k < fixes)} for k in range(8)]}
                    runs.append((d, "issue", {"manifest": m}))
                r = drift.check(runs)
                charted += r["charts"] == 2           # the editor's tokens_out, the desk check's fixes_per_item
                fired += any(a["feature"] == "fixes_per_item" for a in r["alarms"])
            return charted / reps, fired / reps
        self.assertLess(rate(0.2, 100, 1)[0], 0.1)       # ~4 fixes in 20 runs: mostly not charted, so no alarm
        for lam in (1.0, 1.5):           # without the event minimum and the Poisson floor: 8-13% at these rates
            charted, fired = rate(lam, 250, 2)
            self.assertGreater(charted, 0.95)
            self.assertLessEqual(fired, 0.05, (lam, fired))

    def test_the_constant_features_never_alarm_in_control(self):
        r = drift.check(stream([8.0] * 60))
        self.assertEqual((r["alarms"], r["charts"]), ([], 1))      # tokens_out; counts without events are not charted


class Attribution(unittest.TestCase):
    def runs(self, change):
        rng = random.Random(3)
        base = [8 + 0.3 * rng.gauss(0, 1) for _ in range(30)]
        after = [8 + 0.3 * (rng.gauss(0, 1) + 2.5) for _ in range(40)]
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
        self.assertTrue(up and up[0]["direction"] == "up" and up[0]["attributed"] == ["engine"], up)
        self.assertEqual((up[0]["changed"], up[0]["persisted"]), ({"engine": ["v9.1.0", "v9.2.0"]}, True))
        first = days(70).index(up[0]["date"])
        self.assertLessEqual(first - 30, 6)
        # the alarm starts a new baseline at that run: once 20 runs are in, the shift is the new normal, no alarm after it
        self.assertTrue(all(days(70).index(a["date"]) < first + 20 for a in up), up)
        self.assertTrue(all(a["attributed"] == "input" for a in up[1:] if days(70).index(a["date"]) - 30 >= drift.WINDOW))

    def test_a_one_run_spike_does_not_persist(self):
        vals = [8.0 + 0.01 * (i % 3) for i in range(25)]
        vals[22] = 12.0
        a = [x for x in drift.check(stream(vals))["alarms"] if x["feature"] == "tokens_out"]
        self.assertEqual([(x["date"], x["persisted"]) for x in a], [(days(25)[22], False)])

    def test_the_same_shift_without_a_change_is_input(self):
        r = drift.check(self.runs(False))
        up = [a for a in r["alarms"] if a["feature"] == "tokens_out"]
        self.assertTrue(up and all(a["attributed"] == "input" and "changed" not in a for a in up), up)
        self.assertEqual(r["changes"], [])
        self.assertGreater(days(70).index(up[-1]["date"]), 55)      # no rebaseline without a manifest change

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
                                         "tool:Read": 0.25, "refusals": math.log1p(3), "n:refusals": 3})
        self.assertEqual(f["desk-check"], {"fixes_per_item": 1.0, "n:fixes_per_item": 2})
        self.assertNotIn("rival-read", f)          # no rival read ran: no chart for it
        self.assertEqual(f["run"], {"compactions": math.log1p(1), "tool_errors": math.log1p(2), "alarms": 0.0,
                                    "n:compactions": 1, "n:tool_errors": 2, "n:alarms": 0})
        self.assertEqual(drift.value({"tool:Bash": 1.0}, "tool:Read"), 0.0)       # a tool not called is a share of 0
        self.assertIsNone(drift.value({"tokens_out": 1.0}, "tool:Read"))


class Cli(unittest.TestCase):
    def test_check_reads_the_run_logs(self):
        home = tmp_home(self)
        for d, kind, log in stream([8.0] * 21):
            with open(os.path.join(home, "runs", "%s-%s.json" % (d, kind)), "w") as f:
                json.dump(log, f)
        r = json.loads(run("drift.py", "check", "--since", "2031-01-02", home=home, check=True).stdout)
        self.assertEqual((r["ok"], r["manifests"], r["charts"], r["alarms"]), (True, 21, 1, []))


class Week(unittest.TestCase):
    """The dreaming run's evaluation block: silent on a quiet week, a letter line only when the reader should act."""
    DATE = "2031-03-08"

    def setUp(self):
        self.home = tmp_home(self)
        os.remove(os.path.join(self.home, "runs", "2026-03-03-issue.json"))

    def put(self, date, log, kind="issue"):
        with open(os.path.join(self.home, "runs", "%s-%s.json" % (date, kind)), "w") as f:
            json.dump(log, f)

    def runs(self, n, end, out=8.0, engine="v9.1.0", reporter="model-r", noise=0.0, seed=1):
        rng = random.Random(seed)
        for i in range(n):
            d = drift.day(end, i - n + 1)
            m = manifest(out + noise * rng.gauss(0, 1), engine=engine)
            m["roles"]["reporter"] = {"agents": 4, "served": [reporter], "tokens": {"input": 400, "output": 4000}}
            m["tokens"] = {k: sum((r["tokens"].get(k) or 0) for r in m["roles"].values()) for k in ("input", "output")}
            self.put(d, {"kind": "issue", "manifest": m})

    def week(self, *a):
        return json.loads(run("drift.py", "week", "--date", self.DATE, *a, home=self.home, check=True).stdout)

    def test_a_quiet_week_says_nothing(self):
        self.runs(35, self.DATE, noise=0.05)
        self.put(self.DATE, {"kind": "dreaming"}, "dreaming")
        e = self.week()["evaluation"]
        self.assertEqual((e["letter"], e["relay"], e["runs"], e["manifests"]), ([], [], 7, 7))
        self.assertEqual((e["cost"]["jump"], e["drift"]), (None, {"skipped": "run_telemetry is not full"}))
        self.assertEqual(set(e["cost"]["roles"]), {"editor", "reporter"})

    def test_a_cost_jump_names_its_cause_and_the_week_names_what_the_reader_should_know(self):
        self.runs(28, drift.day(self.DATE, -7))
        self.runs(7, self.DATE, reporter="model-big")
        for d in (drift.day(self.DATE, -1), drift.day(self.DATE, -2)):          # the reporters cost three times as much
            log = json.load(open(os.path.join(self.home, "runs", d + "-issue.json")))
            log["manifest"]["roles"]["reporter"]["tokens"]["output"] = 40000
            log["manifest"]["tokens"]["output"] += 36000
            log["manifest"]["alarms"] = [{"alarm": "canary", "where": {"issues/x.json": [1]}}] if d.endswith("7") else []
            log["addressed_to_ai"] = ["i-3f2a"]
            self.put(d, log)
        self.put(drift.day(self.DATE, -3), {"kind": "issue", "manifest": {
            "ok": False, "reason": "FileNotFoundError: no transcript in /home/pat/.claude/projects/-home-pat-fold",
            "claude_code_version": "9.9.9"}})
        e = self.week()["evaluation"]
        what = {x["what"]: x for x in e["letter"]}
        self.assertEqual(sorted(what), ["addressed_to_ai", "canary", "cost"])
        self.assertEqual((what["cost"]["role"], what["cost"]["cause"]), ("reporter", {"model": [["model-r"], ["model-big"]]}))
        self.assertGreaterEqual(what["cost"]["ratio"], drift.JUMP)
        self.assertEqual((what["canary"]["runs"], what["addressed_to_ai"]["items"]), (["2031-03-07"], 2))
        self.assertEqual(len(e["relay"]), 1)
        note = json.dumps(e["relay"])
        self.assertIn("transcript adapter failed in 1 of 7 runs", note)
        self.assertIn("no transcript", note)
        self.assertNotIn("pat", note)                     # the reason's path never leaves
        for d in range(8):         # a week-ahead run costing far more is no jump: issue runs against issue runs
            m = manifest(8.0)
            m["tokens"] = {"output": 10 ** 7}
            self.put(drift.day(self.DATE, -d - 8), {"kind": "week-ahead", "manifest": m}, "week-ahead")
        self.assertGreaterEqual(self.week()["evaluation"]["cost"]["jump"]["ratio"], drift.JUMP)

    def test_drift_with_an_engine_release_goes_to_the_relay_and_only_with_full_telemetry(self):
        self.runs(30, drift.day(self.DATE, -7), noise=0.1, seed=4)
        self.runs(7, self.DATE, out=9.0, engine="v9.2.0", noise=0.1, seed=5)
        self.assertEqual(self.week()["evaluation"]["relay"], [])
        p = os.path.join(self.home, "reader.md")
        text = open(p).read()
        with open(p, "w") as f:
            f.write(text.replace("\n---\n", "\nrun_telemetry: full\n---\n", 1))
        e = self.week()["evaluation"]
        self.assertEqual([r["title"] for r in e["relay"]], ["Drift in the editor's tokens_out (up) starting with engine v9.2.0"])
        self.assertIn("baseline of 20 runs (2031-01-31 to 2031-02-19); the engine changed from v9.1.0 to v9.2.0", e["relay"][0]["body"])
        for d in range(30):        # a role outside RUN.md's is never named outside
            p = os.path.join(self.home, "runs", drift.day(self.DATE, -d) + "-issue.json")
            log = json.load(open(p))
            log["manifest"]["roles"]["pat-helper"] = log["manifest"]["roles"].pop("editor")
            with open(p, "w") as f:
                json.dump(log, f)
        titles = [r["title"] for r in self.week()["evaluation"]["relay"]]
        self.assertEqual(titles, ["Drift in the other's tokens_out (up) starting with engine v9.2.0"])
        self.assertEqual(e["drift"]["changes"][0]["dims"], {"engine": ["v9.1.0", "v9.2.0"]})

    def test_calibration_nobody_answers_and_a_tier_suggestion_reach_the_letter(self):
        for i in range(10):
            with open(os.path.join(self.home, "issues", drift.day(self.DATE, -i - 1) + ".json"), "w") as f:
                json.dump({"letter": {"questions": [{"qid": "calib-s%d" % (i % 3 + 1), "text": "Was this right?"}]}}, f)
        with open(os.path.join(self.home, "data", "tier_suggestion.json"), "w") as f:
            json.dump({"role": "reporter", "model": "haiku", "plan_sha256": "0" * 64}, f)
        e = self.week()["evaluation"]
        self.assertEqual(e["calibration"], {"asked": 10, "answered": 0})
        self.assertEqual({x["what"] for x in e["letter"]}, {"calibration-keep", "tier"})
        self.assertIn({"what": "tier", "role": "reporter", "model": "haiku", "qid": "tier-reporter-haiku"}, e["letter"])
        with open(os.path.join(self.home, "data", "labels.jsonl"), "w") as f:
            f.write(json.dumps({"kind": "calibration", "mf.day": drift.day(self.DATE, -2), "mf.item.id": "s1", "correct": "ok"}) + "\n")
        e = self.week()["evaluation"]
        self.assertEqual((e["calibration"]["answered"], e["labels"]), (1, {"labels": 1, "verdicts": {"ok": 1}}))
        self.assertNotIn("calibration-keep", {x["what"] for x in e["letter"]})

    def test_into_writes_the_block_into_the_dreaming_log_only_when_it_exists(self):
        p = os.path.join(self.home, "runs", self.DATE + "-dreaming.json")
        r = self.week("--into", p)
        self.assertEqual((r["ok"], os.path.exists(p)), (False, False))
        self.put(self.DATE, {"kind": "dreaming", "start": "x"}, "dreaming")
        self.week("--into", p)
        d = json.load(open(p))
        self.assertEqual((d["start"], d["evaluation"]["week"]), ("x", ["2031-03-02", self.DATE]))
