"""A page the paper fetched in its own way: accepted only for a site the reader said yes to, then read like any other."""
import contextlib
import io
import json
import os
import sys
import time
import unittest
from unittest import mock

from common import ENGINE, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import fetch  # noqa: E402

SITE, LIST, ITEM = "club.example.org", "https://club.example.org/news", "https://www.club.example.org/news/kiln"
BODY = "<p>The pottery club opened its new kiln on Sunday. It holds forty bowls and a few large vases, the club says.</p>" * 6
PAGE = f"<html><head><title>A new kiln</title></head><body><article><h1>A new kiln</h1>{BODY}</article></body></html>"
INDEX = f"<html><head><title>News</title></head><body>{BODY}<a href='/news/kiln'>The pottery club opens its new kiln to everyone</a></body></html>"


class Paper(unittest.TestCase):
    def setUp(self):
        self.home = tmp_home(self)
        self.work = os.path.join(self.home, ".work")
        self.say("yes")

    def say(self, decision, **more):
        p = os.path.join(self.home, "sources.json")
        d = json.load(open(p))
        d["sources"] = [{"id": "source:club", "name": "Club", "kind": "page", "url": LIST, "status": "active"}]
        d["sites"] = [{"site": SITE, "wants": "a note", "decision": decision, "from": "setup, 2027-01-01", "how": "by hand", **more}] if decision else []
        json.dump(d, open(p, "w"))

    def fetch(self, *args, **env):
        return run("fetch.py", *args, home=self.home, env={"MORNING_FOLD_WORK": self.work, **env})

    def hand_in(self, url, text, *final, encoding="utf-8", **env):
        p = os.path.join(self.home, "page.html")
        with open(p, "w", encoding=encoding) as f:
            f.write(text)
        r = self.fetch("hand-in", url, p, *final, **env)
        return r.returncode, json.loads(r.stdout)


class HandIn(Paper):
    def test_only_with_the_readers_yes(self):
        for decision in (None, "no"):
            self.say(decision)
            code, r = self.hand_in(ITEM, PAGE)
            self.assertEqual((code, r["ok"]), (1, False), decision)
        self.say("yes")
        for other in ("https://example.org/news", "https://notclub.example.org/x", "https://club.example.org.example.com/x"):
            self.assertEqual(self.hand_in(other, PAGE)[0], 1, other)
        self.assertEqual(self.hand_in(ITEM, PAGE, FOLD_ROLE="reporter")[0], 1)
        self.assertFalse(os.path.exists(os.path.join(self.work, "handed_in")))
        self.assertEqual(self.hand_in(ITEM, PAGE)[0], 0)

    def test_a_refusal_is_not_the_page(self):
        for text in ("", "<html><title>Access denied</title><body>" + BODY + "</body></html>", "<html><body>Please introduce yourself.</body></html>"):
            self.assertEqual(self.hand_in(ITEM, text)[0], 1, text[:40])
        self.assertEqual(self.hand_in(ITEM, PAGE.replace("A new kiln</title>", "Open day after a missed security check</title>").replace(BODY, BODY * 3))[0], 0)
        self.assertEqual((self.fetch("hand-in", ITEM).returncode, self.fetch("hand-in", ITEM, "/no/such/file").returncode), (1, 1))

    def test_the_list_says_what_to_fetch(self):
        run("graph.py", "seed", "--no-embed", home=self.home)
        r = json.loads(self.fetch("hand-in").stdout)
        self.assertEqual(([s["site"] for s in r["sites"]], r["due"]), ([SITE], [{"source": "source:club", "url": LIST}]))
        self.say("no")
        self.assertEqual(json.loads(self.fetch("hand-in").stdout), {"sites": [], "due": []})


