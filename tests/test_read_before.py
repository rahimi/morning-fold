"""What counts as read already: one page under two addresses, an article a reporter skipped, a redirect's short link."""
import contextlib
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

from common import ENGINE, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import fetch  # noqa: E402
import graph  # noqa: E402

STORED = "https://example.com/policy-desk/halcyon-glass-claims"     # an Article of the example paper
A, SHORT, WALL, LOOKED_UP = ("https://news.example.com/" + x for x in ("a", "node/12345", "wall", "looked-up"))


def archive(home, url):
    hx = graph.hashlib.sha1(url.encode()).hexdigest()
    os.makedirs(os.path.join(home, "archive", hx[:2]), exist_ok=True)
    with gzip.open(os.path.join(home, "archive", hx[:2], hx + ".txt.gz"), "wt") as f:
        f.write("text")


def log(home, name, reporters):
    with open(os.path.join(home, "runs", name + ".json"), "w") as f:
        json.dump({"reporters": reporters}, f)


class Key(unittest.TestCase):
    def test_two_links_to_one_page(self):
        for u in (A + "/", A + "#comments", A + "#comment-12", A + "?utm_source=x&utm_medium=rss", "http://www.News.example.com/a", A + "/?fbclid=1"):
            self.assertEqual(graph.url_key(u), graph.url_key(A), u)

    def test_two_pages_stay_two(self):
        for u in (A + "?id=7", A + "/b", A.replace("/a", "/A"), A + "#/route", A + "#June_2", "https://example.com/a", A + "?page=2&utm_source=x"):
            self.assertNotEqual(graph.url_key(u), graph.url_key(A), u)
        for x, y in ((A + "?id=7", A + "?id=8"), (A + "#June_2", A + "#June_1")):       # a page whose entries are its anchors
            self.assertNotEqual(graph.url_key(x), graph.url_key(y))

    def test_an_address_that_is_none_is_left_alone(self):
        for u in ("", "http://[broken", "episode-guid-123"):
            self.assertIsInstance(graph.url_key(u), str)


class Seen(unittest.TestCase):
    def setUp(self):
        self.home = tmp_home(self)

    def seen(self, *urls):
        return list(json.loads(run("graph.py", "seen", *urls, home=self.home, check=True).stdout).values())

    def test_a_stored_article_under_another_form(self):
        self.assertEqual(self.seen(STORED, STORED + "/", STORED + "?utm_source=x", STORED + "-2"), [True, True, True, False])

    def test_handed_to_a_reporter_and_read(self):
        for u in (A, SHORT, LOOKED_UP):
            archive(self.home, u)
        self.assertEqual(self.seen(A, SHORT), [False, False])            # no run log yet: a run that broke off reads it again
        log(self.home, "2026-03-02-issue", [{"agent": "reporter: batch A", "items": [graph.item_id(A), graph.item_id(WALL)],
                                             "skipped": [graph.item_id(A) + ": off the beats"]}])
        log(self.home, "2026-03-03-issue", [{"items": [graph.item_id(SHORT)]}])
        log(self.home, "2026-03-07-dreaming", [{"items": [graph.item_id(LOOKED_UP)]}])
        # the page that could not be read (no text) and the one looked up on a Saturday are still news
        self.assertEqual(self.seen(A, SHORT, WALL, LOOKED_UP), [True, True, False, False])

    def test_odd_run_logs_do_no_harm(self):
        for n, body in enumerate(("", "[]", '{"reporters": null}', '{"reporters": ["batch A"]}', '{"reporters": {"items": "x"}}')):
            with open(os.path.join(self.home, "runs", f"2026-03-1{n}-issue.json"), "w") as f:
                f.write(body)
        self.assertEqual(self.seen(STORED, A), [True, False])


class Sources(unittest.TestCase):
    """`sources` from feed to list, on a day after A was read and skipped."""

    def sources(self, listed, **source):
        home, work = tmp_home(self), tempfile.mkdtemp(prefix="fold-test-")
        self.addCleanup(shutil.rmtree, work, True)
        for u in (A, WALL + "x"):
            archive(home, u)
        log(home, "2026-03-02-issue", [{"items": [graph.item_id(A), graph.item_id(WALL)]}])
        nodes = {"source:x": {"id": "source:x", "type": "Source", "name": "X", "props": {"status": "active", "url": "https://news.example.com/", **source}},
                 "n": {"id": "n", "type": "Article", "name": "n", "props": {"url": STORED, "urls": ["https://example.com/old"]}}}
        self.first_seen, out = {"https://news.example.com/before": ["2026-01-01", str(fetch.datetime.date.today()), "source:x"]}, io.StringIO()
        day = str(fetch.datetime.date.today())
        items = [{"title": f"t{n}", "url": u, "published": p and day} for n, (u, p) in enumerate(listed)]
        with mock.patch.multiple(graph, ROOT=home, ARCHIVE=os.path.join(home, "archive"), GDIR=os.path.join(home, "graph"),
                                 load=lambda: (nodes, {}), save=lambda *a: None), \
                mock.patch.multiple(fetch, feed_items=lambda u: items, podcast_items=lambda s: [{**i, "kind": "podcast"} for i in items],
                                    get=lambda u: mock.Mock(status_code=200, url=u, text="", browser=False), page_links=lambda t, u: items,
                                    rank=lambda i, *a: i, load_first_seen=lambda: self.first_seen, save_first_seen=lambda *a: None), \
                mock.patch.object(fetch.paths, "work_dir", lambda: work), contextlib.redirect_stdout(out):
            fetch.cmd_sources([])
        r = json.loads(out.getvalue())
        return [i["url"] for i in r["top"]], r["read_and_skipped_before"]

    def test_a_feed_lists_only_what_is_still_to_read(self):
        new = "https://news.example.com/new"
        feed = [(u, True) for u in (STORED + "/", "https://example.com/old", A, WALL, new, new + "/", None)]
        self.assertEqual(self.sources(feed, feed="https://news.example.com/feed"), ([WALL, new], 1))

    def test_entries_that_are_anchors_of_one_page_stay_apart(self):
        feed = [(A + "-notes#June_2", True), (A + "-notes#June_1", True)]
        self.assertEqual(self.sources(feed, feed="https://news.example.com/feed"), ([u for u, _ in feed], 0))

    def test_a_listing_page_keeps_counting_a_skipped_link(self):
        self.assertEqual(self.sources([(A, False), ("https://news.example.com/b", False)]), (["https://news.example.com/b"], 1))
        self.assertIn(A, self.first_seen)          # still on its page: the source stays known, its next link is no backlog

    def test_a_transcribed_episode_still_waits_for_its_reporter(self):
        self.assertEqual(self.sources([(A, True), (STORED + "/", True)], kind="podcast"), ([A], 0))


if __name__ == "__main__":
    unittest.main()
