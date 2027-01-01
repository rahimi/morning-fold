"""tools/replay.py and replay mode: a past day rebuilt and replayed from git and the archive, the live instance untouched."""
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

from common import copy_engine, run, tmp_home

DAY = "2030-01-07"
READ = "https://example.com/policy-desk/corvane-renewal"         # read on the day: an Article and an archived text
FIRST = "https://example.com/risk-ledger/undated-note"           # an undated link first seen that day, never read
OLD = "https://example.com/risk-ledger/older-note"               # first seen days before: not that day's item


def item(url):
    return hashlib.sha1(url.encode()).hexdigest()[:12]


class Replay(unittest.TestCase):
    def setUp(self):
        """A fictional instance in git: a commit the day's run found (with a reader's page URL), the run's commit,
        and a later commit; the scratch folders live outside it."""
        self.history()

    def history(self, pin=None):
        self.home = tmp_home(self)
        self.up = os.path.dirname(self.home)
        rp = os.path.join(self.home, "reader.md")
        text = open(rp).read()
        self.assertIn('artifact_url: ""', text)
        open(rp, "w").write(text.replace('artifact_url: ""', 'artifact_url: "https://claude.ai/artifact/fictional"'))
        self.git("init", "-q")
        if pin:     # the engine the instance pinned, as a submodule's gitlink
            self.git("add", "-A")
            self.git("update-index", "--add", "--cacheinfo", f"160000,{pin},engine")
        self.commit("the instance before the day", "2030-01-06T12:00:00Z", add=not pin)
        self.before = self.git("rev-parse", "HEAD")
        with open(os.path.join(self.home, "graph", "nodes.jsonl"), "a") as f:
            f.write(json.dumps({"id": "article:corvane-renewal", "type": "Article", "name": "Corvane renews its glass cover",
                                "props": {"url": READ, "source": "source:policy-desk", "published": DAY}}) + "\n")
        h = hashlib.sha1(READ.encode()).hexdigest()
        os.makedirs(os.path.join(self.home, "archive", h[:2]), exist_ok=True)
        with gzip.open(os.path.join(self.home, "archive", h[:2], h + ".txt.gz"), "wt") as g:
            g.write("Corvane Insurance Group renewed its glass cover on 7 January.")
        json.dump({FIRST: [DAY, DAY, "source:risk-ledger"], OLD: ["2030-01-02", DAY, "source:risk-ledger"]},
                  open(os.path.join(self.home, "data", "first_seen.json"), "w"))
        json.dump({"kind": "issue", "start": f"{DAY}T05:00:00Z", "sources": {"after_folding": 40}},
                  open(os.path.join(self.home, "runs", f"{DAY}-issue.json"), "w"))
        self.commit(f"Issue {DAY}", f"{DAY}T05:40:00Z")
        self.after = self.git("rev-parse", "HEAD")
        open(os.path.join(self.home, "notes.md"), "w").write("a later day\n")
        self.commit("later", "2030-01-08T05:40:00Z")
        self.head = self.git("rev-parse", "HEAD")

    def git(self, *a):
        return subprocess.run(["git", "-C", self.home, *a], capture_output=True, text=True, check=True).stdout.strip()

    def commit(self, msg, at, add=True):
        env = {**os.environ, "GIT_AUTHOR_DATE": at, "GIT_COMMITTER_DATE": at}
        if add:
            subprocess.run(["git", "-C", self.home, "add", "-A"], check=True)
        subprocess.run(["git", "-C", self.home, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", msg],
                       check=True, env=env)

    def replay(self, *args):
        r = run("replay.py", *args, home=self.home)
        return r.returncode, json.loads(r.stdout)

    def untouched(self):
        self.assertEqual((self.git("rev-parse", "HEAD"), self.git("status", "--porcelain")), (self.head, ""))

    def test_inputs_rebuild_the_brief_and_what_is_left_of_the_item_list(self):
        out = os.path.join(self.up, "in")
        code, r = self.replay("inputs", DAY, "--out", out)
        self.assertEqual(code, 0, r)
        self.assertEqual((r["before"], r["after"], r["now"]), (self.before, self.after, f"{DAY}T05:00:00Z"))
        self.assertEqual(r["files"], {"brief.json": "rebuilt by engine current", "items.json": "rebuilt: read and first seen only",
                                      "draft.md": "missing", "draft-2.md": "missing", "my_read_before.txt": "missing"})
        self.assertEqual({k: v for k, v in r["items"].items() if k != "missing"},
                         {"read": 1, "read_archived": 1, "first_seen": 1, "ranked_in_run_log": 40})
        brief = json.load(gzip.open(os.path.join(out, "brief.json.gz")))
        self.assertEqual((brief["today"], brief["reader"]["file"]), (DAY, "reader.md"))      # the day's clock, no temp path
        items = json.load(gzip.open(os.path.join(out, "items.json.gz")))
        self.assertEqual([(i["id"], i["rebuilt"], i["archived"]) for i in items],
                         [(item(READ), "read", True), (item(FIRST), "first_seen", False)])
        again = os.path.join(self.up, "again")
        self.replay("inputs", DAY, "--out", again)
        for n in ("brief.json.gz", "items.json.gz"):      # deterministic: the same bytes every time
            self.assertEqual(open(os.path.join(out, n), "rb").read(), open(os.path.join(again, n), "rb").read())
        self.untouched()

    def test_kept_inputs_are_copied_as_they_are(self):
        d = os.path.join(self.home, "runs", f"{DAY}-issue-inputs")
        os.makedirs(d)
        kept = gzip.compress(b'[{"url": "fictional"}]', 9, mtime=0)
        open(os.path.join(d, "items.json.gz"), "wb").write(kept)
        open(os.path.join(d, "draft-2.md.gz"), "wb").write(gzip.compress(b"the changed draft\n", 9, mtime=0))
        self.commit("kept inputs", "2030-01-08T06:00:00Z")
        self.head = self.git("rev-parse", "HEAD")
        out = os.path.join(self.up, "in")
        code, r = self.replay("inputs", DAY, "--out", out)
        self.assertEqual((r["files"]["items.json"], "items" in r), ("kept", False))
        self.assertEqual(open(os.path.join(out, "items.json.gz"), "rb").read(), kept)
        self.assertEqual((r["files"]["draft-2.md"], r["files"]["draft.md"]), ("kept", "missing"))      # a second draft is its own file
        copy = os.path.join(self.up, "copy")
        self.replay("prepare", DAY, "--out", copy)
        self.assertEqual(open(os.path.join(copy, ".work", "draft-2.md")).read(), "the changed draft\n")
        self.untouched()

    def test_prepare_makes_an_isolated_copy_of_the_day_that_reads_only_the_archive(self):
        inputs = os.path.join(self.up, "in")
        self.replay("inputs", DAY, "--out", inputs)
        out = os.path.join(self.up, "copy")
        code, r = self.replay("prepare", DAY, "--out", out, "--inputs", inputs)
        self.assertEqual(code, 0, r)
        stamp = json.load(open(os.path.join(out, "replay.json")))
        self.assertEqual((stamp["before"], stamp["archive_from"], stamp["inputs"]["items.json"]),
                         (self.before, self.after, "rebuilt: read and first seen only"))
        g = lambda *a: subprocess.run(["git", "-C", out, *a], capture_output=True, text=True).stdout.strip()
        self.assertEqual((g("remote"), g("rev-parse", "HEAD")), ("", self.before))      # nothing to push to; the day before
        self.assertNotIn("article:corvane-renewal", open(os.path.join(out, "graph", "nodes.jsonl")).read())
        self.assertFalse(os.path.exists(os.path.join(out, "notes.md")))                  # nothing from later days
        self.assertIn('artifact_url: ""', open(os.path.join(out, "reader.md")).read())    # never the reader's page
        eng = os.path.join(out, "engine")       # a throwaway copy of the engine, never a link to it
        self.assertFalse(os.path.islink(eng))
        self.assertTrue(os.path.realpath(eng).startswith(os.path.realpath(out) + os.sep))
        self.assertTrue(os.path.exists(os.path.join(eng, "tools", "replay.py")))
        self.assertEqual(subprocess.run(["git", "-C", out, "status", "--short"], capture_output=True).returncode, 0)
        env = r["env"]
        upd = run("instance.py", "update", home=out, env=env)
        self.assertEqual((upd.returncode, json.loads(upd.stdout)["reason"]),
                         (1, "replay: the engine is not updated in a replay copy"))
        art = json.loads(run("fetch.py", "article", READ, "https://example.com/not-archived", home=out, env=env).stdout)
        self.assertEqual([(a["ok"], a.get("replay")) for a in art], [(True, True), (False, None)])
        self.assertIn("renewed its glass cover", open(art[0]["text_file"]).read())     # cached for the quote check
        self.assertIn("error", json.loads(run("fetch.py", "check", "https://example.com/", home=out, env=env).stdout))
        ep = json.loads(run("fetch.py", "transcribe", READ, home=out, env=env).stdout)["episodes"][0]
        self.assertEqual((ep["ok"], ep["transcript"]), (True, "archive"))
        src = json.loads(run("fetch.py", "sources", home=out, env=env).stdout)
        self.assertEqual((src["replay"], [i["id"] for i in src["top"]]), (DAY, [item(READ), item(FIRST)]))
        self.assertEqual(json.loads(run("graph.py", "brief", home=out, env=env).stdout)["today"], DAY)
        self.untouched()

    def test_prepare_refuses_a_folder_inside_the_instance_or_not_empty(self):
        code, r = self.replay("prepare", DAY, "--out", os.path.join(self.home, "replay"))
        self.assertEqual((code, "inside" in r["error"]), (1, True))
        full = tempfile.mkdtemp(dir=self.up)
        open(os.path.join(full, "x"), "w").close()
        self.assertIn("not an empty folder", self.replay("prepare", DAY, "--out", full)[1]["error"])
        self.assertIn("no commit adds", self.replay("inputs", "2030-01-09", "--out", os.path.join(self.up, "n"))[1]["error"])
        self.untouched()

    def test_the_brief_is_rebuilt_by_the_engine_the_instance_pinned_that_day(self):
        eng = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sha = subprocess.run(["git", "-C", eng, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        if not sha:
            self.skipTest("the engine is not a git checkout")
        self.history(pin=sha)
        r = self.replay("inputs", DAY, "--out", os.path.join(self.up, "in"))[1]
        self.assertEqual(r["files"]["brief.json"], f"rebuilt by engine {sha}")
        self.assertEqual(json.load(gzip.open(os.path.join(self.up, "in", "brief.json.gz")))["today"], DAY)

    def test_a_replay_signal_in_a_live_instance_is_ignored_with_a_warning(self):
        today = lambda env=None: run("graph.py", "brief", home=self.home, env=env)
        self.git("remote", "add", "origin", "https://example.com/fictional-instance.git")
        r = today({"MORNING_FOLD_REPLAY": "2030-02-03"})
        self.assertNotEqual(json.loads(r.stdout)["today"], "2030-02-03")
        self.assertIn("MORNING_FOLD_REPLAY) ignored: this repository has an origin remote", r.stderr)
        rj = os.path.join(self.home, "replay.json")
        json.dump({"date": "2030-02-03", "now": "2030-02-03T05:00:00Z"}, open(rj, "w"))
        self.assertNotEqual(json.loads(today().stdout)["today"], "2030-02-03")
        chk = json.loads(run("instance.py", "check", home=self.home).stdout)
        self.assertTrue(any("replay.json) ignored" in w for w in chk.get("warnings", [])), chk)
        self.git("remote", "remove", "origin")      # no remote, but replay.json names this folder as the live instance
        json.dump({"date": "2030-02-03", "live": self.home}, open(rj, "w"))
        self.assertIn("this is the live instance", today().stderr)
        os.remove(rj)
        self.assertIn("replay.json", open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                                    "tools", "instance.py")).read().split("GITIGNORE = ")[1].split('"""')[1])

    def test_fetch_ids_the_items_dates_by_the_replayed_day_and_resolves_no_name(self):
        code = ("import sys, json, socket; sys.path.insert(0, sys.argv[1]); import fetch\n"
                "try:\n    socket.getaddrinfo('example.com', 443); dns = 'resolved'\nexcept OSError as e:\n    dns = str(e)\n"
                "print(json.dumps([fetch.label([{'url': sys.argv[2]}]), str(fetch.day()), dns]))")
        tools = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
        env = {**os.environ, "MORNING_FOLD_HOME": self.home, "MORNING_FOLD_WORK": os.path.join(self.up, "work"),
               "MORNING_FOLD_REPLAY": "2030-02-03"}
        r = subprocess.run([sys.executable, "-c", code, tools, READ], env=env, capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout), [[{"url": READ, "id": item(READ)}], "2030-02-03",
                                                "replay: no network (a frozen day reads the archive only)"])

    def test_the_record_of_a_replayed_run_counts_from_the_replayed_start(self):
        out = os.path.join(self.up, "copy")
        env = self.replay("prepare", DAY, "--out", out)[1]["env"]
        fixture = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "transcript",
                               "a0000000-0000-4000-8000-000000000001.jsonl")
        json.dump({"stories": [{"id": "s1"}]}, open(os.path.join(out, "issues", f"{DAY}.json"), "w"))
        open(os.path.join(env["MORNING_FOLD_WORK"], "refusals.jsonl"), "w").write(
            json.dumps({"at": f"{DAY}T05:00:00Z", "item": item(READ), "source": "article:x"}) + "\n")
        later = 1893993000 + 10 ** 7      # written after the replayed start (a real replay's files always are)
        os.utime(os.path.join(env["MORNING_FOLD_WORK"], "refusals.jsonl"), (later, later))
        log = os.path.join(out, "runs", f"{DAY}-issue.json")
        json.dump({"kind": "issue", "start": "2099-01-01T00:00:00Z"}, open(log, "w"))     # the real clock's start
        run("usage.py", "--transcript", fixture, "--into", log, home=out, env=env)
        stamp = json.load(open(os.path.join(out, "replay.json")))["engine"]
        self.assertEqual(json.load(open(log))["manifest"]["engine"], {"version": stamp["version"], "sha": stamp["commit"]})
        chk = json.loads(run("instance.py", "check", home=out, env=env).stdout)
        self.assertTrue(any(w.startswith(f"replay: {DAY} active") for w in chk.get("warnings", [])), chk)
        self.assertEqual([x["item"] for x in json.load(open(log))["manifest"]["items"]["refusals"]], [item(READ)])

    def test_the_replay_variable_sets_the_clock(self):
        b = json.loads(run("graph.py", "brief", home=self.home, env={"MORNING_FOLD_REPLAY": "2030-02-03"}).stdout)
        self.assertEqual(b["today"], "2030-02-03")


