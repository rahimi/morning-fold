"""sync_snippets.py: the templates carry the snippets verbatim, syncing is idempotent, an old override gets the player,
the reply box says what became of a reply."""
import json
import os
import re
import shutil
import subprocess
import unittest

from common import ENGINE, run, tmp_home

SITE = os.path.join(ENGINE, "site")
TEMPLATES = ("issue_template.html", "week_template.html")


def body(snippet):
    return open(os.path.join(SITE, snippet), encoding="utf-8").read().split("\n", 1)[1].strip()


def block(html, mark):
    return re.findall(rf"<!-- {mark}:start -->\n(.*?)\n<!-- {mark}:end -->", html, re.S)


class Snippets(unittest.TestCase):
    def test_engine_templates_are_in_sync(self):
        for t in TEMPLATES:
            html = open(os.path.join(SITE, t), encoding="utf-8").read()
            self.assertEqual(block(html, "REPLY"), [body("desk_snippet.html")], t)
            self.assertEqual(block(html, "AUDIO"), [body("audio_snippet.html")], t)

    def test_player_has_its_own_controls(self):
        player = body("audio_snippet.html")
        self.assertNotRegex(player, r"<audio[^>]*\bcontrols\b")
        self.assertRegex(player, r'<input type="range"[^>]*aria-label=')
        for action in ("play", "pause", "seekbackward", "seekforward", "seekto"):
            self.assertIn(f"on('{action}'", player)
        self.assertIn('"gone":', player)                                    # an expired episode says so, in both languages

    def test_arrow_keys_turn_pages_only_outside_inputs(self):
        tpl = open(os.path.join(SITE, "issue_template.html"), encoding="utf-8").read()
        nav = tpl[tpl.index("addEventListener('keydown'"):]
        self.assertLess(nav.index("closest('input,textarea')) return;"), nav.index("next.click()"))

    def test_instance_sync_is_idempotent_and_adds_the_player_to_an_old_override(self):
        home = tmp_home(self)
        site = os.path.join(home, "site")
        for t in TEMPLATES:
            html = open(os.path.join(SITE, t), encoding="utf-8").read()
            html = re.sub(r"\n<!-- AUDIO:start -->.*?<!-- AUDIO:end -->", "", html, flags=re.S)   # as before 0.4.0
            open(os.path.join(site, t), "w", encoding="utf-8").write(html)
        run("sync_snippets.py", "--instance", home=home, check=True)
        first = {t: open(os.path.join(site, t), encoding="utf-8").read() for t in TEMPLATES}
        run("sync_reply.py", "--instance", home=home, check=True)                                 # the old name
        for t in TEMPLATES:
            self.assertEqual(open(os.path.join(site, t), encoding="utf-8").read(), first[t], t)
            self.assertEqual(len(block(first[t], "AUDIO")), 1, t)
        cover = first["issue_template.html"]
        self.assertLess(cover.index('class="dateline"'), cover.index("<!-- AUDIO:start -->"))

    def test_broken_markers_stop_the_sync_and_nothing_is_written(self):
        for bad, mark in (("<!-- AUDIO:end -->", "AUDIO"), ("<!-- REPLY:start -->", "REPLY")):
            home = tmp_home(self)
            site = os.path.join(home, "site")
            for t in TEMPLATES:
                shutil.copy(os.path.join(SITE, t), site)
            week = os.path.join(site, "week_template.html")
            broken = open(week, encoding="utf-8").read().replace(bad, "", 1)
            open(week, "w", encoding="utf-8").write(broken)
            issue = os.path.join(site, "issue_template.html")
            open(issue, "a", encoding="utf-8").write("\n<!-- untouched -->\n")       # synced first, if anything were written
            before = open(issue, encoding="utf-8").read()
            r = run("sync_snippets.py", "--instance", home=home)
            self.assertEqual(r.returncode, 1, mark)
            self.assertIn("week_template.html", r.stderr)
            self.assertIn(f"the {mark} markers are broken", r.stderr)
            self.assertEqual(open(week, encoding="utf-8").read(), broken)
            self.assertEqual(open(issue, encoding="utf-8").read(), before)


