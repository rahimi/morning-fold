"""The vector cache is not committed: a search builds it when it is missing or behind, and a sync leaves it out."""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

from common import ENGINE

TOOLS = os.path.join(ENGINE, "tools")
# graph.py with a stand-in for the model: a vector per text, and a line in embedded.log per call
FAKE = """
import sys, os; sys.path.insert(0, %r)
import graph, numpy as np
def embed(texts, kind="passage"):
    if kind == "passage": open(os.path.join(graph.ROOT, "embedded.log"), "a").write("%%d\\n" %% len(texts))
    v = np.array([[1.0 + (ord(c) %% 7) for c in (t * 400)[:graph.DIMS]] for t in texts], dtype=np.float32)
    return v / np.linalg.norm(v, axis=1, keepdims=True)
graph.embed = embed
getattr(graph, "cmd_" + sys.argv[1])(sys.argv[2:])
""" % TOOLS
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "protocol.file.allow=always"]


def node(i, text="made up"):
    return json.dumps({"id": i, "type": "Company", "name": i, "text": text, "updated": "2030-01-01T00:00:00Z"}) + "\n"


class Vectors(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fold-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = pathlib.Path(self.tmp, "a")
        (self.home / "graph").mkdir(parents=True)
        self.write(node("acme") + node("bolt"))
        (self.home / "graph/edges.jsonl").write_text("")
        (self.home / "reader.md").write_text("---\nname: Kim\n---\n")

    def write(self, nodes, home=None):
        ((home or self.home) / "graph/nodes.jsonl").write_text(nodes)

    def env(self, home):
        return {**os.environ, "MORNING_FOLD_HOME": str(home)}

    def graph(self, *a):
        r = subprocess.run([sys.executable, "-c", FAKE, *a], env=self.env(self.home), capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def embedded(self):
        p = self.home / "embedded.log"
        return [int(x) for x in p.read_text().split()] if p.exists() else []

    def test_a_search_builds_a_missing_cache_once(self):
        self.assertEqual({r["id"] for r in self.graph("search", "something else")}, {"acme", "bolt"})
        self.graph("search", "something else")
        self.assertEqual(self.embedded(), [2])

    def test_a_search_embeds_only_what_a_merge_changed(self):
        self.graph("search", "x")
        self.write(node("acme", "a new text") + node("bolt") + node("cord"))
        self.assertIn("cord", {r["id"] for r in self.graph("search", "x")})
        self.assertEqual(self.embedded(), [2, 2])

    def test_reindex_new_leaves_a_current_cache_alone(self):
        self.assertEqual(self.graph("reindex", "--new"), {"embedded": 2})
        self.assertEqual(self.graph("reindex", "--new"), {"embedded": 0})
        self.assertEqual(self.graph("reindex"), {"embedded": 2})

    def test_a_current_cache_is_not_rewritten(self):
        self.write(node("bolt") + node("acme"))
        self.graph("search", "x")
        before = (self.home / "graph/vectors.npz").stat().st_mtime_ns
        self.write(node("acme") + node("bolt"))        # the same records in another order
        self.graph("reindex", "--new")
        self.assertEqual((self.home / "graph/vectors.npz").stat().st_mtime_ns, before)
        self.write(node("acme"))                        # a dropped record does change it
        self.graph("reindex", "--new")
        self.assertNotEqual((self.home / "graph/vectors.npz").stat().st_mtime_ns, before)

    def test_a_rebuild_cut_off_halfway_is_resumed(self):
        dies = FAKE.replace("graph.embed = embed", "graph.embed = embed; graph.SAVE_EVERY = 1").replace(
            "    v = np", "    if len(open(os.path.join(graph.ROOT, 'embedded.log')).readlines()) == 2: os._exit(9)\n    v = np", 1)
        r = subprocess.run([sys.executable, "-c", dies, "reindex"], env=self.env(self.home))
        self.assertEqual(r.returncode, 9)
        self.assertEqual(self.graph("reindex", "--new"), {"embedded": 1})

    def test_no_file_of_the_cache_is_ever_added_to_git(self):
        sys.path.insert(0, TOOLS)
        import instance
        self.git(self.home, "init", "-q")
        example = pathlib.Path(ENGINE, "examples/instance/.gitignore").read_text()
        for ignore in (instance.GITIGNORE, example):
            (self.home / ".gitignore").write_text(ignore)
            self.git(self.home, "check-ignore", "graph/vectors.npz")
            self.git(self.home, "check-ignore", "graph/vectors.123.tmp.npz")

    def test_a_second_search_waits_for_a_running_rebuild(self):
        slow = FAKE.replace("def embed(", "import time\ndef embed(").replace("    v = np", "    time.sleep(1 if kind == 'passage' else 0)\n    v = np", 1)
        ps = [subprocess.Popen([sys.executable, "-c", slow, *a], env=self.env(self.home), stdout=subprocess.DEVNULL)
              for a in (["search", "x"], ["search", "y"])]
        self.assertEqual([p.wait() for p in ps], [0, 0])
        self.assertEqual(self.embedded(), [2])

    def git(self, home, *a):
        r = subprocess.run([*GIT, "-C", str(home), *a], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def sync(self, home):
        who = {f"GIT_{r}_{k}": v for r in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@example.com"))}
        r = subprocess.run([sys.executable, os.path.join(TOOLS, "instance.py"), "sync"], capture_output=True, text=True,
                           env={**self.env(home), **who})
        return json.loads(r.stdout)

    def test_sync_merges_although_a_committed_cache_was_rebuilt(self):
        (self.home / "graph/vectors.npz").write_bytes(b"committed")
        self.git(self.home, "init", "-q", "-b", "main")
        self.git(self.home, "add", ".")
        self.git(self.home, "commit", "-qm", "start")
        self.git(self.tmp, "clone", "-q", "--bare", "a", "origin.git")
        self.git(self.tmp, "clone", "-q", "origin.git", "b")
        other = pathlib.Path(self.tmp, "b")
        self.write(node("acme") + node("bolt") + node("cord"), other)
        self.git(other, "commit", "-qam", "run")
        self.git(other, "push", "-q", "origin", "main")
        self.git(self.home, "remote", "add", "origin", self.tmp + "/origin.git")
        (self.home / "graph/vectors.npz").write_bytes(b"rebuilt")
        res = self.sync(self.home)
        self.assertEqual((res["merged"], res["conflicts"]), (["origin/main"], []))
        (self.home / "reader.md").write_text("a real change\n")
        self.assertIn("commit first", self.sync(self.home)["conflicts"][0]["paths"][0])

    def test_sync_leaves_out_a_cache_an_older_clone_still_commits(self):
        cache = self.home / "graph/vectors.npz"
        cache.write_bytes(b"old")
        self.git(self.home, "init", "-q", "-b", "main")
        self.git(self.home, "add", ".")
        self.git(self.home, "commit", "-qm", "start")
        self.git(self.tmp, "clone", "-q", "--bare", "a", "origin.git")
        self.git(self.tmp, "clone", "-q", "origin.git", "b")
        old = pathlib.Path(self.tmp, "b")
        self.git(self.home, "remote", "add", "origin", self.tmp + "/origin.git")
        self.git(self.home, "fetch", "-q")
        # this clone stops committing the cache; the other one still does, and adds a company
        self.git(self.home, "rm", "-q", "--cached", "graph/vectors.npz")
        (self.home / ".gitignore").write_text("graph/vectors.npz\ngraph/.lock\n")
        self.git(self.home, "add", ".gitignore")
        self.git(self.home, "commit", "-qm", "untrack")
        self.write(node("acme") + node("bolt") + node("cord"), old)
        (old / "graph/vectors.npz").write_bytes(b"theirs")
        self.git(old, "commit", "-qam", "run")
        self.git(old, "push", "-q", "origin", "main")
        res = self.sync(self.home)
        self.assertEqual((res["merged"], res["conflicts"]), (["origin/main"], []))
        self.assertEqual(self.git(self.home, "ls-files", "graph"), "graph/edges.jsonl\ngraph/nodes.jsonl")
        self.assertEqual(self.git(self.home, "status", "--porcelain"), "")
        self.assertIn('"cord"', (self.home / "graph/nodes.jsonl").read_text())


if __name__ == "__main__":
    unittest.main()
