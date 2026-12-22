"""tools/evals.py: cases cut from a replayed day, seeded errors, the fixed scorers and the paired statistics.
Everything here is invented: the instance is the fictional example, every sentence and name made up."""
import gzip
import hashlib
import json
import os
import subprocess
import sys
import unittest

from common import ENGINE, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import evals  # noqa: E402

DAY = "2030-01-07"
A = "https://example.com/policy-desk/corvane-glass-renewal"
B = "https://example.org/risk-ledger/corvane-glass-renewal-reprint"      # the same release printed again
RELEASE = ("Corvane Insurance Group renewed its glass cover with Halcyon Mutual on Tuesday, 1 January 2030. The premium "
           "rose 12% to €4.6m, the insurer said. " + " ".join(
               "Corvane said the renewal covers windscreen repairs in every region of Port Aldine and keeps the claims "
               "desk in Northmark, where a team of forty handles glass claims for private and fleet customers." for _ in range(3))
           + ' "We wanted a partner for the long run," said Mara Quell, Corvane\'s claims chief.')
STORY = {"id": "s1", "kicker": "Claims", "headline": "Corvane renews its glass cover", "deck": "Halcyon keeps the account.",
         "body": ["Corvane Insurance Group renewed its glass cover with Halcyon Mutual on Tuesday, 1 January 2030.",
                  "The renewal runs for three years, according to the insurer's release.",
                  'The premium rose 12% to €4.6m. Mara Quell called Halcyon "a partner for the long run" in the release.'],
         "stat": {"num": "12%", "label": "premium rise", "fact": "e:premium"}, "my_read": "The account is safe for now.",
         "sources": ["Policy Desk", "Risk Ledger"]}
BRIEF = {"id": "b1", "kicker": "People", "headline": "Tallyfern opens a Northmark office",
         "text": "Tallyfern opened an office in Northmark with 40 staff, said its founder. It plans a second one."}


def archive(home, url, text):
    h = hashlib.sha1(url.encode()).hexdigest()
    os.makedirs(os.path.join(home, "archive", h[:2]), exist_ok=True)
    with gzip.open(os.path.join(home, "archive", h[:2], h + ".txt.gz"), "wt", encoding="utf-8") as f:
        f.write(text)