# Just enough of a page for the snippet's script: the reply box, the owner, and a database whose `add` waits for the test.
PAGE = """
const el = () => ({ childElementCount: 0, textContent: '', value: '', on: {}, style: {}, setAttribute() {}, append() {}, replaceChildren() {},
  querySelector: () => el(), addEventListener(k, f) { this.on[k] = f; } });
const ids = { 'reply': el(), 'reply-text': el(), 'reply-send': el(), 'reply-status': el(), 'reply-log': el() };
let settle, sent = [];
const col = { add: d => { sent.push(d); return new Promise((ok, no) => { settle = { ok, no }; }); },
  orderBy: () => col, limit: () => col, onSnapshot: f => f({ metadata: {}, docs: [] }) };
globalThis.window = globalThis;
globalThis.document = { readyState: 'complete', getElementById: i => ids[i] || null, createElement: el, querySelectorAll: () => [],
  querySelector: q => ({ content: { 'meta[name="fold:edition"]': '2030-01-07', 'meta[name="fold:lang"]': LANG }[q] || '' }) };
globalThis.claude = { use: async n => n === 'db' ? { collection: () => col } : { isOwner: async () => true } };
const tick = () => new Promise(r => setTimeout(r, 5));
(async () => {
  SCRIPT
  await tick();
  const text = ids['reply-text'], send = ids['reply-send'], said = [];
  for (const end of ['no', 'ok']) {
    text.value = ' More on glass claims ';
    send.on.click(); await tick(); said.push(ids['reply-status'].textContent);
    settle[end](new Error('offline')); await tick();
    said.push(ids['reply-status'].textContent, text.value, send.disabled);
  }
  console.log(JSON.stringify({ sent, said }));
  process.exit(0);
})();
"""


@unittest.skipUnless(shutil.which("node"), "needs node")
class ReplyBox(unittest.TestCase):
    def test_sending_a_reply_says_how_it_went(self):
        script = re.search(r"<script>\n(.*?)</script>", body("desk_snippet.html"), re.S).group(1)
        shown = {}
        for lang in ("en", "de"):
            js = PAGE.replace("LANG", json.dumps(lang)).replace("SCRIPT", script)
            r = subprocess.run(["node", "-"], input=js, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)
            got = json.loads(r.stdout)
            sending, failed, kept, off, again, done, left, _ = got["said"]
            self.assertEqual([(d["text"], d["edition"], d["status"]) for d in got["sent"]], [("More on glass claims", "2030-01-07", "new")] * 2)
            self.assertEqual((kept, off, left), (" More on glass claims ", False, ""))       # a failed reply stays and can be sent again
            shown[lang] = (sending, failed, done)
            self.assertTrue(all(isinstance(x, str) and x for x in shown[lang]), shown)       # never an empty line
            self.assertEqual((len(set(shown[lang])), again), (3, sending))
        self.assertFalse(set(shown["en"]) & set(shown["de"]), shown)                          # in the paper's language


class OldReplySnippet(unittest.TestCase):
    def test_a_custom_reply_snippet_stops_the_sync(self):
        home = tmp_home(self)
        site = os.path.join(home, "site")
        shutil.copy(os.path.join(SITE, "issue_template.html"), site)
        before = open(os.path.join(site, "issue_template.html"), encoding="utf-8").read()
        open(os.path.join(site, "reply_snippet.html"), "w").write("<!-- mine -->\n<p>custom</p>\n")
        r = run("sync_snippets.py", "--instance", home=home)
        self.assertEqual(r.returncode, 1)
        self.assertIn("desk_snippet.html", r.stderr)
        self.assertEqual(open(os.path.join(site, "issue_template.html"), encoding="utf-8").read(), before)


if __name__ == "__main__":
    unittest.main()