class Read(Paper):
    """In this process, where a request to the web fails the test."""
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(fetch.paths, "WORK", self.work), mock.patch.object(fetch.paths, "HOME", self.home),
                  mock.patch.dict(sys.modules, {"requests": mock.Mock(get=mock.Mock(side_effect=AssertionError("asked the web")))})):
            p.start()
            self.addCleanup(p.stop)

    def test_a_handed_in_list_is_read_like_any_other(self):
        self.assertEqual(self.hand_in(LIST, INDEX)[0], 0)
        r = fetch.fetch_source({"id": "source:club", "props": {"url": LIST + "/"}}, set())
        self.assertEqual((r["ok"], r["mode"], r["handed_in"]), (True, "page", True))
        self.assertIn(LIST + "/kiln", [i["url"] for i in r["new_items"]])

    def test_a_page_that_no_longer_counts(self):
        def yesterday():
            os.utime(fetch.handed_path(LIST), (time.time() - 13 * 3600,) * 2)
        for what in (yesterday, lambda: self.say("no"), lambda: self.hand_in(LIST, "")):      # old; the reader said no since; a refusal came after it
            self.say("yes")
            self.assertEqual(self.hand_in(LIST, INDEX)[0], 0)
            self.assertTrue(fetch.get(LIST).handed_in)
            what()
            with self.assertRaisesRegex(AssertionError, "asked the web"):
                fetch.get(LIST)

    def test_links_start_where_the_redirects_ended(self):
        self.hand_in(LIST, INDEX.replace("/news/kiln", "kiln"), LIST + "/2027/")
        r = fetch.fetch_source({"id": "source:club", "props": {"url": LIST}}, set())
        self.assertEqual([i["url"] for i in r["new_items"]], [LIST + "/2027/kiln"])

    def test_umlauts_without_a_declared_charset(self):
        self.hand_in(LIST, INDEX.replace("to everyone", "für große Töpfe"), encoding="latin-1")
        self.assertIn("für große Töpfe", fetch.get(LIST).text)

    @unittest.skipUnless(__import__("importlib.util").util.find_spec("trafilatura"), "needs trafilatura")
    def test_its_quotes_can_be_checked(self):
        self.hand_in(ITEM, PAGE)
        with mock.patch.object(fetch.graph, "TEXT_CACHE", os.path.join(self.work, "text")), \
                mock.patch.object(fetch.graph, "archive_path", lambda u: os.path.join(self.home, "archive", "x.txt.gz")), \
                contextlib.redirect_stdout(io.StringIO()) as o:
            fetch.cmd_article([ITEM])
            r = json.loads(o.getvalue())[0]
            self.assertEqual((r["ok"], r["handed_in"]), (True, True))
            self.assertIn("opened its new kiln", open(fetch.graph.text_path(ITEM)).read())

    def test_a_refusal_comes_with_the_sites_words(self):
        says = "<html><title>403</title><script>x</script><body><h1>Members only</h1><p>Please introduce yourself &amp; your club.</p></body></html>"
        for code, words in ((403, "Members only Please introduce yourself & your club."), (401, "Members only Please introduce yourself & your club."), (404, None), (500, None)):
            with mock.patch.object(fetch, "get", lambda u: fetch.Resp(u, code, says)):
                r = fetch.fetch_source({"id": "source:club", "props": {"url": LIST}}, set())
            self.assertEqual((r["ok"], r["error"], r.get("site_says")), (False, f"HTTP {code}", words))


class Check(unittest.TestCase):
    def test_the_entry(self):
        home = tmp_home(self)
        p = os.path.join(home, "sources.json")
        ok = {"site": "example.org", "wants": "a note", "decision": "yes", "from": "reply:x, 2027-01-01", "how": "by hand"}
        d = json.load(open(p))
        for bad in ({"site": "https://example.org/x"}, {"site": "www.example.org"}, {"decision": None}, {"decision": "maybe"}, {"how": ""}, {"from": None}):
            json.dump({**d, "sites": [{**ok, **bad}]}, open(p, "w"))
            r = json.loads(run("instance.py", "check", home=home).stdout)
            self.assertTrue([x for x in r["problems"] if "sites[0]" in x], bad)
        for good in ([ok], [{**ok, "decision": "no", "how": None}], []):
            json.dump({**d, "sites": good}, open(p, "w"))
            r = json.loads(run("instance.py", "check", home=home).stdout)
            self.assertFalse([x for x in r["problems"] if "sites[" in x], good)


if __name__ == "__main__":
    unittest.main()
