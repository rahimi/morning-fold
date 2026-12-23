"""site.py builds an issue from a pages file; check_issue.py accepts it and refuses broken ones."""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

from common import ENGINE, FIXTURES, copy_engine, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import check_issue  # noqa: E402


class Issue(unittest.TestCase):
    def build(self, pages):
        home = tmp_home(self)
        src, out = os.path.join(home, "pages.html"), os.path.join(home, "issue.html")
        open(src, "w", encoding="utf-8").write(pages)
        r = run("site.py", "template", "issue", "--body", src, "--date", "2026-03-04", "--out", out, home=home)
        return r, (open(out, encoding="utf-8").read() if r.returncode == 0 else "")

    def test_fixture_builds_and_passes(self):
        r, html = self.build(open(os.path.join(FIXTURES, "pages.html"), encoding="utf-8").read())
        self.assertEqual(r.returncode, 0, r.stderr)
        for tag, chunk in check_issue.pages_of(html):
            self.assertEqual(len(check_issue.REACT_RX.findall(chunk)), 1 if check_issue.READ_RX.search(chunk) else 0, tag)
        for m in ("REPLY", "AUDIO"):
            self.assertEqual(html.count(f"<!-- {m}:start -->"), 1)
        cover = check_issue.pages_of(html)[0][1]
        self.assertLess(cover.index('class="dateline"'), cover.index("<!-- AUDIO:start -->"))
        self.assertIn('<meta name="fold:telemetry" content="on">', html)
        self.assertEqual(check_issue.check(html, "2026-03-04")[0], [])
        self.assertTrue(html.startswith("<!DOCTYPE html>\n"), "the artifact server refuses a page that does not begin with a doctype")

    def test_duplicate_qid_is_refused(self):
        pages = open(os.path.join(FIXTURES, "pages.html"), encoding="utf-8").read().replace('data-qid="q2"', 'data-qid="q1"')
        r, _ = self.build(pages)
        self.assertNotEqual(r.returncode, 0)

    def test_old_override_still_builds_and_passes_with_a_warning(self):
        home = tmp_home(self)
        shutil.copy(os.path.join(FIXTURES, "issue_template_0.3.html"), os.path.join(home, "site", "issue_template.html"))
        with open(os.path.join(home, "reader.md"), encoding="utf-8") as f:
            text = f.read().replace("engine_feedback: issue", "engine_feedback: issue\ntelemetry: off", 1)
        open(os.path.join(home, "reader.md"), "w", encoding="utf-8").write(text)
        src, out = os.path.join(home, "pages.html"), os.path.join(home, "issue.html")
        shutil.copy(os.path.join(FIXTURES, "pages.html"), src)
        r = run("site.py", "template", "issue", "--body", src, "--date", "2026-03-04", "--out", out, home=home)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sync_snippets.py --instance", r.stderr)
        html = open(out, encoding="utf-8").read()
        self.assertIn('<meta name="fold:telemetry" content="off">', html)
        self.assertNotIn("AUDIO:start", html)
        c = run("check_issue.py", out, "2026-03-04", home=home)
        self.assertEqual(c.returncode, 0, c.stdout)
        self.assertIn("sync_snippets.py --instance", c.stderr)

    def test_a_broken_engine_template_fails_loudly(self):
        eng = os.path.join(tmp_home(self) + "-engine")
        copy_engine(eng, ("tools", "site", "model"))
        tpl = os.path.join(eng, "site", "issue_template.html")
        open(tpl, "w", encoding="utf-8").write(open(tpl, encoding="utf-8").read().replace("<!-- AUDIO:start -->", "<!-- AUDIO:strat -->"))
        r = subprocess.run([sys.executable, os.path.join(eng, "tools", "site.py"), "template", "issue"], capture_output=True,
                           text=True, env={**os.environ, "MORNING_FOLD_HOME": os.path.join(os.path.dirname(eng), "instance")})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("engine's own template", r.stderr)

    def test_a_half_migrated_override_fails_the_build(self):
        tpl = open(os.path.join(ENGINE, "site", "issue_template.html"), encoding="utf-8").read()
        old = open(os.path.join(FIXTURES, "issue_template_0.3.html"), encoding="utf-8").read()
        audio = re.search(r"<!-- AUDIO:start -->.*?<!-- AUDIO:end -->", tpl, re.S).group(0)
        for broken, why in ((tpl.replace("<!-- AUDIO:end -->", "", 1), "broken AUDIO markers"),
                            (tpl.replace(audio, ""), "AUDIO pair is not"),
                            (old.replace("</main>", audio + "\n</main>", 1), "desk block (data-desk) is not")):
            home = tmp_home(self)
            open(os.path.join(home, "site", "issue_template.html"), "w", encoding="utf-8").write(broken)
            r = run("site.py", "template", "issue", home=home)
            self.assertNotEqual(r.returncode, 0, why)
            self.assertIn(why, r.stderr)
            self.assertIn("issue_template.html", r.stderr)

    def test_half_an_audio_pair_fails_the_check(self):
        r, html = self.build(open(os.path.join(FIXTURES, "pages.html"), encoding="utf-8").read())
        self.assertTrue(check_issue.marker_problems(html.replace("<!-- AUDIO:end -->", "")))
        self.assertEqual(check_issue.marker_problems(html), [])

    def test_bars_survive_a_css_whitespace_change_in_an_override(self):
        home = tmp_home(self)
        tpl = open(os.path.join(ENGINE, "site", "issue_template.html"), encoding="utf-8").read().replace(".desk-opts{", ".desk-opts {")
        open(os.path.join(home, "site", "issue_template.html"), "w", encoding="utf-8").write(tpl)
        src, out = os.path.join(home, "pages.html"), os.path.join(home, "issue.html")
        shutil.copy(os.path.join(FIXTURES, "pages.html"), src)
        r = run("site.py", "template", "issue", "--body", src, "--date", "2026-03-04", "--out", out, home=home, check=True)
        self.assertNotIn("warning", r.stderr)
        self.assertEqual(open(out, encoding="utf-8").read().count('<div class="react"'), 1)

    def test_snippet_records_reading_only_when_the_page_says_on(self):
        desk = open(os.path.join(ENGINE, "site", "desk_snippet.html"), encoding="utf-8").read()
        self.assertIn("if(meta('telemetry')!=='on') return;", desk)

    def test_read_class_is_matched_as_a_token(self):
        for cls, hit in (("read", True), ("x read", True), ("read y", True), ("read-more", False), ("thread", False)):
            self.assertEqual(bool(check_issue.READ_RX.search(f'<div class="{cls}">')), hit, cls)

    def test_check_issue_help_prints_usage(self):
        r = run("check_issue.py", "--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("check_issue.py --week", r.stdout)
        r = run("check_issue.py", "no-such-page.html")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(r.stderr.strip(), "no such page file: no-such-page.html")

    def test_engine_template_flag_builds_past_a_broken_override_and_moves_nothing(self):
        home = tmp_home(self)
        tpl = os.path.join(home, "site", "issue_template.html")
        broken = open(os.path.join(ENGINE, "site", "issue_template.html"), encoding="utf-8").read().replace("<!-- AUDIO:end -->", "", 1)
        open(tpl, "w", encoding="utf-8").write(broken)
        src, out = os.path.join(home, "pages.html"), os.path.join(home, "issue.html")
        shutil.copy(os.path.join(FIXTURES, "pages.html"), src)
        r = run("site.py", "template", "issue", "--body", src, "--date", "2026-03-04", "--out", out, home=home)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("site/issue_template.html is broken", r.stderr)
        self.assertIn("--engine-template", r.stderr)
        self.assertNotIn("sync_snippets", r.stderr)
        run("site.py", "template", "issue", "--body", src, "--date", "2026-03-04", "--out", out, "--engine-template",
            home=home, check=True)
        self.assertEqual(check_issue.check(open(out, encoding="utf-8").read(), "2026-03-04")[0], [])
        self.assertEqual(open(tpl, encoding="utf-8").read(), broken)

    def test_question_rules(self):
        self.assertEqual(check_issue.question_problems([("q1", ["Yes", "No"])]), [])
        self.assertTrue(check_issue.question_problems([("q%d" % i, ["Yes"]) for i in range(4)]))
        self.assertTrue(check_issue.question_problems([("q1", list("abcde"))]))
        self.assertTrue(check_issue.question_problems([("", ["Yes"])]))

    def test_story_page_without_a_bar_fails_the_check(self):
        r, html = self.build(open(os.path.join(FIXTURES, "pages.html"), encoding="utf-8").read())
        broken = re.sub(r'<div class="react"[^>]*></div>', "", html)
        self.assertTrue(any("reaction bars" in p for p in check_issue.check(broken, "2026-03-04")[0]))


    def test_the_gate_refuses_what_could_run(self):
        """Fictional hostile markup copied into a page: each is refused; the clean page passes (no stripping first).
        The fixture pages are fictional; they carry no comment, since pages may hold only the template's own."""
        r, html = self.build(open(os.path.join(FIXTURES, "pages.html"), encoding="utf-8").read())
        self.assertEqual(check_issue.gate_problems(html), [])
        story = "<p>Corvane Insurance Group hired"
        for bad in ('<script>document.title="x"</script>', '<img src="x.png" onerror="go()">',
                    '<a href="java&#x73;cript:go()">a</a>', '<a href=" JaVa\tScRiPt:go()">a</a>',
                    '<a href="vbscript:go">a</a>', '<a href="data:text/html,hi">a</a>', '<iframe src="x"></iframe>',
                    '<div srcdoc="x"></div>', '<object data="x"></object>', '<embed src="x">', '<form></form>',
                    '<meta http-equiv="refresh" content="0">', '<base href="/">', '<link rel="x" href="y">',
                    '<style>p{}</style>', '<svg><animate attributeName="href" to="x"/></svg>',
                    '<svg><circle onload="go()"/></svg>', '<div style="background:url(x)">a</div>',
                    '<div style="width:expr\\65ssion(go())">a</div>', '<math><mi>x</mi></math>',
                    '<p>t<svg viewBox="0 0 10 10"><title><img src=x onerror=go()></title></svg></p>',
                    '<textarea><img src=x onerror=go()></textarea>',
                    '<!--><img src=x onerror=go()> -->', '<!---><img src=x onerror=go()> -->',
                    '<!-- a --!><img src=x onerror=go()> -->', '<![CDATA[ x ><img src=x onerror=go()> ]]>',
                    '<!-- a plain comment -->', '<?xml x?>', '<!doctype html>'):
            self.assertTrue(check_issue.gate_problems(html.replace(story, bad + story, 1)), bad)
        self.assertTrue(check_issue.gate_problems(html.replace("</main>", "</main>\n<script>go()</script>", 1)))
        ok = ('<img src="data:image/png;base64,AAAA" alt=""><a href="https://example.org/x">x</a><div style="margin:4px">y</div>'
              '<!-- In brief: items below the story bar, up to max_in_brief, one paragraph each; leave the page out when '
              'there are none. -->')                                   # a template comment copied verbatim is the template's
        self.assertEqual(check_issue.gate_problems(html.replace(story, ok + story, 1)), [])

    def test_a_forged_reply_block_in_the_pages_is_refused(self):
        """site.py keeps a REPLY block the pages bring along: only a block equal to the template's own is exempt."""
        pages = open(os.path.join(FIXTURES, "pages.html"), encoding="utf-8").read()
        self.assertIn("<!-- REPLY -->", pages)
        r, html = self.build(pages.replace("<!-- REPLY -->", "<!-- REPLY:start -->\n<script>go()</script>\n<!-- REPLY:end -->"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(any("not one of the template's" in p for p in check_issue.check(html, "2026-03-04")[0]))


class Language(unittest.TestCase):
    """The chrome the templates write themselves follows reader.md's language base: English and German, else English."""
    def tables(self, lang, kind):
        home = tmp_home(self)
        rd = os.path.join(home, "reader.md")
        text = re.sub(r"(?m)^language: .*$", f"language: {lang}", open(rd, encoding="utf-8").read(), count=1)
        open(rd, "w", encoding="utf-8").write(text)
        html = run("site.py", "template", kind, home=home, check=True).stdout
        self.assertIn(f'<meta name="fold:lang" content="{lang}">', html)
        return html, [json.loads(m) for m in re.findall(r"const T\s*=\s*(\{.*?\}\});", html, re.S)]

    def test_german_and_english_tables_match(self):
        for kind, n in (("issue", 3), ("week", 3)):
            html, tables = self.tables("de-AT", kind)
            self.assertEqual(len(tables), n, kind)                          # the page's own, the desk's, the player's
            for t in tables:
                self.assertEqual(sorted(t), ["de", "en"])
                self.assertEqual(sorted(t["de"]), sorted(t["en"]))
                if "kinds" in t["en"]:
                    self.assertEqual(sorted(t["de"]["kinds"]), sorted(t["en"]["kinds"]))
            self.assertIn("Antwort an die Redaktion", html)
            self.assertIn("split(/[-_]/)[0].toLowerCase()]||T.en", html.replace(" ", ""))
        html, tables = self.tables("en", "issue")
        self.assertIn('<button id="prev" type="button">← Back</button>', html)     # English as before
        self.assertIn("← Back", [t["en"].get("back") for t in tables])


class Week(unittest.TestCase):
    def test_week_page_with_questions_passes(self):
        home = tmp_home(self)
        tpl = run("site.py", "template", "week", home=home, check=True).stdout
        w = json.loads(re.search(r'<script type="application/json" id="week">(.*?)</script>', tpl, re.S).group(1))
        w.pop("sample")
        src, out = os.path.join(home, "week.json"), os.path.join(home, "week.html")
        json.dump(w, open(src, "w", encoding="utf-8"))
        run("site.py", "template", "week", "--json", src, "--date", "2026-03-01", "--out", out, home=home, check=True)
        week = open(out, encoding="utf-8").read()
        self.assertEqual(check_issue.check_week(week, "2026-03-01")[0], [])
        self.assertTrue(week.startswith("<!DOCTYPE html>\n"))
        old = re.sub(r"<!-- AUDIO:start -->.*?<!-- AUDIO:end -->", "", open(out, encoding="utf-8").read(), flags=re.S)
        self.assertEqual(check_issue.check_week(old, "2026-03-01")[0], [])          # an old override: a warning only
        w["sources"] = [{"title": "x", "url": " javascript:go()"}]
        json.dump(w, open(src, "w", encoding="utf-8"))
        run("site.py", "template", "week", "--json", src, "--date", "2026-03-01", "--out", out, home=home, check=True)
        self.assertTrue(any("not a web address" in p for p in check_issue.check_week(open(out, encoding="utf-8").read())[0]))
        w["sources"] = [{"title": "x", "url": "https://example.org/a"}, {"title": "y", "url": "#"}]
        w["questions"] = [{"qid": "q%d" % i, "text": "?"} for i in range(4)]
        json.dump(w, open(src, "w", encoding="utf-8"))
        run("site.py", "template", "week", "--json", src, "--date", "2026-03-01", "--out", out, home=home, check=True)
        self.assertTrue(any("at most 3" in p for p in check_issue.check_week(open(out, encoding="utf-8").read())[0]))


class DefaultLook(unittest.TestCase):
    """The default (mf) look: text tokens keep WCAG AA 4.5:1 on page and paper, light and dark; the widget's
    defaults are the issue template's colours."""
    TEXT = ("ink", "muted", "accent", "ok", "no", "results", "conference", "deadline", "other", "up", "down")

    @staticmethod
    def ratio(a, b):
        lum = lambda h: sum(w * ((c / 12.92) if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
                            for w, c in zip((0.2126, 0.7152, 0.0722), (int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))))
        hi, lo = sorted((lum(a), lum(b)), reverse=True)
        return (hi + 0.05) / (lo + 0.05)

    @staticmethod
    def tokens(name):
        css = open(os.path.join(ENGINE, "site", name), encoding="utf-8").read()
        block = lambda rx: dict(re.findall(r"--([a-z]+):(#[0-9a-f]{6})", re.search(rx, css, re.S).group(1)))
        return {"light": block(r":root\{(.*?)\}"), "dark": block(r':root\[data-theme="dark"\]\{(.*?)\}')}

    def test_contrast(self):
        for name in ("issue_template.html", "week_template.html"):
            for mode, t in self.tokens(name).items():
                for fg in (k for k in self.TEXT if k in t):
                    for bg in ("page", "paper"):
                        with self.subTest(name=name, mode=mode, fg=fg, bg=bg):
                            self.assertGreaterEqual(self.ratio(t[fg], t[bg]), 4.5)
                self.assertGreaterEqual(self.ratio(t["page"], t["accent"]), 4.5)   # button text on the accent

    def test_widget_defaults_match_the_issue(self):
        js = open(os.path.join(ENGINE, "site", "widget", "widget.js"), encoding="utf-8").read()
        default = re.search(r"const DEFAULT = (\{.*?\});", js, re.S).group(1)
        issue = self.tokens("issue_template.html")
        for tok, light, dark in re.findall(r'(\w+): \{ light: "(#\w+)", dark: "(#\w+)" \}', default):
            self.assertEqual((light.lower(), dark.lower()), (issue["light"][tok], issue["dark"][tok]), tok)


if __name__ == "__main__":
    unittest.main()
