"""tools/usage.py: one count per message, compactions, sub-agents summed, and never a failed run."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from common import ENGINE, EXAMPLE, run

IN, OUT = "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens"
READ = "gen_ai.usage.cache_read.input_tokens"


def call(mid, inp, out, read=0, model="model-a"):
    return {"type": "assistant", "version": "9.9.9", "message": {"id": mid, "model": model, "usage": {
        "input_tokens": inp, "cache_read_input_tokens": read, "cache_creation_input_tokens": 0,
        "output_tokens": out, "output_tokens_details": {"thinking_tokens": 1}}}}


class Usage(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="fold-usage-")
        self.addCleanup(shutil.rmtree, self.d, True)
        self.path = os.path.join(self.d, "session-1.jsonl")

    def write(self, path, lines):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n")

    def usage(self, *args, env=None):
        env = {"MORNING_FOLD_WORK": os.path.join(self.d, "work"), **(env or {})}
        r = run("usage.py", *(args or ("--transcript", self.path)), env=env)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def test_a_message_on_several_lines_counts_once_and_compactions_are_listed(self):
        self.write(self.path, [
            call("msg_1", 10, 5, read=100), call("msg_1", 10, 5, read=100), call("msg_1", 10, 5, read=100),
            {"type": "system", "subtype": "compact_boundary", "compactMetadata": {"trigger": "auto", "preTokens": 900}},
            call("msg_2", 20, 7, model="model-b"),
            {"type": "user", "message": {"content": "fictional"}}])
        u = self.usage()
        self.assertTrue(u["ok"])
        self.assertEqual((u["total"][IN], u["total"][OUT], u["total"][READ]), (30, 12, 100))
        self.assertEqual((u["main"]["messages"], u["main"]["peak_context_tokens"]), (2, 110))
        self.assertEqual(u["compactions"], {"count": 1, "source": "transcript", "pre_tokens": [900]})
        self.assertEqual(u["claude_code_version"], "9.9.9")
        self.assertEqual(u["by_model"]["model-a"][OUT], 5)
        self.assertEqual(u["total"]["gen_ai.usage.reasoning.output_tokens"], 2)

    def test_subagents_are_summed_and_the_largest_kept(self):
        self.write(self.path, [call("msg_1", 1, 1)])
        sub = os.path.join(self.d, "session-1", "subagents")
        self.write(os.path.join(sub, "agent-x1.jsonl"), [call("msg_s1", 3, 2), call("msg_s1", 3, 2)])
        self.write(os.path.join(sub, "agent-x2.jsonl"), [call("msg_s2", 50, 10, read=40)])
        u = self.usage()
        self.assertEqual(u["subagents"]["count"], 2)
        self.assertEqual((u["subagents"]["total"][IN], u["subagents"]["total"][OUT]), (53, 12))
        self.assertEqual(u["subagents"]["largest"], {"peak_context_tokens": 90, "tokens": 100})
        self.assertEqual(u["total"][IN], 54)

    def test_a_malformed_line_is_skipped(self):
        self.write(self.path, ['{"type": "assistant", "mess', "[1, 2]", call("msg_1", 4, 4)])
        u = self.usage()
        self.assertEqual((u["ok"], u["total"][IN], u["main"]["messages"]), (True, 4, 1))

    def test_a_missing_transcript_reports_and_exits_0(self):
        u = self.usage("--transcript", os.path.join(self.d, "nothing.jsonl"))
        self.assertFalse(u["ok"])
        self.assertIn("reason", u)

    def test_the_environment_names_the_transcript(self):
        self.write(self.path, [call("msg_1", 6, 1)])
        u = self.usage("--", env={"CLAUDE_TRANSCRIPT_PATH": self.path})
        self.assertEqual(u["total"][IN], 6)

    def test_an_unknown_format_says_so(self):
        self.write(self.path, [{"type": "assistant", "version": "10.0.0", "message": {"id": "m", "tokens": {"in": 3}}}])
        self.assertEqual(self.usage(), {"ok": False, "reason": "unknown transcript format", "claude_code_version": "10.0.0"})

    def test_the_hook_records_compactions_of_this_session_only(self):
        self.write(self.path, [call("msg_1", 1, 1)])
        work = os.path.join(self.d, "work")
        for sid in ("session-1", "session-1", "session-other"):
            r = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "usage.py"), "--compacted"],
                               input=json.dumps({"session_id": sid, "trigger": "manual"}), capture_output=True,
                               text=True, env={**os.environ, "MORNING_FOLD_HOME": EXAMPLE, "MORNING_FOLD_WORK": work})
            self.assertEqual((r.returncode, r.stdout), (0, ""))
        self.assertEqual(open(os.path.join(work, ".gitignore")).read(), "*\n")
        self.assertEqual(self.usage()["compactions"], {"count": 2, "source": "hook", "pre_tokens": []})

    def test_into_merges_the_block_into_the_run_log(self):
        self.write(self.path, [call("msg_1", 2, 3)])
        log = os.path.join(self.d, "2030-01-01-issue.json")
        json.dump({"kind": "issue"}, open(log, "w"))
        self.usage("--transcript", self.path, "--into", log)
        got = json.load(open(log))
        self.assertEqual((got["kind"], got["usage"]["total"][OUT]), ("issue", 3))
        missing = os.path.join(self.d, "none.json")
        self.assertFalse(self.usage("--transcript", self.path, "--into", missing)["ok"])
        self.assertFalse(os.path.exists(missing))


if __name__ == "__main__":
    unittest.main()
