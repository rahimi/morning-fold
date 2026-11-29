"""The self-healing cloud setup: instance.py hook (the paper's .claude/settings.json), session_start.sh, speak.py install."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from common import ENGINE, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import instance  # noqa: E402
import speak  # noqa: E402

OTHER = {"type": "command", "command": "echo hello"}


def settings(home):
    return json.load(open(os.path.join(home, ".claude", "settings.json"), encoding="utf-8"))


def write(home, cfg):
    os.makedirs(os.path.join(home, ".claude"), exist_ok=True)
    json.dump(cfg, open(os.path.join(home, ".claude", "settings.json"), "w"))


class Hook(unittest.TestCase):
    def hook(self, home, *a):
        r = run("instance.py", "hook", *a, home=home)
        return r.returncode, json.loads(r.stdout)["hook"]

    def test_no_file_then_idempotent(self):
        home = tmp_home(self)
        shutil.rmtree(os.path.join(home, ".claude"))
        self.assertEqual(self.hook(home, "--check"), (1, "missing"))
        self.assertFalse(os.path.exists(os.path.join(home, ".claude")))
        self.assertEqual(self.hook(home), (0, "written"))
        before = open(os.path.join(home, ".claude", "settings.json")).read()
        self.assertEqual(self.hook(home), (0, "ok"))
        self.assertEqual(open(os.path.join(home, ".claude", "settings.json")).read(), before)
        self.assertEqual(settings(home), {"hooks": {"SessionStart": [{"hooks": [instance.HOOK]}]}})

    def test_other_keys_and_hooks_are_kept(self):
        home = tmp_home(self)
        cfg = {"permissions": {"allow": ["Bash(ls)"]},
               "hooks": {"Stop": [{"hooks": [OTHER]}], "SessionStart": [{"matcher": "resume", "hooks": [OTHER]}]}}
        write(home, cfg)
        self.assertEqual(self.hook(home), (0, "written"))
        got = settings(home)
        self.assertEqual(got["permissions"], cfg["permissions"])
        self.assertEqual(got["hooks"]["Stop"], cfg["hooks"]["Stop"])
        self.assertEqual(got["hooks"]["SessionStart"], [{"matcher": "resume", "hooks": [OTHER]}, {"hooks": [instance.HOOK]}])

    def test_outdated_own_entry_is_replaced_in_place(self):
        home = tmp_home(self)
        old = {"type": "command", "command": "cd x && bash engine/tools/session_start.sh"}
        write(home, {"hooks": {"SessionStart": [{"hooks": [OTHER, old]}, {"hooks": [old]}]}})
        self.assertEqual(self.hook(home, "--check"), (1, "outdated"))
        self.assertEqual(self.hook(home), (0, "written"))
        self.assertEqual(settings(home)["hooks"]["SessionStart"], [{"hooks": [instance.HOOK, OTHER]}])
        self.assertEqual(self.hook(home, "--check"), (0, "ok"))

    def test_check_warns_until_the_hook_is_there(self):
        home = tmp_home(self)
        warns = lambda: [w for w in json.loads(run("instance.py", "check", home=home).stdout)["warnings"] if "settings.json" in w]
        self.assertFalse(warns())                       # the example ships the hook
        shutil.rmtree(os.path.join(home, ".claude"))
        self.assertTrue(warns())

    def test_the_shipped_example_is_current(self):
        self.assertEqual(self.hook(os.path.join(ENGINE, "examples", "instance"), "--check"), (0, "ok"))


class SessionStart(unittest.TestCase):
    def test_outside_the_cloud_it_does_nothing(self):
        d = tempfile.mkdtemp(prefix="fold-test-")
        self.addCleanup(shutil.rmtree, d, True)
        subprocess.run(["git", "init", "-q", d], check=True)
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
        r = subprocess.run(["bash", os.path.join(ENGINE, "tools", "session_start.sh")], cwd=d,
                           env={**env, "CLAUDE_PROJECT_DIR": d}, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(sorted(os.listdir(d)), [".git"])

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck not installed")
    def test_shellcheck(self):
        for f in ("session_start.sh", "env_setup.sh"):
            r = subprocess.run(["shellcheck", os.path.join(ENGINE, "tools", f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)


class Install(unittest.TestCase):
    def test_requirements_come_from_the_files(self):
        plain, no_deps = speak.extra_requirements()
        audio = [ln.strip() for ln in open(os.path.join(ENGINE, "requirements-audio.txt")) if ln.strip() and ln[0] != "#"]
        self.assertEqual(no_deps, [r for r in audio if r.startswith("kokoro-onnx")])
        self.assertEqual({r.split(">")[0].split("=")[0] for r in plain}, {"phonemizer", "espeakng-loader", "numpy", "onnxruntime", "av"})

    def install(self, pip_codes, missing):
        calls = []

        def fake(cmd, **kw):
            calls.append(cmd)
            if "-c" in cmd:                                         # the re-probe
                return subprocess.CompletedProcess(cmd, 0, " ".join(missing), "")
            return subprocess.CompletedProcess(cmd, pip_codes.pop(0), "", "")
        with mock.patch.object(speak.subprocess, "run", fake), mock.patch("builtins.print"), \
                self.assertRaises(SystemExit) as e:
            speak.main(["install"])
        return e.exception.code, calls

    def test_installs_kokoro_without_deps_last(self):
        code, calls = self.install([0, 0], [])
        self.assertEqual(code, 0)
        self.assertEqual(calls[0][:4], [sys.executable, "-m", "pip", "install"])
        self.assertNotIn("--no-deps", calls[0])
        self.assertIn("kokoro-onnx==0.6.1", calls[1])
        self.assertTrue({"--no-deps", "--ignore-requires-python"} <= set(calls[1]))

    def test_still_missing_is_exit_3_and_a_failed_first_step_stops(self):
        code, calls = self.install([1], ["kokoro_onnx"])
        self.assertEqual((code, len(calls)), (3, 2))               # pip once, then the probe

    def test_extra_arguments_are_refused(self):
        with mock.patch.object(speak.subprocess, "run") as r, self.assertRaises(SystemExit) as e:
            speak.main(["install", "--now"])
        self.assertEqual(e.exception.code, speak.__doc__)
        r.assert_not_called()

    def test_the_missing_extra_message_names_install(self):
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False) as f:
            f.write("Guten Morgen.")
        self.addCleanup(os.remove, f.name)
        with mock.patch.object(speak, "missing_extra", return_value=["kokoro_onnx"]), \
                mock.patch("sys.stderr") as err, self.assertRaises(SystemExit) as e:
            speak.main(["synth", f.name, "--out", f.name + ".mp4"])
        self.assertEqual(e.exception.code, 3)
        self.assertIn("speak.py install", "".join(c.args[0] for c in err.write.call_args_list))
        self.assertNotIn("FOLD_AUDIO", "".join(c.args[0] for c in err.write.call_args_list))


if __name__ == "__main__":
    unittest.main()