class Day(unittest.TestCase):
    """A fictional instance in git with one issue day, replayed into a folder outside it."""

    def setUp(self):
        self.home = tmp_home(self)
        self.up = os.path.dirname(self.home)
        self.git("init", "-q")
        self.commit("before", "2030-01-06T12:00:00Z")
        g = lambda f, objs: open(os.path.join(self.home, "graph", f), "a").write("".join(json.dumps(o) + "\n" for o in objs))
        g("nodes.jsonl", [{"id": "story:corvane-glass", "type": "Story", "name": STORY["headline"], "props": {"date": DAY}},
                          {"id": "article:a", "type": "Article", "name": "Renewal", "props": {"url": A}},
                          {"id": "article:b", "type": "Article", "name": "Renewal again", "props": {"url": B}}])
        g("edges.jsonl", [{"id": "e:c1", "src": "story:corvane-glass", "rel": "CITES", "dst": "article:a"},
                          {"id": "e:c2", "src": "story:corvane-glass", "rel": "CITES", "dst": "article:b"},
                          {"id": "e:ab", "src": "story:corvane-glass", "rel": "ABOUT", "dst": "company:corvane"},
                          {"id": "e:premium", "src": "company:corvane", "rel": "REPORTED", "dst": "company:halcyon-mutual",
                           "quote": "The premium rose 12% to €4.6m", "observed": DAY, "source": "article:a"}])
        archive(self.home, A, RELEASE)
        archive(self.home, B, RELEASE)
        json.dump({"date": DAY, "stories": [STORY], "in_brief": [BRIEF]}, open(os.path.join(self.home, "issues", DAY + ".json"), "w"))
        json.dump({"kind": "issue", "start": DAY + "T05:00:00Z", "desk_check": [{"item": "s1", "what": "the premium figure"}]},
                  open(os.path.join(self.home, "runs", DAY + "-issue.json"), "w"))
        self.commit("issue", DAY + "T05:40:00Z")
        self.out = os.path.join(self.up, "day")
        r = run("replay.py", "prepare", DAY, "--out", self.out, home=self.home)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.env = json.loads(r.stdout)["env"]

    def git(self, *a):
        return subprocess.run(["git", "-C", self.home, *a], capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, msg, at):
        env = {**os.environ, "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at}
        subprocess.run(["git", "-C", self.home, "add", "-A"], check=True)
        subprocess.run(["git", "-C", self.home, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", msg],
                       check=True, env=env)

    def evals(self, *a, ok=True):
        r = run("evals.py", *a, home=self.out, env=self.env)
        if ok:
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        return r

    def lines(self, r):
        return [json.loads(x) for x in r.stdout.splitlines() if x.strip()]

    def test_the_case_is_the_published_draft_item_by_item_with_its_cited_texts(self):
        plain, seeded = self.lines(self.evals("cases", "--seed-errors", "4", "--seed", "3"))
        self.assertEqual((plain["mf.case.id"], plain["mf.day"], plain["draft_from"]), (DAY + ":desk-check", DAY, "published"))
        self.assertEqual([(i["id"], i["kind"], i["sources"]) for i in plain["items"]], [("s1", "story", [A, B]), ("b1", "in_brief", [])])
        self.assertEqual(plain["items"][0]["facts"]["e:premium"]["quote"], "The premium rose 12% to €4.6m")
        self.assertIn("The premium rose 12% to €4.6m", plain["items"][0]["evidence"])     # the dossier's facts on Corvane
        self.assertEqual((plain["expect"], plain["expect_findable"]), ([{"item": "s1", "what": "the premium figure"}], False))
        self.assertIn("[s1]\nClaims\nCorvane renews", plain["draft"])
        self.assertEqual(seeded["mf.case.id"], DAY + ":desk-check:seed3")
        self.assertEqual(sorted(e["kind"] for e in seeded["seeded"]), ["attribution", "date", "number", "unsupported"])
        for e in seeded["seeded"]:
            if e["kind"] != "attribution":
                self.assertIn(e["mark"], seeded["draft"], e)
            self.assertNotEqual(e["before"], e["after"])
        attr = next(e for e in seeded["seeded"] if e["kind"] == "attribution")
        self.assertEqual(seeded["draft"].count("according to the insurer's release") + seeded["draft"].count("said its founder"), 1)
        self.assertIn(attr["mark"], seeded["draft"])          # the passage the attribution left
        again = self.lines(self.evals("cases", "--seed-errors", "4", "--seed", "3"))[1]
        self.assertEqual(again["seeded"], seeded["seeded"])          # the same seed makes the same case
        other = self.lines(self.evals("cases", "--seed-errors", "4", "--seed", "4"))[1]
        self.assertNotEqual(other["draft"], seeded["draft"])

    def test_cases_refuse_outside_a_replay(self):
        r = run("evals.py", "cases", home=self.home)
        self.assertEqual((r.returncode, "not a replay copy" in r.stdout), (1, True))
        self.assertIn("only these roles", self.evals("cases", "--role", "reporter", ok=False).stdout)

    def score(self, cases, *more):
        p = os.path.join(self.up, "cases.jsonl")
        open(p, "w").write("".join(json.dumps(c) + "\n" for c in cases))
        return {(r["mf.case.id"].rsplit(":", 1)[-1], r["mf.item.id"], r["mf.eval.scorer"], r.get("mf.error.id")): r
                for r in self.lines(self.evals("score", p, *more))}

    def test_the_fixed_scorers_ground_each_item_in_its_cited_texts(self):
        plain = self.lines(self.evals("cases"))[0]
        got = self.score([plain])
        v = lambda item, s: got[("desk-check", item, s, None)]["mf.eval.value"]
        self.assertEqual((v("s1", "numbers"), v("s1", "quotes"), v("s1", "dates")), (1, 1, 1))
        self.assertEqual(v("s1", "copies"), 1)          # two outlets, one reprinted release: one origin
        self.assertEqual((v("s1", "lint.weekday"), v("s1", "lint.receipt"), v("b1", "lint.weekday")), (0, 0, 0))
        self.assertNotIn(("desk-check", "b1", "numbers", None), got)     # nothing cited: no grounding to score
        bad = json.loads(json.dumps(plain))
        bad["items"][0]["fields"]["body"][2] = 'The premium rose 15% to €4.6m. Mara Quell called Halcyon "a partner for decades".'
        bad["items"][0]["fields"]["body"][0] = bad["items"][0]["fields"]["body"][0].replace("Tuesday", "Thursday")
        bad["items"][0]["fields"]["stat"]["num"] = "15%"
        got = self.score([bad])
        self.assertEqual(got[("desk-check", "s1", "numbers", None)]["mf.eval.detail"], ["15%", "15%"])    # the body and the stat
        self.assertEqual(got[("desk-check", "s1", "quotes", None)]["mf.eval.value"], 0)
        self.assertEqual(got[("desk-check", "s1", "lint.weekday", None)]["mf.eval.value"], 1)
        self.assertEqual(got[("desk-check", "s1", "lint.receipt", None)]["mf.eval.value"], 1)    # the stat's 15% is in no quote of its fact

    def test_seeded_errors_are_scored_by_the_fixed_checks_and_by_a_role_output(self):
        plain, seeded = self.lines(self.evals("cases", "--seed-errors", "4", "--seed", "3"))
        errs = {e["kind"]: e for e in seeded["seeded"]}
        res = os.path.join(self.up, "results.jsonl")
        num = errs["number"]
        open(res, "w").write(json.dumps({"mf.case.id": seeded["mf.case.id"], "mf.eval.variant": "sonnet", "mf.model.requested": "sonnet",
                                         "mf.eval.at": "2030-01-08T00:00:00Z", "fixes": [
                                             {"item": num["item"], "text": num["after"].strip(), "what": "wrong figure"},
                                             {"item": "b1", "text": "It plans a second one.", "what": "vague"}]}) + "\n")
        got = self.score([plain, seeded], "--results", res)
        det = {k[3]: r for k, r in got.items() if k[2] == "seeded.det"}
        self.assertEqual(len(det), 4)
        caught = {r["mf.error.kind"]: r["mf.eval.value"] for r in det.values()}
        self.assertEqual((caught["unsupported"], caught["attribution"]), (0, 0))      # no fixed check sees these
        if num["item"] == "s1":
            self.assertEqual((caught["number"], det[num["id"]]["mf.eval.detail"]), (1, "numbers"))
        found = {r["mf.error.kind"]: (r["mf.eval.value"], r["mf.eval.variant"]) for k, r in got.items() if k[2] == "seeded.found"}
        self.assertEqual(found, {"number": (1, "sonnet"), "date": (0, "sonnet"), "unsupported": (0, "sonnet"),
                                 "attribution": (0, "sonnet")})
        self.assertEqual(got[("seed3", None, "fixes.other", None)]["mf.eval.value"], 1)

    def test_a_kept_draft_is_one_item_scored_by_line(self):
        open(os.path.join(self.env["MORNING_FOLD_WORK"], "draft.md"), "w").write(
            "# Corvane renews its glass cover\nIt renewed on Monday, 6 January 2030. The premium rose 12% to €4.6m.\n")
        plain, seeded = self.lines(self.evals("cases", "--seed-errors", "2"))
        self.assertEqual((plain["draft_from"], [i["id"] for i in plain["items"]], plain["expect_findable"]),
                         ("kept", ["draft"], True))
        got = self.score([plain])
        self.assertEqual(got[("desk-check", "draft", "lint.weekday", None)]["mf.eval.value"], 1)     # 6 January 2030 is a Sunday
        self.assertEqual(got[("desk-check", "draft", "numbers", None)]["mf.eval.value"], 1)

    def test_the_judge_scores_claims_and_pairs_in_both_orders(self):
        plain = self.lines(self.evals("cases"))[0]
        cid = plain["mf.case.id"]
        j = os.path.join(self.up, "judge.jsonl")
        write(j, [{"mf.case.id": cid, "mf.item.id": "s1", "mf.eval.variant": "base", "mf.eval.at": "2030-01-08T00:00:00Z",
                   "claims": [{"claim": "Corvane renewed with Halcyon", "support": "yes", "cited": [A, B], "supporting": [A]},
                              {"claim": "The premium rose 12%", "support": "partial", "cited": [A], "supporting": [A]},
                              {"claim": "Quell called Halcyon a partner", "support": "no", "cited": [], "supporting": []}]},
                  {"mf.case.id": cid, "mf.item.id": "s1", "mf.eval.variant": "terse", "picks": ["variant", "base"]},
                  {"mf.case.id": "2030-01-09:desk-check", "mf.item.id": "s1", "claims": [{"claim": "x", "support": "no"}]}])
        got = self.score([plain], "--judge", j)
        r = lambda s: got[("desk-check", "s1", s, None)]
        self.assertEqual((r("judge.support")["mf.eval.value"], r("judge.support")["mf.eval.n"]), (0.5, 3))
        self.assertEqual(r("judge.support")["mf.eval.detail"], ["Quell called Halcyon a partner"])
        self.assertAlmostEqual(r("judge.citation_recall")["mf.eval.value"], 1 / 3)
        self.assertAlmostEqual(r("judge.citation_precision")["mf.eval.value"], 2 / 3)     # B supports nothing
        self.assertEqual((r("judge.pairwise")["mf.eval.value"], r("judge.pairwise")["mf.eval.variant"]), (0.5, "terse"))
        self.assertEqual(sum(k[2].startswith("judge.") for k in got), 4)      # the other day's line is that day's

    def test_input_gives_the_role_its_draft_and_never_the_ground_truth(self):
        self.evals("cases", "--seed-errors", "4")
        p = os.path.join(self.up, "cases.jsonl")
        open(p, "w").write(self.evals("cases", "--seed-errors", "4").stdout)
        r = json.loads(self.evals("input", p, "--case", DAY + ":desk-check:seed0").stdout)
        self.assertEqual(sorted(r), ["draft", "items", "mf.case.id", "mf.role"])
        self.assertEqual(r["items"][0]["sources"], [A, B])
        for word in ('"seeded"', '"expect', '"mark"', "premium figure"):
            self.assertNotIn(word, json.dumps(r))


class Labels(unittest.TestCase):
    """The reader's labels from the Story nodes and the page's docs, merged into data/labels.jsonl."""

    def setUp(self):
        self.home = tmp_home(self)
        json.dump({"date": DAY, "stories": [STORY, {**STORY, "id": "s2", "headline": "Northmark fines Brightwater Re", "page": 3}]},
                  open(os.path.join(self.home, "issues", DAY + ".json"), "w"))
        open(os.path.join(self.home, "graph", "nodes.jsonl"), "a").write(json.dumps(
            {"id": "story:corvane-glass", "type": "Story", "name": STORY["headline"],
             "props": {"date": DAY, "reactions": {"more": 1}}}) + "\n")
        self.db = os.path.join(os.path.dirname(self.home), "db")
        for col, doc, data in (("reactions", DAY + ":p3", {"edition": DAY, "page": "p3", "reaction": "off", "outcome": "Checked."}),
                               ("answers", DAY + ":calib-s1", {"edition": DAY, "qid": "calib-s1", "answer": "Yes"}),
                               ("answers", DAY + ":audio-keep", {"edition": DAY, "qid": "audio-keep", "answer": "No"}),
                               ("replies", "r1", {"edition": DAY, "text": "The Brightwater fine was smaller.", "status": "handled"})):
            os.makedirs(os.path.join(self.db, col), exist_ok=True)
            json.dump(data, open(os.path.join(self.db, col, doc + ".json"), "w"))

    def labels(self, *a):
        return json.loads(run("evals.py", "labels", *a, home=self.home, check=True).stdout)

    def test_reactions_answers_and_replies_become_labels_by_item(self):
        r = self.labels()
        self.assertEqual((r["labels"], r["by_kind"], r["verdicts"]), (1, {"reaction": 1}, {}))     # More is taste
        r = self.labels("--db", self.db)
        self.assertEqual(r["by_kind"], {"reaction": 2, "calibration": 1, "reply": 1})
        self.assertEqual(r["verdicts"], {"wrong": 1, "ok": 1})
        rows = [json.loads(x) for x in open(os.path.join(self.home, "data", "labels.jsonl"))]
        by = {(x["kind"], x["mf.item.id"]): x for x in rows}
        self.assertEqual((by[("reaction", "s2")]["correct"], by[("reaction", "s2")]["outcome"]), ("wrong", "Checked."))  # page 3 is s2
        self.assertEqual((by[("calibration", "s1")]["correct"], by[("reaction", "s1")]["value"]), ("ok", "more"))
        reply = by[("reply", None)]
        self.assertIsNone(reply["correct"])
        reply.update({"mf.item.id": "s2", "correct": "wrong"})          # a person reads the reply and fills it in
        open(os.path.join(self.home, "data", "labels.jsonl"), "w").write("".join(json.dumps(x) + "\n" for x in rows))
        self.assertEqual(self.labels("--db", self.db)["verdicts"], {"wrong": 2, "ok": 1})     # kept on the next harvest

    def test_agreement_is_cohens_kappa_and_kills_below_point_six(self):
        d = os.path.dirname(self.home)
        lab = write(os.path.join(d, "l.jsonl"), [{"mf.day": DAY, "mf.item.id": "s%d" % k, "correct": c}
                                                 for k, c in enumerate(["ok", "ok", "wrong", "wrong", "ok"], 1)])
        claims = lambda bad: [{"claim": "c", "support": "yes"}] + ([{"claim": "d", "support": "no"}] if bad else [])
        jl = lambda verdicts: write(os.path.join(d, "j.jsonl"), [{"mf.case.id": DAY + ":desk-check", "mf.item.id": "s%d" % k,
                                                                  "claims": claims(v)} for k, v in enumerate(verdicts, 1)])
        r = evals.agree(jl([False, False, True, True, False]), lab)
        self.assertEqual((r["n"], r["kappa"], r["verdict"].split(";")[0]), (5, 1.0, "pass"))
        self.assertIn("too few labels", r["verdict"])
        # po = 3/5; pe = (3/5)(3/5) + (2/5)(2/5) = 13/25; kappa = (15/25 - 13/25) / (12/25) = 1/6
        r = evals.agree(jl([False, True, True, False, False]), lab)
        self.assertEqual((r["kappa"], r["verdict"].split(";")[0], r["judge/label"]["wrong/ok"]),
                         (round(1 / 6, 4), "kill: fix the scorer before anything is tuned", 1))
        self.assertIsNone(evals.agree(jl([False] * 5), write(os.path.join(d, "o.jsonl"), [
            {"mf.day": DAY, "mf.item.id": "s1", "correct": "ok"}]))["kappa"])


def write(path, rows):
    open(path, "w").write("".join(json.dumps(r) + "\n" for r in rows))
    return path


def rows(values, scorer="numbers", at="2030-02-01T00:00:00Z"):
    """Score records: {(day, item): value}."""
    return [{"mf.case.id": d + ":desk-check", "mf.day": d, "mf.item.id": i, "mf.eval.scorer": scorer, "mf.eval.value": v,
             "mf.eval.at": at} for (d, i), v in values.items()]


class Stats(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.d = tempfile.mkdtemp(prefix="fold-evals-")
        self.addCleanup(__import__("shutil").rmtree, self.d, True)
        keys = [("2030-01-06", "s1"), ("2030-01-06", "s2"), ("2030-01-07", "s1"), ("2030-01-07", "s2")]
        self.base = write(os.path.join(self.d, "a.jsonl"), rows(dict.fromkeys(keys, 1)))
        self.worse = write(os.path.join(self.d, "b.jsonl"), rows({**dict.fromkeys(keys, 1), keys[1]: 0}))
        self.same = write(os.path.join(self.d, "c.jsonl"), rows(dict.fromkeys(keys, 1)))
        self.plan = {"margin": {"*": 0.05}, "critical": [], "at": "2030-01-31T00:00:00Z"}

    def test_paired_clustered_by_day_worst_of_and_non_inferiority(self):
        r = evals.stats(self.base, [self.same, self.worse], aa=self.same, plan=self.plan)
        row = r["scorers"]["numbers"]
        w = row["variants"][self.worse]
        # d = [0, -1, 0, 0], mean -0.25; day sums of d - mean: -0.5 and 0.5; SE = sqrt(2/1 * 0.5) / 4 = 0.25
        self.assertEqual((w["diff"], w["se"], w["lower95"], w["worse_units"], w["days"]), (-0.25, 0.25, -0.66125, 1, 2))
        self.assertEqual(w["ci95"], [-0.74, 0.24])
        self.assertFalse(w["non_inferior"])
        self.assertTrue(row["variants"][self.same]["non_inferior"])
        self.assertEqual((row["worst"], row["aa"]["noise_floor"], row["aa"]["differing_units"]), (self.worse, 0, 0))
        self.assertEqual(r["verdict"], {"accept": False, "failed": [{"variant": self.worse, "scorer": "numbers"}],
                                        "worst": {"variant": self.worse, "scorer": "numbers"}})
        self.assertTrue(evals.stats(self.base, [self.same], plan=self.plan)["verdict"]["accept"])

    def test_a_critical_scorer_fails_on_one_worse_unit_and_counts_point_down(self):
        plan = {**self.plan, "margin": {"*": 0.5}, "critical": ["numbers"]}
        self.assertEqual(evals.stats(self.base, [self.worse], plan={**plan, "critical": []})["verdict"]["accept"], False)
        r = evals.stats(self.base, [self.worse], plan={**plan, "margin": {"*": 1.0}})
        self.assertEqual((r["scorers"]["numbers"]["variants"][self.worse]["critical"], r["verdict"]["accept"]), (True, False))
        self.assertTrue(evals.stats(self.base, [self.worse], plan={**plan, "margin": {"*": 1.0}, "critical": []})["verdict"]["accept"])
        a = write(os.path.join(self.d, "la.jsonl"), rows({("2030-01-06", "s1"): 2, ("2030-01-07", "s1"): 2}, "lint.weekday"))
        b = write(os.path.join(self.d, "lb.jsonl"), rows({("2030-01-06", "s1"): 0, ("2030-01-07", "s1"): 0}, "lint.weekday"))
        self.assertEqual(evals.stats(a, [b])["scorers"]["lint.weekday"]["variants"][b]["diff"], 2)    # fewer findings: better

    def test_the_plan_comes_before_the_runs_and_is_written_once(self):
        with self.assertRaisesRegex(evals.Refused, "older than the plan"):
            evals.stats(self.base, [self.worse], plan={**self.plan, "at": "2030-03-01T00:00:00Z"})
        p = os.path.join(self.d, "plan.json")
        r = run("evals.py", "plan", "--margin", "0.05", "--margin", "lint.weekday=0", "--critical", "seeded.found", "--out", p)
        self.assertEqual(json.load(open(p))["margin"], {"*": 0.05, "lint.weekday": 0.0})
        r = run("evals.py", "plan", "--margin", "0.1", "--out", p)
        self.assertEqual((r.returncode, "written once" in r.stdout), (1, True))

    def test_an_aa_noise_floor_flags_a_margin_inside_it(self):
        r = evals.stats(self.base, [self.same], aa=self.worse, plan=self.plan)
        row = r["scorers"]["numbers"]
        self.assertEqual(row["aa"]["noise_floor"], round(0.25 + 1.96 * 0.25, 6))
        self.assertTrue(row["variants"][self.same]["margin_inside_noise"])

    def test_otlp_attribute_lists_read_like_flat_records(self):
        otlp = [{"attributes": [{"key": k, "value": {"stringValue" if isinstance(v, str) else "intValue": v}}
                                for k, v in x.items()]} for x in rows({("2030-01-06", "s1"): 1, ("2030-01-07", "s1"): 0})]
        p = write(os.path.join(self.d, "o.jsonl"), otlp)
        self.assertEqual(evals.units(p)["numbers"][("2030-01-07:desk-check", "s1", None)], ("2030-01-07", 0))

    def test_sample_size_matches_millers_equation(self):
        self.assertEqual((evals.size()["items"], evals.size()["days"]), (273, 27))
        self.assertEqual(evals.size(icc=0.15)["days"], 53)
        two = evals.size(per_day=8, two_sided=True)
        self.assertEqual((two["items"], two["days"]), (347, 59))


if __name__ == "__main__":
    unittest.main()
