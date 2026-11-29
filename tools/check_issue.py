"""Structural check of an issue page before it is published.

    python3 tools/check_issue.py <page.html> [YYYY-MM-DD]
    python3 tools/check_issue.py --week <page.html> [YYYY-MM-DD]   the week-ahead page

Exits 1 with the problems listed when the page would render broken: content
outside the book (left over from the template), unbalanced sections, pages that
are not direct children of the book, a missing or duplicated reply block, a
duplicated audio block (a missing one, from a template override older than 0.4.0,
is only a warning), a story page (one with My read) without exactly one reaction
bar, letter questions
that break the rules (at most 3, unique qids, at most 4 options each), a wrong
edition date, the template's sample pages (data-sample) or unfilled
{{PLACEHOLDERS}} still in the page.
"""
import os
import re
import sys
from html.parser import HTMLParser

VOID = {"meta", "link", "br", "img", "input", "hr", "source", "wbr", "area", "base", "col", "embed", "track"}
WATCH = {"main", "section", "div", "ul", "ol", "li", "nav", "p"}


PAGE_RX = re.compile(r'<section\b[^>]*\bclass="[^"]*\bpage\b[^"]*"[^>]*>')
READ_RX = re.compile(r'class="(?:[^"]*\s)?read(?:\s[^"]*)?"')      # the class token read, not read-more
DESK = "data-desk"       # on the desk snippet's reply section: the reply block also wires reactions and questions
OLD = "this template has no AUDIO/desk block: run sync_snippets.py --instance to get reactions and audio"


def is_old(html):
    return not re.search(r"<!-- AUDIO:start -->.*?<!-- AUDIO:end -->", html, re.S) or DESK not in html


def marker_problems(html):
    """One REPLY marker pair; one AUDIO pair, or none in a page from an instance override without it (a warning).
    A half pair is always a problem."""
    p = []
    for mk in ("REPLY", "AUDIO"):
        a, b = html.count("<!-- %s:start -->" % mk), html.count("<!-- %s:end -->" % mk)
        if (a, b) != (1, 1) and not (mk == "AUDIO" and (a, b) == (0, 0)):
            p.append("%s markers: %d start, %d end; expected one pair" % (mk, a, b))
    return p
REACT_RX = re.compile(r'<div class="react"')


def pages_of(html):
    """[(opening tag, chunk up to the next page)] for every page section."""
    starts = list(PAGE_RX.finditer(html))
    return [(m.group(0), html[m.start():starts[k + 1].start() if k + 1 < len(starts) else len(html)])
            for k, m in enumerate(starts)]


def question_problems(qs):
    """qs: [(qid, [options])] -> rule breaks: at most 3 questions, unique non-empty qids, at most 4 options."""
    p = []
    if len(qs) > 3:
        p.append("%d questions in the letter, at most 3" % len(qs))
    ids = [q for q, _ in qs]
    if any(not q for q in ids) or len(set(ids)) != len(ids):
        p.append("question ids must be unique and non-empty, got %s" % ids)
    p += ["question %s has %d options, at most 4" % (q, len(o)) for q, o in qs if len(o) > 4]
    return p


def asks_of(html):
    """The letter's questions: every item of a list with class ask (scripts left out)."""
    qs = []
    html = re.sub(r"<script\b.*?</script>", "", html, flags=re.S)
    for ul in re.findall(r'<ul class="ask">(.*?)</ul>', html, re.S):
        for attrs in re.findall(r"<li\b([^>]*)>", ul):
            q = re.search(r'data-qid="([^"]*)"', attrs)
            o = re.search(r'data-options="([^"]*)"', attrs)
            qs.append((q.group(1) if q else "", [x for x in (o.group(1) if o else "Yes|No").split("|") if x.strip()]))
    return qs


