"""tools/usage.py: the run manifest and the trace, one count per message, null for unknowns, never a failed run."""
import gzip
import json
import os
import subprocess
import sys
import unittest

from common import ENGINE, EXAMPLE, FIXTURES, run, tmp_home

SESSION = "a0000000-0000-4000-8000-000000000001"     # tests/fixtures/transcript: an editor, a reporter, a desk check
FIXTURE = os.path.join(FIXTURES, "transcript", SESSION + ".jsonl")


def call(mid, inp, out, read=0, model="model-a"):
    return {"type": "assistant", "version": "9.9.9", "message": {"id": mid, "model": model, "usage": {
        "input_tokens": inp, "cache_read_input_tokens": read, "cache_creation_input_tokens": 0,
        "output_tokens": out, "output_tokens_details": {"thinking_tokens": 1}}}}


def attrs(span):
    return {a["key"]: next(iter(a["value"].values())) for a in span["attributes"]}


def spans(path):
    return json.loads(open(path).read())["resourceSpans"][0]["scopeSpans"][0]["spans"]


class Usage(unittest.TestCase):
    def setUp(self):
        self.home = tmp_home(self)
        self.d = os.path.dirname(self.home)
        self.path = os.path.join(self.d, "session-1.jsonl")

    def write(self, path, lines):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n")

    def full(self):
        p = os.path.join(self.home, "reader.md")
        text = open(p).read()
        open(p, "w").write(text.replace("\n---\n", "\nrun_telemetry: full\n---\n", 1))

    def usage(self, *args, env=None):
        r = run("usage.py", *(args or ("--transcript", self.path)), home=self.home, env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def log(self, name="2030-01-07-issue.json"):
        p = os.path.join(self.home, "runs", name)
        json.dump({"kind": "issue"}, open(p, "w"))
        return p

    def test_the_fixture_run_gives_its_manifest(self):
        m = self.usage("--transcript", FIXTURE)
        self.assertTrue(m["ok"])
        self.assertEqual((m["harness"], m["subagents"]), ({"name": "claude-code", "version": "2.1.999"}, 2))
        self.assertEqual(len(m["engine"]["sha"] or ""), 40)
        # a message on several lines counts once; the harness's own <synthetic> message not at all
        self.assertEqual(m["tokens"], {"input": 395, "output": 206, "cache_read": 12300, "cache_write": 1600,
                                       "reasoning": 15, "input_excludes_cache": True, "messages": 6})
        self.assertEqual(sorted(m["roles"]), ["desk-check", "editor", "reporter"])
        rep, desk = m["roles"]["reporter"], m["roles"]["desk-check"]
        self.assertEqual((rep["requested"], rep["served"], rep["peak_context_tokens"]),
                         (["claude-sonnet-5-5"], ["claude-sonnet-5-5"], 5200))
        # the desk check's transcript gives no cache or reasoning counts: unknown, not 0
        self.assertEqual(desk["tokens"], {"input": 50, "output": 30, "cache_read": None, "cache_write": None,
                                          "reasoning": None})
        self.assertEqual(len(rep["prompt_sha256"][0]), 64)
        self.assertNotIn("Pellwick", json.dumps(m))      # the prompt's hash, never its text
        self.assertEqual(m["compactions"], {"count": 1, "source": "transcript", "pre_tokens": [150000]})
        self.assertEqual(m["failures"], {"tool_errors": {"Bash": 1}, "unfinished_agents": ["desk-check: draft"]})
        # which learned rules each sub-agent got, by the rule's name in its prompt (line breaks and case aside)
        self.assertEqual(m["rules"], {"reporter: batch A": ["rule:vendor-claims-need-a-customer"], "desk-check: draft": []})
        self.assertEqual((m["start"], m["end"]), ("2030-01-07T05:00:00.000Z", "2030-01-07T05:20:00.000Z"))

    def test_base_telemetry_keeps_the_manifest_only(self):
        log = self.log()
        self.usage("--transcript", FIXTURE, "--into", log)
        m = json.load(open(log))["manifest"]
        self.assertEqual((m["ok"], "trace" in m), (True, False))
        self.assertFalse(os.path.exists(os.path.join(self.home, "traces")))

    def test_into_merges_the_manifest_and_writes_one_trace_line_per_run(self):
        self.full()
        log = self.log()
        self.usage("--transcript", FIXTURE, "--into", log)
        self.usage("--transcript", FIXTURE, "--into", log)      # a re-run replaces its line
        got = json.load(open(log))
        self.assertEqual((got["kind"], got["manifest"]["trace"]), ("issue", "traces/2030-01-07-issue.jsonl"))
        tf = os.path.join(self.home, "traces", "2030-01-07-issue.jsonl")
        self.assertEqual(len(open(tf).read().splitlines()), 1)
        root, *subs = spans(tf)
        self.assertEqual((root["name"], len(root["traceId"]), len(root["spanId"])), ("mf.run 2030-01-07-issue", 32, 16))
        self.assertNotIn("parentSpanId", root)
        self.assertEqual({s["parentSpanId"] for s in subs}, {root["spanId"]})
        self.assertEqual(len({s["spanId"] for s in [root, *subs]}), 3)
        r = attrs(next(s for s in subs if attrs(s)["mf.role"] == "reporter"))
        self.assertEqual({k: r[k] for k in ("gen_ai.operation.name", "gen_ai.provider.name", "gen_ai.request.model",
                                            "gen_ai.agent.name", "gen_ai.usage.input_tokens", "mf.model.served",
                                            "mf.usage.cache_read_tokens", "mf.tools", "mf.usage.input_includes_cache")},
                         {"gen_ai.operation.name": "invoke_agent", "gen_ai.provider.name": "anthropic",
                          "gen_ai.request.model": "claude-sonnet-5-5", "gen_ai.agent.name": "reporter",
                          "gen_ai.usage.input_tokens": "300", "mf.model.served": "claude-sonnet-5-5",
                          "mf.usage.cache_read_tokens": "9000", "mf.tools": '{"Bash": 2, "Read": 1}',
                          "mf.usage.input_includes_cache": False})
        self.assertEqual((r["mf.schema"], r["mf.harness.version"], len(r["mf.prompt.sha256"])), ("1", "2.1.999", 64))
        self.assertEqual((r["mf.agent.type"], r["mf.agent.description"]), ("general-purpose", "reporter: batch A"))
        self.assertEqual(sorted(s["name"] for s in subs), ["invoke_agent desk-check", "invoke_agent reporter"])
        d = attrs(next(s for s in subs if attrs(s)["mf.role"] == "desk-check"))
        self.assertNotIn("mf.usage.cache_read_tokens", d)      # unknown: left out, not 0
        self.assertEqual((r["mf.rules"], d["mf.rules"]), ("rule:vendor-claims-need-a-customer", ""))
        self.assertEqual(int(root["endTimeUnixNano"]) - int(root["startTimeUnixNano"]), 20 * 60 * 10 ** 9)
        self.assertNotIn("Pellwick", open(tf).read())

    def test_the_runs_replay_inputs_are_kept_and_yesterdays_left(self):
        work = os.path.join(self.d, "work")
        os.makedirs(work)
        during = 1893993000      # 2030-01-07 05:10 UTC, while the fixture's run ran
        for name in ("items.json", "brief.json", "draft.md"):
            open(os.path.join(work, name), "w").write(f"fictional {name}\n")
            os.utime(os.path.join(work, name), (during, during))
        os.utime(os.path.join(work, "draft.md"), (1e9, 1e9))      # 2001: older than the run, not this run's draft
        log = self.log()
        self.usage("--transcript", FIXTURE, "--into", log)
        kept = json.load(open(log))["manifest"]["inputs"]
        self.assertEqual(sorted(kept), ["runs/2030-01-07-issue-inputs/brief.json.gz", "runs/2030-01-07-issue-inputs/items.json.gz"])
        p = os.path.join(self.home, "runs/2030-01-07-issue-inputs/items.json.gz")
        self.assertEqual(gzip.decompress(open(p, "rb").read()), b"fictional items.json\n")
        self.assertEqual(open(p, "rb").read()[4:8], bytes(4))      # no time stamp in the gzip header: no churn in git

    def test_the_rival_read_is_logged_as_hashes_of_my_read_before_and_after(self):
        work, during = os.path.join(self.d, "work"), 1893993000      # 2030-01-07 05:10 UTC, while the fixture ran
        os.makedirs(work)
        before = os.path.join(work, "my_read_before.txt")
        issue = os.path.join(self.home, "issues", "2030-01-07.json")
        log = self.log()
        rival = lambda: (self.usage("--transcript", FIXTURE, "--into", log), json.load(open(log))["manifest"]["rival"])[1]
        self.assertEqual(rival(), {"before_sha256": None, "after_sha256": None, "changed": None})     # unknown, not "no"
        json.dump({"stories": [{"my_read": "Watch  Pellwick's\nrenewal."}]}, open(issue, "w"))
        open(before, "w").write("Watch Pellwick's renewal.\n")
        os.utime(before, (during, during))
        r = rival()
        self.assertEqual((r["changed"], r["before_sha256"] == r["after_sha256"], len(r["after_sha256"])), (False, True, 64))
        json.dump({"stories": [{"my_read": "Pellwick's renewal may slip; watch the March filing."}]}, open(issue, "w"))
        self.assertTrue(rival()["changed"])
        self.assertIn("runs/2030-01-07-issue-inputs/my_read_before.txt.gz", json.load(open(log))["manifest"]["inputs"])
        os.utime(before, (1e9, 1e9))      # yesterday's file: not this run's My read
        self.assertIsNone(rival()["changed"])
        log2 = self.log("2030-01-07-dreaming.json")
        self.usage("--transcript", FIXTURE, "--into", log2)
        self.assertNotIn("rival", json.load(open(log2))["manifest"])

    def test_an_agent_started_by_an_agent_nests_under_it(self):
        self.write(self.path, [call("m1", 1, 1)])
        sub = os.path.join(self.d, "session-1", "subagents")
        a = call("s1", 2, 2)
        a["message"]["content"] = [{"type": "tool_use", "id": "toolu_inner", "name": "Agent", "input": {}}]
        self.write(os.path.join(sub, "agent-outer.jsonl"), [a])
        self.write(os.path.join(sub, "agent-inner.jsonl"), [call("s2", 3, 3)])
        json.dump({"agentType": "x", "description": "researcher: one", "toolUseId": "toolu_inner"},
                  open(os.path.join(sub, "agent-inner.meta.json"), "w"))
        self.full()
        self.usage("--transcript", self.path, "--into", self.log("2030-01-08-issue.json"))
        by_role = {attrs(s)["mf.role"]: s for s in spans(os.path.join(self.home, "traces", "2030-01-08-issue.jsonl"))}
        self.assertEqual(by_role["researcher"]["parentSpanId"], by_role["agent"]["spanId"])
        self.assertEqual(by_role["agent"]["parentSpanId"], by_role["editor"]["spanId"])

    def test_without_a_graph_the_rules_are_unknown(self):
        open(os.path.join(self.home, "graph", "nodes.jsonl"), "w").write("{broken\n")
        m = self.usage("--transcript", FIXTURE)
        self.assertEqual((m["ok"], m["rules"]), (True, {"reporter: batch A": None, "desk-check: draft": None}))

    def test_a_malformed_line_is_skipped(self):
        self.write(self.path, ['{"type": "assistant", "mess', "[1, 2]", call("msg_1", 4, 4)])
        u = self.usage()
        self.assertEqual((u["ok"], u["tokens"]["input"], u["tokens"]["messages"]), (True, 4, 1))

    def test_a_missing_transcript_reports_and_exits_0(self):
        log = self.log()
        u = self.usage("--transcript", os.path.join(self.d, "nothing.jsonl"), "--into", log)
        self.assertFalse(u["ok"])
        self.assertFalse(json.load(open(log))["manifest"]["ok"])
        self.assertFalse(os.path.exists(os.path.join(self.home, "traces")))

    def test_the_environment_names_the_transcript(self):
        self.write(self.path, [call("msg_1", 6, 1)])
        u = self.usage("--", env={"CLAUDE_TRANSCRIPT_PATH": self.path})
        self.assertEqual(u["tokens"]["input"], 6)

    def test_an_unknown_format_says_so(self):
        self.write(self.path, [{"type": "assistant", "version": "10.0.0", "message": {"id": "m", "tokens": {"in": 3}}}])
        self.assertEqual(self.usage(), {"ok": False, "reason": "unknown transcript format", "claude_code_version": "10.0.0"})

    def test_the_hook_records_compactions_of_this_session_only(self):
        self.write(self.path, [call("msg_1", 1, 1)])
        work = os.path.join(self.d, "work")
        for sid in ("session-1", "session-1", "session-other"):
            r = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "usage.py"), "--compacted"],
                               input=json.dumps({"session_id": sid, "trigger": "manual"}), capture_output=True,
                               text=True, env={**os.environ, "MORNING_FOLD_HOME": self.home, "MORNING_FOLD_WORK": work})
            self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(open(os.path.join(work, ".gitignore")).read(), "*\n")
        self.assertEqual(self.usage()["compactions"], {"count": 2, "source": "hook", "pre_tokens": []})

    def test_a_missing_run_log_is_not_created(self):
        missing = os.path.join(self.home, "runs", "none.json")
        self.assertFalse(self.usage("--transcript", FIXTURE, "--into", missing)["ok"])
        self.assertFalse(os.path.exists(missing))

    def test_the_example_instance_is_left_alone(self):
        self.assertFalse(os.path.exists(os.path.join(EXAMPLE, "traces")))


if __name__ == "__main__":
    unittest.main()
