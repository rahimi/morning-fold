"""instance.py check: the 0.4.0 keys, their defaults, and the audio warnings."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

from common import ENGINE, copy_engine, run, tmp_home


def check(home):
    r = run("instance.py", "check", home=home)
    return r.returncode, json.loads(r.stdout)


def set_keys(home, **kv):
    p = os.path.join(home, "reader.md")
    text = open(p, encoding="utf-8").read()
    lines = "".join(f"{k}: {v}\n" for k, v in kv.items())
    open(p, "w", encoding="utf-8").write(re.sub(r"\n---\n", "\n" + lines + "---\n", text, count=1))


class Check(unittest.TestCase):
    def test_example_passes_with_the_defaults(self):
        code, res = check(tmp_home(self))
        self.assertEqual(code, 0, res["problems"])
        s = res["settings"]
        self.assertEqual((s["audio"], s["audio_max_minutes"], s["audio_keep_days"], s["audio_timeout_minutes"],
                          s["tts_engine"], s["telemetry"], s["theses_board"], s["name_search_day"]),
                         ("on", 8, 14, 10, "kokoro", "on", "moved", "Mon"))
        self.assertFalse([w for w in res["warnings"] if "voice model" in w or "pronunciation" in w])
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import speak
        self.assertEqual(any("audio extra" in w for w in res["warnings"]), bool(speak.missing_extra()))

    def test_the_suite_reads_the_example_not_the_paper_it_runs_in(self):
        home = tmp_home(self)
        set_keys(home, language="de", audio_voice="martin")
        env = {k: v for k, v in os.environ.items() if k != "MORNING_FOLD_HOME"}
        r = subprocess.run([sys.executable, "-c", "import sys; sys.path[:0] = sys.argv[1:]; import common, paths; "
                            "print(paths.HOME == common.EXAMPLE, paths.cfg('language'), repr(paths.cfg('audio_voice')))",
                            os.path.join(ENGINE, "tests"), os.path.join(ENGINE, "tools")],
                           cwd=home, env=env, capture_output=True, text=True)
        self.assertEqual(r.stdout.split(), ["True", "en", "''"], r.stderr)

    def test_bad_values_are_problems(self):
        home = tmp_home(self)
        set_keys(home, audio="maybe", theses_board="all", name_search_day="Monday", audio_max_minutes=0, tts_engine="other")
        code, res = check(home)
        self.assertEqual(code, 1)
        for k in ("audio must", "theses_board", "name_search_day", "audio_max_minutes", "tts_engine"):
            self.assertTrue(any(k in p for p in res["problems"]), k)

    def test_audio_warnings(self):
        home = tmp_home(self)
        set_keys(home, language="fr")
        os.remove(os.path.join(home, "data", "pronunciation.json"))
        code, res = check(home)
        self.assertEqual(code, 0)
        self.assertTrue(any("no voice model for language 'fr'" in w for w in res["warnings"]))
        self.assertTrue(any("pronunciation.json is missing" in w for w in res["warnings"]))

    def test_a_regional_language_has_its_voice(self):
        home = tmp_home(self)
        set_keys(home, language="en-GB")
        self.assertFalse([w for w in check(home)[1]["warnings"] if "voice model" in w])

    def test_bad_pronunciation_hint(self):
        home = tmp_home(self)
        json.dump({"Corvane": "fr"}, open(os.path.join(home, "data", "pronunciation.json"), "w"))
        self.assertTrue(any("pronunciation.json" in p for p in check(home)[1]["problems"]))


    def test_pending_capabilities_must_hold_db(self):
        home = tmp_home(self)
        pend = os.path.join(home, "data", "pending_capabilities.json")
        warned = lambda: [w for w in check(home)[1]["warnings"] if "pending_capabilities" in w]
        self.assertEqual(warned(), [])                                               # no file: nothing to say
        for bad in ('{"user": {}, "assets": {}}', "{not json", '["db"]', '{"db": "owner"}'):
            open(pend, "w", encoding="utf-8").write(bad)
            self.assertEqual(len(warned()), 1, bad)
        json.dump({"db": {"rules": [{"path": "", "read": "owner", "write": "owner"}]}, "user": {}, "assets": {}},
                  open(pend, "w", encoding="utf-8"))
        self.assertEqual(warned(), [])

    def test_widget_settings(self):
        code, res = check(tmp_home(self))
        self.assertEqual((res["settings"]["widget"], res["settings"]["widget_url"]), ("ask", ""))   # defaults: no migration
        url = "https://claude.ai/artifact/c0ffee00-1111-4222-8333-444455556666"
        for kv, bad in (({"widget": "on"}, None),                                   # on, not created yet: the run creates it
                        ({"widget": "on", "widget_url": f'"{url}"'}, None),
                        ({"widget": "on", "widget_url": '"https://claude.ai/code/artifact/c0ffee00-1111-4222-8333-444455556666"'}, None),
                        ({"widget": "ask", "widget_url": '"https://example.com/w"'}, None),     # checked only when on
                        ({"widget": "yes"}, "widget must"),
                        ({"widget": "on", "widget_url": '"https://example.com/w"'}, "widget_url"),
                        ({"widget": "on", "widget_url": '"https://claude.ai/chat/abc"'}, "widget_url")):
            home = tmp_home(self)
            set_keys(home, **kv)
            code, res = check(home)
            self.assertEqual(code, 1 if bad else 0, (kv, res["problems"]))
            if bad:
                self.assertTrue(any(bad in p for p in res["problems"]), (kv, res["problems"]))
        import subprocess
        import sys
        r = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "instance.py"), "leakcheck", "-"], cwd=home,
                           input=f"My widget is at {url} today.", capture_output=True, text=True,
                           env={**os.environ, "MORNING_FOLD_HOME": home})
        self.assertEqual(r.returncode, 0, r.stdout)                                 # without widget_url in reader.md the URL is no term
        set_keys(home, widget_url=f'"{url}"')
        r = subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "instance.py"), "leakcheck", "-"], cwd=home,
                           input=f"My widget is at {url} today.", capture_output=True, text=True,
                           env={**os.environ, "MORNING_FOLD_HOME": home})
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("reader.md widget_url", [h["from"] for h in json.loads(r.stdout)["hits"]])

    def test_run_telemetry_and_models(self):
        code, res = check(tmp_home(self))
        self.assertEqual((res["settings"]["run_telemetry"], res["settings"]["models"], res["settings"]["calibration"]),
                         ("base", {}, "on"))   # defaults
        for kv, bad, warn in (({"run_telemetry": "full", "models": '{"reporter": "haiku", "desk-check": "claude-sonnet-5-5"}'}, None, None),
                              ({"run_telemetry": "on"}, "run_telemetry", None),
                              ({"calibration": "off"}, None, None), ({"calibration": "sometimes"}, "calibration", None),
                              ({"models": '{"reporter": "gpt"}'}, "models.reporter", None),
                              ({"models": '["haiku"]'}, "'models' should be dict", None),
                              ({"models": '{"writer": "opus"}'}, None, "models.writer")):
            home = tmp_home(self)
            set_keys(home, **kv)
            code, res = check(home)
            self.assertEqual(code, 1 if bad else 0, (kv, res["problems"]))
            self.assertEqual(any(bad in p for p in res["problems"]) if bad else res["problems"], True if bad else [], kv)
            self.assertEqual(any(warn and warn in w for w in res["warnings"]), bool(warn), (kv, res["warnings"]))


class Leakcheck(unittest.TestCase):
    def test_canaries_by_number_and_the_papers_own_names(self):
        home = tmp_home(self)
        rev = lambda s: s[::-1]       # the invented names reversed here, so the engine's own files don't hold them
        names = {"Thesis": rev("2032 yb lebal reppoc a esu lliw seiramreb"), "Question": rev("?senaltsilb fo stnuoc tuoba woH"),
                 "Rule": rev("snwod-revo derrabmut esrever reven")}
        with open(os.path.join(home, "graph", "nodes.jsonl"), "a", encoding="utf-8") as f:
            for t, n in names.items():
                f.write(json.dumps({"id": f"{t.lower()}:x", "type": t, "name": n}) + "\n")
        canary = rev("dloG-tnemelC-7Q-reppiT")                    # planted in reader.md, so it is a term there too
        with open(os.path.join(home, "reader.md"), "a") as f:
            f.write(f"\nMy line with {canary} in it.\n")
        leak = lambda text: subprocess.run([sys.executable, os.path.join(ENGINE, "tools", "instance.py"), "leakcheck", "-"],
                                           cwd=home, input=text, capture_output=True, text=True,
                                           env={**os.environ, "MORNING_FOLD_HOME": home})
        for t, n in names.items():
            r = leak(f"Engine problem\nThe brief listed {n.upper()} twice.")
            self.assertEqual((r.returncode, [h["from"] for h in json.loads(r.stdout)["hits"]]), (1, ["graph " + t]))
        p = os.path.join(home, "data", "canaries.json")
        with open(p, "w") as f:
            json.dump(["a canary of no interest here", canary], f)
        r = leak(f"Engine problem\nupsert failed on {canary.upper()}")
        self.assertEqual((r.returncode, json.loads(r.stdout)["hits"]), (1, [{"canary": 2, "from": "data/canaries.json"}]))
        self.assertNotIn(canary, r.stdout.lower())                                      # by its number, never its text
        open(p, "w").write("not json")
        r = leak("Engine problem\nnothing private")
        self.assertEqual(r.returncode, 1)
        self.assertIn("unreadable", json.loads(r.stdout)["hits"][0]["problem"])


class Update(unittest.TestCase):
    def test_a_release_the_quality_gate_failed_is_held_back_until_the_reader_accepts_it(self):
        home = tmp_home(self)
        eng = os.path.join(os.path.dirname(home), "engine")
        copy_engine(eng)
        g = lambda *a: subprocess.run(["git", "-C", eng, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                                      capture_output=True, text=True, check=True).stdout.strip()
        g("init", "-q"), g("add", "-A")
        for tag in ("v9.1.0", "v9.2.0", "v9.3.0"):
            g("commit", "-q", "--allow-empty", "-m", tag), g("tag", tag)
        g("remote", "add", "origin", eng), g("checkout", "-q", "--detach", "v9.1.0")

        def target(gate=None):
            p = os.path.join(home, "data", "gate.json")
            if gate is not None:
                with open(p, "w") as f:
                    json.dump(gate, f)
            r = subprocess.run([sys.executable, os.path.join(eng, "tools", "instance.py"), "update", "--check"], cwd=home,
                               env={**os.environ, "MORNING_FOLD_HOME": home}, capture_output=True, text=True)
            return json.loads(r.stdout)["target"]
        self.assertEqual(target(), "v9.3.0")
        self.assertEqual(target({"failed": [{"tag": "v9.3.0", "at": "2031-01-01"}]}), "v9.2.0")
        self.assertEqual(target({"failed": [{"tag": "v9.3.0"}], "accepted": "v9.3.0"}), "v9.3.0")

    def test_a_reverted_engine_move_is_skipped_until_the_revert_is_reverted(self):
        home = tmp_home(self)
        eng = os.path.join(os.path.dirname(home), "engine")
        copy_engine(eng)
        g = lambda repo, *a: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                                            capture_output=True, text=True, check=True).stdout.strip()
        g(eng, "init", "-q"), g(eng, "add", "-A")
        sha = {}
        for tag in ("v9.1.0", "v9.2.0", "v9.3.0"):
            g(eng, "commit", "-q", "--allow-empty", "-m", tag), g(eng, "tag", tag)
            sha[tag] = g(eng, "rev-parse", "HEAD")
        g(eng, "remote", "add", "origin", eng), g(eng, "checkout", "-q", "--detach", "v9.1.0")
        g(home, "init", "-q"), g(home, "add", "-A")
        point = lambda tag, msg: (g(home, "update-index", "--add", "--cacheinfo", f"160000,{sha[tag]},engine"),
                                  g(home, "commit", "-q", "-m", msg))       # the instance's submodule pointer
        point("v9.1.0", "Instance")
        target = lambda: json.loads(subprocess.run(
            [sys.executable, os.path.join(eng, "tools", "instance.py"), "update", "--check"], cwd=home,
            env={**os.environ, "MORNING_FOLD_HOME": home}, capture_output=True, text=True).stdout)["target"]
        point("v9.3.0", "Engine 9.1.0 to v9.3.0: a subject the old pattern missed")
        self.assertEqual(target(), "v9.3.0")
        g(home, "revert", "--no-edit", "HEAD")
        self.assertEqual(target(), "v9.2.0")                                    # the reverted release is skipped
        g(home, "revert", "--no-edit", "HEAD")
        self.assertEqual(target(), "v9.3.0")                                    # a reverted revert no longer counts

    def downloaded(self):
        """A paper whose engine is v9.1.0 unpacked from an archive; its origin also has v9.2.0."""
        home, up = tmp_home(self), tempfile.mkdtemp(prefix="fold-test-")
        self.addCleanup(shutil.rmtree, up, True)
        origin, eng = os.path.join(up, "origin"), os.path.join(home, "engine")
        copy_engine(origin)
        shutil.rmtree(os.path.join(origin, "tests"), ignore_errors=True)          # the self-test would run this file again
        g = lambda repo, *a: subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                                            capture_output=True, text=True, check=True).stdout.strip()
        g(origin, "init", "-q"), g(origin, "add", "-A")
        for tag in ("v9.1.0", "v9.2.0"):
            g(origin, "commit", "-q", "--allow-empty", "-m", tag), g(origin, "tag", tag)
        with open(os.path.join(home, ".gitmodules"), "w") as f:
            f.write(f'[submodule "engine"]\n\tpath = engine\n\turl = {origin}\n')
        os.makedirs(os.path.join(home, "model"), exist_ok=True)
        open(os.path.join(home, "model", "e5-small-int8.onnx"), "w").close()       # the self-test only looks whether it is there
        g(home, "init", "-q"), g(home, "add", "-A")
        g(home, "update-index", "--add", "--cacheinfo", f"160000,{g(origin, 'rev-parse', 'v9.1.0')},engine")
        g(home, "commit", "-q", "-m", "Instance")
        g(origin, "archive", "-o", os.path.join(up, "e.tar"), "v9.1.0")
        os.makedirs(eng, exist_ok=True), shutil.unpack_archive(os.path.join(up, "e.tar"), eng)

        def update(*a, **env):
            r = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); import instance; "
                                "instance.FETCH_TIMEOUT = 2 if 'HANG' in instance.os.environ else 60; instance.cmd_update(sys.argv[2:])",
                                os.path.join(eng, "tools"), *a], cwd=home, capture_output=True, text=True,
                               env={**os.environ, "MORNING_FOLD_HOME": home, **env})
            return r.returncode, json.loads(r.stdout)
        return home, origin, eng, g, update

    def test_a_downloaded_engine_goes_back_to_git_and_is_updated(self):
        home, _, eng, g, update = self.downloaded()
        code, r = update()
        self.assertEqual((code, r["current"], r["target"], r.get("ok")), (0, "v9.1.0", "v9.2.0", True), r)
        self.assertEqual(g(eng, "describe", "--tags", "--exact-match"), "v9.2.0")
        self.assertEqual((g(home, "status", "--porcelain"), g(eng, "status", "--porcelain")), ("M engine", ""))
        self.assertFalse(os.path.exists(os.path.join(eng, ".fetch")))
        g(home, "submodule", "update", "engine")                                    # how RUN.md rolls an update back
        self.assertEqual(g(eng, "describe", "--tags", "--exact-match"), "v9.1.0")

    def test_a_downloaded_engine_git_cannot_fetch_stays_and_says_why(self):
        home, origin, eng, g, update = self.downloaded()
        os.rename(origin, origin + "-gone")
        head, files = g(home, "rev-parse", "HEAD"), sorted(os.listdir(eng))
        for _ in range(2):                                                          # each week anew
            code, r = update()
            self.assertEqual((code, r["update"], r.get("downloaded")), (0, False, True))
            self.assertRegex(r["reason"], "fatal: .*does not exist")
            self.assertEqual([f for f in sorted(os.listdir(eng)) if f != "__pycache__"], files)
        os.rename(origin + "-gone", origin)
        self.assertEqual(update()[1].get("ok"), True)                               # and is taken as soon as git can
        self.assertEqual(g(home, "rev-parse", "HEAD"), head)

    def test_a_download_that_is_not_the_recorded_commit_is_put_right(self):
        home, _, eng, g, update = self.downloaded()
        same = os.stat(os.path.join(eng, "tools", "graph.py")).st_ino
        os.remove(os.path.join(eng, "RUN.md"))
        with open(os.path.join(eng, "SETUP.md"), "a") as f:
            f.write("another version")
        self.assertEqual(update()[1].get("ok"), True)
        self.assertEqual((g(eng, "describe", "--tags", "--exact-match"), g(eng, "status", "--porcelain")), ("v9.2.0", ""))
        self.assertEqual(os.stat(os.path.join(eng, "tools", "graph.py")).st_ino, same)          # what matches is not touched

    def test_a_hanging_git_never_costs_the_paper_its_engine(self):
        home, _, eng, g, update = self.downloaded()
        os.makedirs(os.path.join(home, "bin"))
        with open(os.path.join(home, "bin", "git"), "w") as f:                      # hangs on a clone, with a helper that lives on
            f.write(f'#!/bin/sh\n[ "$1" = clone ] || exec {shutil.which("git")} "$@"\nls "{eng}/tools/instance.py" >> "{home}/during"\nsleep 20 &\nwait\n')
        os.chmod(os.path.join(home, "bin", "git"), 0o755)
        began = time.monotonic()
        code, r = update(HANG="1", PATH=os.path.join(home, "bin") + ":" + os.environ["PATH"])
        self.assertLess(time.monotonic() - began, 15)
        self.assertEqual((code, r.get("downloaded")), (0, True))
        self.assertIn("did not finish", r["reason"])
        self.assertIn("instance.py", open(os.path.join(home, "during")).read())     # in place while git was at it, not only after
        self.assertEqual(update()[1].get("ok"), True)

    def test_updates_switched_off_leave_a_downloaded_engine_as_it_is(self):
        home, _, eng, _, update = self.downloaded()
        set_keys(home, engine_updates="off")
        self.assertEqual(update(), (0, {"update": False, "reason": "engine_updates is off"}))
        self.assertFalse(os.path.exists(os.path.join(eng, ".git")))

    def test_check_and_verify_leave_a_downloaded_engine_and_the_paper_alone(self):
        home, _, eng, g, update = self.downloaded()
        g(home, "commit", "-q", "--allow-empty", "-m", "later")
        head = g(home, "rev-parse", "HEAD")
        for flag, code in (("--check", 0), ("--verify", 1)):
            got, r = update(flag)
            self.assertEqual((got, r.get("downloaded"), os.path.exists(os.path.join(eng, ".git"))), (code, True, False))
        self.assertEqual(g(home, "rev-parse", "HEAD"), head)                        # git's answer for the paper is not the engine's

    def test_none_is_no_instance_change(self):
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import instance
        secs = ["## 0.3.2\n\n### What changes in your paper\n- x\n\n### Instance changes\n- None.\n",
                "## 0.3.1\n\n### Instance changes\nNone\n", "## 0.3.0\n\n### What changes in your paper\n- y\n",
                "## 0.4.0\n\n### Instance changes\n1. **Re-declare** the page.\n2. Pronunciation.\n"]
        self.assertEqual(instance.instance_steps(secs[:3]), [])
        self.assertEqual(instance.instance_steps(secs), ["1. **Re-declare** the page.\n2. Pronunciation."])
        real = open(os.path.join(os.path.dirname(instance.__file__), "..", "CHANGELOG.md"), encoding="utf-8").read()
        parts = [p for p in re.split(r"(?m)^(?=## )", real) if p.startswith(("## 0.3", "## 0.5"))]
        self.assertEqual(instance.instance_steps(parts), [])          # the shipped 0.3.x and 0.5 sections migrate nothing


if __name__ == "__main__":
    unittest.main()