if __name__ == "__main__":
    unittest.main()


class EngineCopies(unittest.TestCase):
    """An engine copy takes committed or tracked content only: never the work dir, data/ or a dangling link in them."""

    def fake(self, git):
        d = tempfile.mkdtemp(prefix="fold-fake-engine-")
        self.addCleanup(__import__("shutil").rmtree, d, True)
        eng = os.path.join(d, "engine")
        for f, text in (("tools/x.py", "x = 1\n"), (".work/notes.txt", "scratch\n"), ("data/cache.json", "{}\n")):
            os.makedirs(os.path.dirname(os.path.join(eng, f)), exist_ok=True)
            open(os.path.join(eng, f), "w").write(text)
        os.symlink(os.path.join(d, "gone"), os.path.join(eng, ".work", "voice-data"))        # dangling
        os.symlink(os.path.join(d, "gone"), os.path.join(eng, "tools", "stale-link"))
        if git:
            g = lambda *a: subprocess.run(["git", "-C", eng, "-c", "user.name=t", "-c", "user.email=t@example.com", *a],
                                          capture_output=True, check=True)
            g("init", "-q"), g("add", "tools/x.py"), g("commit", "-qm", "c")
        return d, eng

    def listing(self, root):
        return sorted(os.path.relpath(os.path.join(p, f), root) for p, _, fs in os.walk(root) for f in fs)

    def test_the_test_helper_copies_tracked_files_only(self):
        for git in (True, False):
            d, eng = self.fake(git)
            out = copy_engine(os.path.join(d, "copy"), src=eng)
            self.assertEqual(self.listing(out), ["tools/x.py"], git)

    def test_a_replay_copies_the_engine_without_its_work_dir_data_or_dangling_links(self):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
        import paths
        import replay
        for git in (True, False):
            d, eng = self.fake(git)
            old, paths.ENGINE = paths.ENGINE, eng
            try:
                sha = replay.copy_engine(os.path.join(d, "copy"))
            finally:
                paths.ENGINE = old
            self.assertEqual((self.listing(os.path.join(d, "copy")), bool(sha)), (["tools/x.py"], git))
