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


def bash(mid, *commands):
    """An assistant line with a Bash call for each command (its input as given when it is no text)."""
    c = call(mid, 1, 1)
    c["message"]["content"] = [{"type": "tool_use", "id": f"{mid}-{k}", "name": "Bash", "input": {"command": x} if isinstance(x, str) else x}
                               for k, x in enumerate(commands)]
    return c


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
        json.dump({"kind": "issue", "start": "2030-01-07T05:00:00Z"}, open(p, "w"))
        return p

    def test_the_fixture_run_gives_its_manifest(self):
        m = self.usage("--transcript", FIXTURE)
        self.assertTrue(m["ok"])
        self.assertEqual((m["harness"], m["subagents"]), ({"name": "claude-code", "version": "2.1.999"}, 2))
        self.assertIn(len(m["engine"]["sha"] or ""), (0, 40))      # null when the engine is not a git checkout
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
        self.assertEqual({r: v["tools"] for r, v in m["roles"].items()},       # tool calls per role, for drift.py
                         {"editor": {"Agent": 2, "Bash": 1}, "desk-check": {}, "reporter": {"Bash": 2, "Read": 1}})
        self.assertEqual(len(rep["prompt_sha256"][0]), 64)
        self.assertNotIn("Pellwick", json.dumps(m))      # the prompt's hash, never its text
        self.assertEqual(m["compactions"], {"count": 1, "source": "transcript", "pre_tokens": [150000]})
        self.assertEqual(m["failures"], {"tool_errors": {"Bash": 1}, "unfinished_agents": ["desk-check: draft"],
                                         "finish_unknown": []})
        self.assertEqual((m["transcript_source"], "session_started_before_run" in m), ("arg", False))
        # which learned rules each sub-agent got, by the rule's name in its prompt (line breaks and case aside)
        self.assertEqual(m["rules"], {"r1": {"description": "reporter: batch A", "rules": ["rule:vendor-claims-need-a-customer"]},
                                      "d1": {"description": "desk-check: draft", "rules": []}})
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
        for name in ("items.json", "brief.json", "draft.md", "draft-2.md"):
            open(os.path.join(work, name), "w").write(f"fictional {name}\n")
            os.utime(os.path.join(work, name), (during, during))
        os.utime(os.path.join(work, "draft.md"), (1e9, 1e9))      # 2001: older than the run, not this run's draft
        log = self.log()
        self.usage("--transcript", FIXTURE, "--into", log)
        kept = json.load(open(log))["manifest"]["inputs"]
        self.assertEqual(sorted(kept), [f"runs/2030-01-07-issue-inputs/{n}.gz" for n in ("brief.json", "draft-2.md", "items.json")])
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

    def test_the_issues_fixed_checks_are_logged_by_item(self):
        issue, log = os.path.join(self.home, "issues", "2030-01-07.json"), self.log()
        json.dump({"stories": [{"id": "s1", "headline": "Halcyon settles 38% of glass claims",
                                "stat": {"num": "38%", "label": "of glass claims", "fact": "e:ba6ab58b1e7af40a"}},
                               {"id": "s2", "headline": "Corvane hires", "stat": {"num": "4.2m", "label": "contracts"}}],
                   "in_brief": [{"id": "b1", "text": "Corvane reports on Wednesday, 8 January 2030."}]}, open(issue, "w"))
        self.usage("--transcript", FIXTURE, "--into", log)
        c = json.load(open(log))["manifest"]["checks"]
        self.assertEqual([(f["check"], f["item"], f["severity"]) for f in c["findings"]],
                         [("receipt", "s2", "warning"), ("weekday", "b1", "error")])
        self.assertEqual((c["counts"], c["errors"]), ({"receipt": 1, "weekday": 1}, 1))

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
        self.assertEqual((m["ok"], [r["rules"] for r in m["rules"].values()]), (True, [None, None]))

    def commands(self, *shell):
        self.write(self.path, [bash("m1", *shell)])
        m = self.usage()
        self.assertTrue(m["ok"], m)
        return m["commands"]["editor"]

    def test_the_engines_tools_are_counted_per_role_with_their_sub_command(self):
        g = "python3 engine/tools/graph.py "
        self.write(self.path, [
            bash("m1", f"{g}seed && mkdir -p .work && {g}brief --out .work/brief.json | tail -3", f"{g}brief --page 2 2>&1"),
            bash("m2", f"for u in a b; do\n  python3 engine/tools/fetch.py article $u > o.txt; done  # don't {g}audit\n"
                       "cd engine; timeout 600 python3 tools/usage.py --into runs/x.json \\\n  ; bash tools/session_start.sh")])
        sub = os.path.join(self.d, "session-1", "subagents")
        self.write(os.path.join(sub, "agent-r.jsonl"), [bash("s1", f"FOLD_ROLE=reporter {g}upsert a.json", f"{g}--as reporter upsert b.json")])
        json.dump({"agentType": "t", "description": "reporter: batch 1"}, open(os.path.join(sub, "agent-r.meta.json"), "w"))
        self.assertEqual(self.usage()["commands"], {
            "editor": {"fetch.py article": 1, "graph.py brief": 2, "graph.py seed": 1, "session_start.sh": 1, "usage.py": 1},
            "reporter": {"graph.py upsert": 2}})

    def test_every_tools_own_sub_commands_are_known(self):
        ran = ["backfill.py status", "drift.py week", "evals.py gate", "fetch.py hand-in", "graph.py dossier", "instance.py sync",
               "passages.py index", "replay.py prepare", "site.py template", "speak.py synth", "widget.py data"]
        self.assertEqual(self.commands(*(f"python3 engine/tools/{c} x" for c in ran)), dict.fromkeys(ran, 1))

    def test_only_a_tool_that_runs_counts(self):
        g = "python3 engine/tools/graph.py audit"
        self.assertEqual(self.commands(
            f'echo "{g}"; echo \'{g}\'', f'git commit -m "one\n{g}\n"', f"cat > a.md <<'EOF'\n{g}\n\"it's\nEOF\ncat <<A <<-B\n{g}\nA\n{g}\n\tB\n",
            f'git commit -m "$(cat <<\'EOF\'\nsay "\n{g}\n" now\nEOF\n)"', "grep -n brief engine/tools/graph.py", "python3 - engine/tools/graph.py",
            "python3 elsewhere/graph.py audit", "python3 engine/tools/harrow.py audit", f"# {g}"), {})

    def test_no_argument_path_address_or_text_reaches_the_record(self):
        self.full()
        log, g = self.log(), "python3 engine/tools/graph.py"
        secrets = ("quillmark-merger", "private/harrow", "tarrow.example.com", "heredoc-pellwick", "subword")
        self.write(self.path, [{**bash("m1", f'{g} search "quillmark-merger"', f"{g} subword", f"{g} quillmark-merger brief",
                                      "python3 private/harrow/engine/tools/graph.py stats --k private/harrow",
                                      "python3 engine/tools/fetch.py article https://tarrow.example.com/a?q=quillmark-merger",
                                      f"{g} upsert - <<'EOF'\nheredoc-pellwick\nEOF"), "timestamp": "2030-01-07T05:10:00Z"}])
        self.usage("--transcript", self.path, "--into", log)
        kept = open(log).read() + open(os.path.join(self.home, "traces", "2030-01-07-issue.jsonl")).read()
        self.assertEqual(json.loads(open(log).read())["manifest"]["commands"]["editor"],
                         {"fetch.py article": 1, "graph.py": 2, "graph.py search": 1, "graph.py stats": 1, "graph.py upsert": 1})
        self.assertEqual([s for s in secrets if s in kept], [])

    def test_a_broken_command_costs_the_record_nothing(self):
        g = "python3 engine/tools/graph.py "
        self.assertEqual(self.commands(None, [], {}, {"command": 7}, {"command": None}, "", "'", g + 'search "open', "<<", g + "stats\0"),
                         {"graph.py": 1, "graph.py search": 1})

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

    def test_the_session_id_names_the_transcript_before_the_newest(self):
        proj = os.path.join(self.d, ".claude", "projects", os.path.abspath(self.home).replace("/", "-").replace(".", "-"))
        self.write(os.path.join(proj, "own.jsonl"), [call("msg_1", 6, 1)])
        self.write(os.path.join(proj, "newer.jsonl"), [call("msg_2", 9, 1)])
        os.utime(os.path.join(proj, "own.jsonl"), (1e9, 1e9))
        u = self.usage("--", env={"HOME": self.d, "CLAUDE_CODE_SESSION_ID": "own"})
        self.assertEqual((u["tokens"]["input"], u["transcript_source"]), (6, "session_id"))
        other = os.path.join(self.d, ".claude", "projects", "-spelled-otherwise", "elsewhere.jsonl")
        self.write(other, [call("msg_3", 4, 1)])
        os.utime(other, (1e9, 1e9))
        u = self.usage("--", env={"HOME": self.d, "CLAUDE_CODE_SESSION_ID": "elsewhere"})
        self.assertEqual((u["tokens"]["input"], u["transcript_source"]), (4, "session_id"))
        u = self.usage("--", env={"HOME": self.d, "CLAUDE_CODE_SESSION_ID": ""})
        self.assertEqual((u["tokens"]["input"], u["transcript_source"]), (9, "newest"))

    def test_a_long_session_counts_from_the_runs_start(self):
        old = {**call("msg_old", 1000, 1000), "timestamp": "2030-01-06T05:00:00Z"}
        new = {**call("msg_new", 7, 3), "timestamp": "2030-01-07T05:30:00Z"}
        cid = {**call(None, 2, 2), "timestamp": "2030-01-07T05:31:00Z"}      # no message id, no uuid: counted once each
        self.write(self.path, [old, new, cid, cid])
        sub = os.path.join(self.d, "session-1", "subagents")
        self.write(os.path.join(sub, "agent-old.jsonl"), [{**call("msg_s", 50, 50), "timestamp": "2030-01-06T06:00:00Z"}])
        log = self.log()
        self.usage("--transcript", self.path, "--into", log)
        m = json.load(open(log))["manifest"]
        self.assertEqual((m["tokens"]["input"], m["tokens"]["messages"], m["subagents"], m["session_started_before_run"]),
                         (11, 3, 0, True))
        self.assertEqual(m["start"], "2030-01-07T05:30:00Z")

    def test_an_option_without_its_value_is_a_reason_not_a_crash(self):
        for args in (("--into",), ("--transcript",), ("--into", "--transcript", FIXTURE)):
            self.assertEqual(self.usage(*args)["ok"], False, args)

    def test_a_teammate_without_finished_is_unknown(self):
        self.write(self.path, [call("m1", 1, 1)])
        sub = os.path.join(self.d, "session-1", "subagents")
        self.write(os.path.join(sub, "agent-t.jsonl"), [call("s1", 2, 2)])
        json.dump({"agentType": "t", "description": "t1"}, open(os.path.join(sub, "agent-t.meta.json"), "w"))
        self.assertEqual(self.usage()["failures"], {"tool_errors": {}, "unfinished_agents": [], "finish_unknown": ["t1"]})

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
        with open(os.path.join(work, "compactions.jsonl"), "a") as f:
            f.write('{"session_id": "session-1", "at": \n[1]\n')      # a broken line and a non-object
        u = self.usage()
        self.assertEqual((u["ok"], u["compactions"]["count"]), (True, 2))

    def test_a_missing_run_log_is_not_created(self):
        missing = os.path.join(self.home, "runs", "none.json")
        self.assertFalse(self.usage("--transcript", FIXTURE, "--into", missing)["ok"])
        self.assertFalse(os.path.exists(missing))

    def test_the_example_instance_is_left_alone(self):
        self.assertFalse(os.path.exists(os.path.join(EXAMPLE, "traces")))


if __name__ == "__main__":
    unittest.main()
