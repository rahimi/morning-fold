"""The self-healing cloud setup: instance.py hook (the paper's .claude/settings.json), session_start.sh, speak.py install."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from common import ENGINE, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import instance  # noqa: E402
import speak  # noqa: E402

OTHER = {"type": "command", "command": "echo hello"}

HOOK_ENV = {k: v for k, v in os.environ.items() if k != "MORNING_FOLD_HOME"}     # the hook finds the paper by its folder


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
        self.assertEqual(settings(home), {"hooks": {"SessionStart": [{"hooks": [instance.HOOK]}],
                                                    "PreCompact": [{"hooks": [instance.COMPACT_HOOK]}]}})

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
        old = {"type": "command", "command": instance.PREFIX + " cd x && bash engine/tools/session_start.sh"}
        write(home, {"hooks": {"SessionStart": [{"hooks": [OTHER, old]}, {"hooks": [old]}]}})
        self.assertEqual(self.hook(home, "--check"), (1, "outdated"))
        self.assertEqual(self.hook(home), (0, "written"))
        self.assertEqual(settings(home)["hooks"]["SessionStart"], [{"hooks": [instance.HOOK]}, {"hooks": [OTHER]}])
        self.assertEqual(self.hook(home, "--check"), (0, "ok"))

    def test_a_user_hook_naming_the_script_is_kept_and_ours_leaves_a_matcher(self):
        home = tmp_home(self)
        mine = {"type": "command", "command": "echo engine/tools/session_start.sh"}
        empty = {"matcher": "clear", "hooks": []}
        write(home, {"hooks": {"SessionStart": [empty, {"matcher": "startup", "hooks": [instance.HOOK, mine]}]}})
        self.assertEqual(self.hook(home), (0, "written"))
        self.assertEqual(settings(home)["hooks"]["SessionStart"],
                         [empty, {"hooks": [instance.HOOK]}, {"matcher": "startup", "hooks": [mine]}])

    def test_the_compaction_hook_joins_a_users_own_and_never_fails(self):
        home = tmp_home(self)
        write(home, {"hooks": {"SessionStart": [{"hooks": [instance.HOOK]}], "PreCompact": [{"hooks": [OTHER]}]}})
        self.assertEqual(self.hook(home, "--check"), (1, "missing"))
        self.assertEqual(self.hook(home), (0, "written"))
        self.assertEqual(settings(home)["hooks"]["PreCompact"], [{"hooks": [OTHER]}, {"hooks": [instance.COMPACT_HOOK]}])
        r = subprocess.run(["bash", "-c", instance.COMPACT_HOOK["command"]], input="not json", capture_output=True,
                           text=True, env={**HOOK_ENV, "CLAUDE_PROJECT_DIR": os.path.join(home, "nowhere")})
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))

    def test_invalid_settings_are_left_alone(self):
        home = tmp_home(self)
        for bad in ("{not json", '{"hooks": {"SessionStart": {"a": 1}}}', '{"hooks": {"SessionStart": [{"x": 1}]}}', "[]"):
            open(os.path.join(home, ".claude", "settings.json"), "w").write(bad)
            r = run("instance.py", "hook", home=home)
            self.assertEqual((r.returncode, json.loads(r.stdout)["hook"]), (1, "invalid"), bad)
            self.assertEqual(open(os.path.join(home, ".claude", "settings.json")).read(), bad)

    def test_check_warns_until_the_hook_is_there(self):
        home = tmp_home(self)
        warns = lambda: [w for w in json.loads(run("instance.py", "check", home=home).stdout)["warnings"] if "settings.json" in w]
        self.assertFalse(warns())                       # the example ships the hook
        shutil.rmtree(os.path.join(home, ".claude"))
        self.assertTrue(warns())

    def test_the_shipped_example_is_current(self):
        self.assertEqual(self.hook(os.path.join(ENGINE, "examples", "instance"), "--check"), (0, "ok"))


class StaleEngine(unittest.TestCase):
    """The hook's line on a clone whose engine is a commit behind the one the paper records."""

    def setUp(self):
        self.d = os.path.realpath(tempfile.mkdtemp(prefix="fold-test-"))
        self.addCleanup(shutil.rmtree, self.d, True)
        up, self.home = os.path.join(self.d, "up"), os.path.join(self.d, "home")
        os.makedirs(os.path.join(up, "tools"))
        self.git(self.d, "init", "-q", up)
        self.old = self.commit(up, "old")
        self.git(self.d, "init", "-q", self.home)
        pathlib.Path(self.home, "reader.md").touch()
        self.git(self.home, "submodule", "--quiet", "add", up, "engine")
        self.new = self.commit(up, "new")
        self.git(self.home + "/engine", "fetch", "-q")
        self.git(self.home + "/engine", "checkout", "-q", self.new)
        self.git(self.home, "add", "engine")
        self.git(self.home, "commit", "-qm", "paper")
        self.git(self.home + "/engine", "checkout", "-q", self.old)

    def git(self, cwd, *a):
        return subprocess.run(["git", "-c", "protocol.file.allow=always", "-c", "user.name=t", "-c", "user.email=t@example.com",
                               *a], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, up, name):
        with open(os.path.join(up, "tools", "session_start.sh"), "w") as f:
            f.write(f"echo {name} > ran\n")
        self.git(up, "add", ".")
        self.git(up, "commit", "-qm", name)
        return self.git(up, "rev-parse", "HEAD")

    def start(self, stdin, **env):
        r = subprocess.run(["bash", "-c", instance.HOOK["command"]], input=stdin, capture_output=True, text=True, cwd=self.d,
                           env={**HOOK_ENV, "CLAUDE_CODE_REMOTE": "true", "CLAUDE_PROJECT_DIR": self.home,
                                "GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow", "GIT_CONFIG_VALUE_0": "always", **env})
        self.assertEqual(r.returncode, 0, r.stderr)
        ran = pathlib.Path(self.home, "ran")
        return self.git(self.home + "/engine", "rev-parse", "HEAD"), ran.exists() and ran.read_text().strip()

    def test_a_new_session_gets_the_recorded_engine_and_runs_its_script(self):
        for body in ('{"source":"startup"}', '{"session_id": "x", "source": "startup"}'):
            self.git(self.home + "/engine", "checkout", "-q", self.old)
            self.assertEqual(self.start(body), (self.new, "new"), body)

    def test_a_resume_or_compaction_leaves_a_moved_engine_alone(self):
        for body in ('{"source":"resume"}', '{"source":"compact"}', ""):
            self.assertEqual(self.start(body), (self.old, "old"), body)

    def test_a_missing_engine_is_checked_out_whatever_the_source(self):
        self.git(self.home, "submodule", "--quiet", "deinit", "-f", "engine")
        self.assertEqual(self.start('{"source":"resume"}'), (self.new, "new"))

    def test_with_a_second_repository_attached_it_finds_the_paper_below(self):
        pathlib.Path(self.d, "up", "examples", "instance").mkdir(parents=True)
        pathlib.Path(self.d, "up", "examples", "instance", "reader.md").touch()       # the engine's own example is none
        self.assertEqual(self.start('{"source":"startup"}', CLAUDE_PROJECT_DIR=self.d), (self.new, "new"))

    def test_two_papers_side_by_side_are_left_alone(self):
        pathlib.Path(self.d, "other").mkdir()
        pathlib.Path(self.d, "other", "reader.md").touch()
        self.assertEqual(self.start('{"source":"startup"}', CLAUDE_PROJECT_DIR=self.d), (self.old, False))

    def test_the_script_stays_in_the_paper_it_was_started_in(self):
        os.makedirs(os.path.join(self.d, "bin"))
        for tool in ("python3", "nohup"):           # nothing is installed or fetched here
            p = pathlib.Path(self.d, "bin", tool)
            p.write_text("#!/bin/sh\nexit 0\n"), p.chmod(0o755)
        subprocess.run(["bash", os.path.join(ENGINE, "tools", "session_start.sh")], cwd=self.home, capture_output=True, timeout=60, env={
            **HOOK_ENV, "CLAUDE_CODE_REMOTE": "true", "CLAUDE_PROJECT_DIR": self.d, "PATH": os.path.join(self.d, "bin") + ":" + os.environ["PATH"]})
        self.assertTrue(os.path.exists(os.path.join(self.home, ".work", "session_start.log")))
        self.assertFalse(os.path.exists(os.path.join(self.d, ".work")))

    def test_outside_the_cloud_nothing_moves(self):
        self.assertEqual(self.start('{"source":"startup"}', CLAUDE_CODE_REMOTE=""), (self.old, False))


