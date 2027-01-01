"""instance.py sync on a clone without a branch (a detached HEAD): the run works on main, and no commit is lost."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

from common import run, tmp_home


class Detached(unittest.TestCase):
    def setUp(self):
        self.home = tmp_home(self)
        self.up = tempfile.mkdtemp(prefix="fold-test-")
        self.addCleanup(shutil.rmtree, self.up, True)
        self.git("init", "-q", "-b", "main"), self.git("config", "user.name", "t"), self.git("config", "user.email", "t@example.com")
        self.commit("first")
        self.git("clone", "-q", "--bare", ".", self.up + "/o.git")
        self.git("remote", "add", "origin", self.up + "/o.git"), self.git("fetch", "-q"), self.git("remote", "set-head", "origin", "main")

    def git(self, *a):
        return subprocess.run(["git", "-C", self.home, *a], check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, name):
        open(os.path.join(self.home, "runs", name + ".txt"), "w").close()
        self.git("add", "-A"), self.git("commit", "-qm", name)
        return self.git("rev-parse", "HEAD")

    def sync(self, *a):
        return json.loads(run("instance.py", "sync", *a, home=self.home, check=True).stdout)

    def test_it_goes_to_main_and_guards_the_push(self):
        self.git("checkout", "-q", "--detach")
        mine = self.commit("run")
        r = self.sync("--push")
        self.assertEqual((r["switched"]["from"], r["switched"]["to"], r["conflicts"], r["pushed"]), ("(detached)", "main", [], ["main"]))
        self.assertIn("guard", r["switched"])
        self.assertEqual((self.git("branch", "--show-current"), self.git("rev-parse", "HEAD"), self.git("rev-parse", "origin/main")), ("main", mine, mine))

    def test_without_a_local_main(self):
        self.git("checkout", "-q", "--detach"), self.git("branch", "-q", "-D", "main")
        self.sync()
        self.assertEqual(self.git("branch", "--show-current"), "main")

    def test_behind_the_local_main_nothing_is_dropped(self):
        old, new = self.git("rev-parse", "HEAD"), self.commit("newer")
        self.git("checkout", "-q", old)
        self.assertIn("switched", self.sync())
        self.assertEqual((self.git("branch", "--show-current"), self.git("rev-parse", "HEAD")), ("main", new))

    def apart(self, *names):
        """One commit only the local main has, one only HEAD has; names: the two files' names."""
        old, mine = self.git("rev-parse", "HEAD"), self.commit(names[0])
        self.git("checkout", "-q", old)
        return mine, self.commit(names[1])

    def holds(self, *commits, ref="HEAD"):
        return [subprocess.run(["git", "-C", self.home, "merge-base", "--is-ancestor", c, ref]).returncode == 0 for c in commits]

    def test_apart_from_the_local_main_both_are_joined_every_time(self):
        for n in "12":
            both = self.apart("on main " + n, "on no branch " + n)
            r = self.sync("--push")
            self.assertEqual((r["switched"]["to"], r["conflicts"], r["pushed"]), ("main", [], ["main"]))
            self.assertEqual((self.git("branch", "--show-current"), self.holds(*both), self.holds(*both, ref="origin/main")), ("main", [True] * 2, [True] * 2))

    def test_a_session_branch_keeps_the_local_mains_commits_too(self):
        both = self.apart("on main", "in the session")
        self.git("checkout", "-q", "-b", "claude/some-task-abc123")
        r = self.sync("--push")
        self.assertEqual((r["switched"]["from"], r["conflicts"], r["pushed"]), ("claude/some-task-abc123", [], ["main"]))
        self.assertEqual((self.git("branch", "--show-current"), self.holds(*both, ref="origin/main")), ("main", [True] * 2))

    def test_a_session_branch_ahead_of_main_moves_with_open_changes(self):
        self.git("checkout", "-q", "-b", "claude/some-task-abc123")
        head = self.commit("run")
        with open(os.path.join(self.home, "reader.md"), "a") as f:
            f.write("open")
        self.assertIn("switched", self.sync())
        self.assertEqual((self.git("branch", "--show-current"), self.git("rev-parse", "HEAD"), self.git("status", "--porcelain")), ("main", head, "M reader.md"))

    def test_graph_records_of_both_sides_are_kept(self):
        def record(name):
            with open(os.path.join(self.home, "graph", "nodes.jsonl"), "a") as f:
                f.write(json.dumps({"id": "company:" + name, "type": "Company", "name": name}) + "\n")
            return self.commit(name)
        old, mine = self.git("rev-parse", "HEAD"), record("aldmoor")
        self.git("checkout", "-q", old)
        head = record("zeltwick")
        self.assertIn("switched", self.sync())
        text = open(os.path.join(self.home, "graph", "nodes.jsonl")).read()
        self.assertEqual((self.holds(mine, head), "aldmoor" in text, "zeltwick" in text), ([True] * 2, True, True))

    def test_what_it_cannot_join_stays_and_is_named(self):
        def change(text):
            with open(os.path.join(self.home, "reader.md"), "a") as f:
                f.write(text)
            return self.commit(text)
        old, mine = self.git("rev-parse", "HEAD"), change("one")
        self.git("checkout", "-q", old)
        head = change("two")
        r = self.sync()
        self.assertNotIn("switched", r)
        self.assertEqual((r["conflicts"][0]["paths"], "git merge main" in r["conflicts"][0]["next"]), (["reader.md"], True))
        self.assertEqual((self.git("rev-parse", "HEAD"), self.git("rev-parse", "main"), self.git("status", "--porcelain")), (head, mine, ""))

    def test_open_changes_are_never_swept_into_the_join(self):
        mine, head = self.apart("on main", "on no branch")
        with open(os.path.join(self.home, "reader.md"), "a") as f:
            f.write("open")
        self.git("add", "reader.md")
        self.assertIn("commit first", self.sync()["conflicts"][0]["paths"][0])
        self.assertEqual((self.git("rev-parse", "HEAD"), self.git("diff", "--cached", "--name-only")), (head, "reader.md"))

    def test_git_in_the_middle_of_something_is_left_alone(self):
        self.git("checkout", "-q", "-b", "side"), self.commit("side")
        for n, where in enumerate((("--detach", "main"), ("-b", "claude/some-task-abc123", "main"))):
            self.git("checkout", "-q", *where), self.commit(f"here {n}")
            branch = self.git("branch", "--show-current")
            self.git("merge", "-q", "--no-commit", "--no-ff", "side")
            merging = self.git("rev-parse", "MERGE_HEAD")          # a switch would forget that this is a merge
            self.assertIn("MERGE_HEAD", self.sync()["conflicts"][0]["paths"][0])
            self.assertEqual((self.git("rev-parse", "MERGE_HEAD"), self.git("branch", "--show-current")), (merging, branch))
            self.git("merge", "--abort")
        self.git("checkout", "-q", "--detach")
        os.makedirs(os.path.join(self.home, ".git", "rebase-merge"))
        self.assertIn("rebase", self.sync()["conflicts"][0]["paths"][0])

    def test_the_engine_moves_with_the_switch(self):
        env = {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "protocol.file.allow", "GIT_CONFIG_VALUE_0": "always"}
        with mock.patch.dict(os.environ, env):
            eng = os.path.join(self.up, "eng")
            subprocess.run(["git", "init", "-q", eng], check=True)
            for v in "12":
                subprocess.run(["git", "-C", eng, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q", "--allow-empty", "-m", v], check=True)
            self.git("submodule", "--quiet", "add", eng, "engine")
            new = self.git("-C", "engine", "rev-parse", "HEAD")
            self.git("-C", "engine", "checkout", "-q", "HEAD~1")
            old = self.commit("old engine")
            self.git("-C", "engine", "checkout", "-q", new), self.commit("new engine")
            self.git("checkout", "-q", "--detach", old), self.git("submodule", "--quiet", "update", "engine")
            r = self.sync()
        self.assertEqual((r.get("engine_changed"), self.git("-C", "engine", "rev-parse", "HEAD"), self.git("status", "--porcelain")), (True, new, ""))

    def test_a_shallow_clone_whose_main_is_only_older(self):
        self.commit("second"), self.git("push", "-q", "origin", "main")
        old = self.git("rev-parse", "HEAD~1")
        d = os.path.join(self.up, "shallow")
        subprocess.run(["git", "clone", "-q", "--depth", "1", "file://" + self.up + "/o.git", d], check=True)
        g = lambda *a: subprocess.run(["git", "-C", d, *a], check=True, capture_output=True, text=True).stdout.strip()
        g("checkout", "-q", "--detach"), g("fetch", "-q", "--depth", "1", "origin", old), g("branch", "-f", "main", old)
        r = json.loads(run("instance.py", "sync", home=d, check=True).stdout)
        self.assertEqual((r["conflicts"], r["switched"]["to"], g("rev-parse", "main")), ([], "main", self.git("rev-parse", "HEAD")))

    def test_a_branch_of_the_readers_own_stays(self):
        self.git("checkout", "-q", "-b", "idea")
        self.assertNotIn("switched", self.sync())
        self.assertEqual(self.git("branch", "--show-current"), "idea")


if __name__ == "__main__":
    unittest.main()