class Walk(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.problems = [], []
        self.mains = self.pages = self.navs = 0
        self.closed_main = False
        self.after_main = []          # (tag or text) seen between </main> and <nav>
        self.edition = None

    def where(self):
        return "line %d" % self.getpos()[0]

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "meta" and a.get("name") == "fold:edition":
            self.edition = a.get("content")
        if self.closed_main and not self.navs and tag not in ("nav", "script", "style"):
            self.after_main.append("<%s> at %s" % (tag, self.where()))
        if tag == "main":
            self.mains += 1
        if tag == "nav":
            self.navs += 1
        if tag == "section" and "page" in (a.get("class") or "").split():
            self.pages += 1
            parent = self.stack[-1][0] if self.stack else None
            if parent is None:
                self.problems.append("page section %s at %s is outside the book: the main element with class book "
                                     "was closed early or never opened (rebuild with site.py template issue --body)"
                                     % (a.get("id"), self.where()))
            elif parent != "main":
                self.problems.append("page section %s at %s is inside <%s>, not directly in the book (an earlier "
                                     "element is not closed)" % (a.get("id"), self.where(), parent))
        if tag in WATCH:
            self.stack.append((tag, self.where()))

    def handle_endtag(self, tag):
        if tag in VOID or tag not in WATCH:
            return
        if not self.stack or self.stack[-1][0] != tag:
            open_ = self.stack[-1] if self.stack else None
            self.problems.append("</%s> at %s does not close the open %s"
                                 % (tag, self.where(), "<%s> from %s" % open_ if open_ else "nothing"))
            # recover: pop to the matching tag if there is one
            for i in range(len(self.stack) - 1, -1, -1):
                if self.stack[i][0] == tag:
                    del self.stack[i:]
                    break
        else:
            self.stack.pop()
        if tag == "main":
            self.closed_main = True

    def handle_data(self, data):
        if self.closed_main and not self.navs and data.strip():
            self.after_main.append("text %r at %s" % (data.strip()[:40], self.where()))


def check(html, date=None):
    w = Walk()
    w.feed(html)
    w.close()
    p = list(w.problems)
    if w.mains != 1:
        p.append("%d <main> elements, expected exactly 1" % w.mains)
    if w.after_main:
        p.append("content between </main> and the page nav (left over from the template?): "
                 + "; ".join(w.after_main[:5]))
    for tag, at in w.stack:
        p.append("<%s> opened at %s is never closed" % (tag, at))
    if w.pages < 3:
        p.append("only %d pages" % w.pages)
    if w.navs != 1:
        p.append("%d page navs, expected 1" % w.navs)
    p += marker_problems(html)
    for tag, chunk in pages_of(html):
        if DESK in html and READ_RX.search(chunk) and len(REACT_RX.findall(chunk)) != 1:
            p.append("story page %s has %d reaction bars, expected 1 (build it with site.py template issue --body)"
                     % (re.search(r'id="([^"]*)"', tag).group(1) if 'id="' in tag else "?", len(REACT_RX.findall(chunk))))
    p += question_problems(asks_of(html))
    samples = re.findall(r"<[a-z]+\b[^>]*\sdata-sample\b", html)
    if samples:
        p.append("%d sample element(s) from the template survive (data-sample): replace every sample page"
                 % len(samples))
    left = sorted(set(re.findall(r"\{\{[A-Z_]+\}\}", html)))
    if left:
        p.append("unfilled placeholders %s: build the page from `site.py template issue`" % ", ".join(left))
    if date and w.edition != date:
        p.append("fold:edition is %r, expected %r" % (w.edition, date))
    return p, w.pages


def check_week(html, date=None):
    """The week-ahead page: one parseable #week JSON block without the sample flag, seven days, the reply block once,
    no placeholders, the right edition date."""
    import json
    p = []
    m = re.findall(r'<script type="application/json" id="week">(.*?)</script>', html, re.S)
    if len(m) != 1:
        p.append("%d #week JSON blocks, expected 1" % len(m))
    else:
        try:
            w = json.loads(m[0])
            if w.get("sample"):
                p.append('the #week JSON is still the template sample ("sample": true)')
            if len(w.get("days") or []) != 7:
                p.append("days has %d entries, expected 7" % len(w.get("days") or []))
            for k in ("issued", "week_label", "theses"):
                if k not in w:
                    p.append("#week JSON lacks %r" % k)
            p += question_problems([(q.get("qid", ""), q.get("options") or ["Yes", "No"]) for q in w.get("questions") or []])
        except ValueError as e:
            p.append("#week JSON does not parse: %s" % e)
    p += marker_problems(html)
    left = sorted(set(re.findall(r"\{\{[A-Z_]+\}\}", html)))
    if left:
        p.append("unfilled placeholders %s: build the page from `site.py template week`" % ", ".join(left))
    ed = re.search(r'<meta name="fold:edition" content="([^"]*)"', html)
    if date and (not ed or ed.group(1) != date):
        p.append("fold:edition is %r, expected %r" % (ed and ed.group(1), date))
    return p, 1


if __name__ == "__main__":
    args = sys.argv[1:]
    week = "--week" in args
    args = [a for a in args if a != "--week"]
    if {"-h", "--help"} & set(args):
        print(__doc__.strip())
        sys.exit(0)
    if not args:
        sys.exit(__doc__)
    if not os.path.isfile(args[0]):
        sys.exit(f"no such page file: {args[0]}")
    html = open(args[0], encoding="utf-8").read()
    problems, pages = (check_week if week else check)(html, args[1] if len(args) > 1 else None)
    if is_old(html):
        sys.stderr.write("warning: %s\n" % OLD)
    if problems:
        print("NOT OK, do not publish:")
        for x in problems:
            print(" -", x)
        sys.exit(1)
    print("ok: week page" if week else "ok: %d pages, one book, nothing outside it" % pages)