class SessionStart(unittest.TestCase):
    def test_outside_the_cloud_it_does_nothing(self):
        d = tempfile.mkdtemp(prefix="fold-test-")
        self.addCleanup(shutil.rmtree, d, True)
        subprocess.run(["git", "init", "-q", d], check=True)
        env = {k: v for k, v in HOOK_ENV.items() if k != "CLAUDE_CODE_REMOTE"}
        r = subprocess.run(["bash", os.path.join(ENGINE, "tools", "session_start.sh")], cwd=d,
                           env={**env, "CLAUDE_PROJECT_DIR": d}, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout, r.stderr), (0, "", ""))
        self.assertEqual(sorted(os.listdir(d)), [".git"])

    def test_no_voice_for_the_language_means_no_audio_extra(self):
        home = tmp_home(self)
        with open(os.path.join(home, "reader.md")) as f:
            text = f.read()
        open(os.path.join(home, "reader.md"), "w").write(text.replace("\n---\n", "\nlanguage: fr\n---\n", 1))
        subprocess.run(["git", "init", "-q", home], check=True)
        os.symlink(ENGINE, os.path.join(home, "engine"))
        shim = os.path.join(os.path.dirname(home), "bin")          # the core packages count as present; nothing installs
        os.makedirs(shim)
        with open(os.path.join(shim, "python3"), "w") as f:
            f.write(f'#!/bin/sh\ncase "$*" in *"import numpy, onnxruntime"*) exit 0;; esac\nexec {sys.executable} "$@"\n')
        os.chmod(os.path.join(shim, "python3"), 0o755)
        r = subprocess.run(["bash", os.path.join(ENGINE, "tools", "session_start.sh")], cwd=home, capture_output=True,
                           env={**HOOK_ENV, "CLAUDE_CODE_REMOTE": "true", "CLAUDE_PROJECT_DIR": home,
                                "PATH": shim + os.pathsep + os.environ["PATH"]})
        self.assertEqual(r.returncode, 0)
        res = json.load(open(os.path.join(home, ".work", "session_start.json")))
        self.assertEqual((res["core_installed"], res["audio_extra"], res["voice_model"], res["engine_initialised"]),
                         ("present", "off", "off", False))

    def test_the_search_vectors_are_rebuilt_in_the_background(self):
        home = tmp_home(self)
        with open(os.path.join(home, "reader.md")) as f:
            text = f.read()
        open(os.path.join(home, "reader.md"), "w").write(text.replace("\n---\n", "\nlanguage: fr\n---\n", 1))    # no audio
        os.symlink(ENGINE, os.path.join(home, "engine"))
        shim, called = os.path.join(os.path.dirname(home), "bin"), os.path.join(home, "called")
        os.makedirs(shim)
        for name, body in (("git", "echo ' 0123abc engine (v0)'"),
                           ("python3", f'case "$*" in *"import numpy, onnxruntime"*) exit 0;; *graph.py*) echo "$*" >{called}.tmp; '
                                       f'mv {called}.tmp {called}; exit 0;; esac\nexec {sys.executable} "$@"')):
            with open(os.path.join(shim, name), "w") as f:
                f.write("#!/bin/sh\n" + body + "\n")
            os.chmod(os.path.join(shim, name), 0o755)
        subprocess.run(["bash", os.path.join(ENGINE, "tools", "session_start.sh")], cwd=home, check=True, capture_output=True,
                       env={**HOOK_ENV, "CLAUDE_CODE_REMOTE": "true", "CLAUDE_PROJECT_DIR": home,
                            "PATH": shim + os.pathsep + os.environ["PATH"]})
        self.assertEqual(json.load(open(os.path.join(home, ".work", "session_start.json")))["vectors"], "building")
        for _ in range(100):
            if os.path.exists(called):
                break
            time.sleep(0.05)
        self.assertEqual(open(called).read().strip(), "engine/tools/graph.py reindex --new")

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
        self.assertEqual({speak.req_name(r) for r in plain}, {"phonemizer", "espeakng-loader", "numpy", "onnxruntime", "av"})
        plain_de, no_deps_de = speak.extra_requirements(pocket=True)
        self.assertEqual((set(plain_de) - set(plain), no_deps_de), ({"torch==2.15.0", "pocket-tts==4.0.1", "tokenizers<0.23"}, no_deps))

    def install_lang(self, lang, platform):
        calls = []
        def fake(cmd, **kw):
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with mock.patch.object(speak.subprocess, "run", fake), mock.patch.object(speak.sys, "platform", platform):
            self.assertEqual(speak.install(lang), [])
        return calls

    def test_torch_only_for_a_german_paper_and_on_linux_from_the_cpu_index(self):
        for platform in ("linux", "darwin"):
            calls = self.install_lang("en-GB", platform)
            self.assertFalse(any("torch" in a or "pocket" in a for c in calls for a in c), platform)   # English: never torch
            self.assertNotIn("pocket_tts", calls[-1])                                              # nor probed for
        linux = self.install_lang("de", "linux")
        self.assertEqual(linux[0][-3:], ["--index-url", speak.TORCH_CPU, "torch==2.15.0"])        # first, alone, CPU index
        self.assertIn("pocket-tts==4.0.1", linux[1])
        self.assertFalse(any("torch" in a for a in linux[1]) or any("--index-url" in a for c in linux[1:] for a in c))
        self.assertIn("pocket_tts", linux[-1])
        mac = self.install_lang("de", "darwin")
        self.assertIn("torch==2.15.0", mac[0])                                                    # PyPI's wheel is CPU-only
        self.assertFalse(any("--index-url" in a for c in mac for a in c))

    def test_missing_extra_follows_the_language(self):
        with mock.patch.object(speak.importlib.util, "find_spec", return_value=None):
            self.assertNotIn("torch", speak.missing_extra("en"))
            self.assertEqual(speak.missing_extra("de")[-2:], ["torch", "pocket_tts"])
            self.assertNotIn("torch", speak.missing_extra("de", "martin"))

    def test_a_german_paper_on_martin_never_needs_torch(self):
        """The rollback voice must work where torch does not install: the extra follows the configured voice."""
        cfg = speak.paths.cfg
        with mock.patch.object(speak.paths, "cfg", lambda k: "martin" if k == "audio_voice" else cfg(k)):
            with mock.patch.object(speak.importlib.util, "find_spec", return_value=None):
                self.assertNotIn("torch", speak.missing_extra("de"))
            calls = self.install_lang("de", "linux")
        self.assertFalse(any("torch" in a or "pocket" in a for c in calls for a in c))

    def install(self, pip_codes, missing):
        calls = []

        def fake(cmd, **kw):
            calls.append(cmd)
            if "-c" in cmd:                                         # the re-probe
                return subprocess.CompletedProcess(cmd, 0, " ".join(missing), "")
            return subprocess.CompletedProcess(cmd, pip_codes.pop(0), "", "")
        cfg = speak.paths.cfg                                       # an English paper, whatever reader.md is above
        pin = lambda k: "en" if k == "language" else None if k == "audio_voice" else cfg(k)
        with mock.patch.object(speak.subprocess, "run", fake), mock.patch("builtins.print"), \
                mock.patch.object(speak.paths, "cfg", pin), mock.patch.object(speak.sys, "platform", "linux"), \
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


class SetupScript(unittest.TestCase):
    def test_voice_models_match_the_pins(self):
        """env_setup.sh downloads exactly the files model/TTS.json pins for each language's default voice, with their sha256."""
        text = open(os.path.join(ENGINE, "tools", "env_setup.sh"), encoding="utf-8").read()
        listed = {tuple(ln.split()) for ln in text.split("<<'MODELS'\n")[1].split("\nMODELS")[0].splitlines()}
        self.assertEqual(listed, {(lang, name, f["sha256"], f["from"]) for lang in speak.SPEC["languages"]
                                  for name, f in speak.voice_model(lang)[1]["files"].items()})


if __name__ == "__main__":
    unittest.main()
