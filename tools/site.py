#!/usr/bin/env python3
"""The edition templates, resolved for this instance.

  python3 tools/site.py template issue|week [--out FILE]
      The template: the instance's site/<name>_template.html when it has one, else the engine's; with the
      instance's site/theme.css (colour and font tokens) poured into the fold-theme style slot, and the
      masthead, place and language placeholders filled from reader.md. Prints the HTML, or writes it to FILE.

  python3 tools/site.py template issue --body PAGES.html --date YYYY-MM-DD --out FILE
      Today's issue: the template with its sample pages replaced by PAGES.html (the section elements, cover
      first, back page last). In PAGES.html, a line holding only the comment REPLY (written as an HTML
      comment) marks where the reply block goes on the back page; site.py puts the template's reply block
      there, the audio block after the cover's dateline, and a reaction bar on every story page (a page with
      My read). It refuses letter questions that break the rules. --date sets the edition meta. Then run
      check_issue.py on FILE.

  python3 tools/site.py template week --json WEEK.json --date YYYY-MM-DD --out FILE
      The week-ahead page: the template with its #week JSON replaced by WEEK.json (validated).

  --engine-template (with any of the above): build from the engine's template even when the instance has its own
      in site/ (theme.css still applies); for a run whose override site.py refuses as broken. Moves nothing.

  python3 tools/site.py which
      Which file each template, the snippets and the theme come from (engine or instance).

Page structure and what may change are described in the templates' own comments and in run/issue.md.
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402
import check_issue  # noqa: E402

NAMES = {"issue": "issue_template.html", "week": "week_template.html"}


def theme_css():
    p = os.path.join(paths.HOME, "site", "theme.css")
    return open(p, encoding="utf-8").read().strip() if os.path.exists(p) else ""


def template_file(kind, engine_only=False):
    """The template site.py builds from: the instance's override, else (or with --engine-template) the engine's."""
    return os.path.join(paths.ENGINE, "site", NAMES[kind]) if engine_only else paths.site_file(NAMES[kind])


def render(kind, engine_only=False):
    html = open(template_file(kind, engine_only), encoding="utf-8").read()
    css = theme_css()
    html, n = re.subn(r'<style id="fold-theme">.*?</style>',
                      lambda m: f'<style id="fold-theme">\n{css}\n</style>' if css else '<style id="fold-theme"></style>',
                      html, flags=re.S)
    if css and not n:
        sys.stderr.write("warning: template has no <style id=\"fold-theme\"> slot; site/theme.css not applied\n")
    return html


def fill(html):
    esc = lambda s: str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    for key, val in (("MASTHEAD", paths.cfg("masthead")), ("PLACE", paths.cfg("place")), ("LANG", paths.cfg("language"))):
        html = html.replace("{{%s}}" % key, esc(val or ""))
    # reader.md's telemetry setting goes into every page, also one from an override that predates it (then: after the
    # edition meta); the page records reading only when it says on
    tel = '<meta name="fold:telemetry" content="%s">' % ("on" if paths.cfg("telemetry") == "on" else "off")
    html, n = re.subn(r'<meta name="fold:telemetry" content="[^"]*">', lambda m: tel, html, count=1)
    if not n:
        html = re.sub(r'<meta name="fold:edition" content="[^"]*">', lambda m: m.group(0) + "\n" + tel, html, count=1)
    return html


REPLY_RX = re.compile(r"<!-- REPLY:start -->.*?<!-- REPLY:end -->", re.S)
AUDIO_RX = re.compile(r"<!-- AUDIO:start -->.*?<!-- AUDIO:end -->", re.S)
MAIN_RX = re.compile(r'<main\b[^>]*class="book"[^>]*>')


def snippet_problem(html):
    """A template that is neither old (no AUDIO pair and no desk block: a warning) nor complete (one AUDIO pair and
    the desk block) is broken, in the engine or an instance override."""
    a, b = html.count("<!-- AUDIO:start -->"), html.count("<!-- AUDIO:end -->")
    desk = check_issue.DESK in html
    if (a, b) not in ((0, 0), (1, 1)) or a and not AUDIO_RX.search(html):
        return f"broken AUDIO markers: {a} start, {b} end; expected one pair, start first"
    if desk and not a:
        return "the desk block (data-desk) is there but the AUDIO pair is not"
    if a and not desk:
        return "the AUDIO pair is there but the desk block (data-desk) is not"
    return None


def with_body(html, body):
    """Replaces everything inside the book with `body`: the REPLY placeholder in it becomes the template's reply block,
    the audio block goes after the cover's dateline, every story page gets its reaction bar."""
    reply, audio = REPLY_RX.search(html), AUDIO_RX.search(html)
    if not reply:
        raise SystemExit("the template has no reply block (REPLY markers); run sync_snippets.py")
    desk = check_issue.DESK in reply.group(0)      # without it (an old instance override): no reaction bars
    if not REPLY_RX.search(body):
        body, n = re.subn(r"^[ \t]*<!--\s*REPLY\s*-->[ \t]*$", lambda m: reply.group(0), body, count=1, flags=re.M)
        if not n:
            raise SystemExit("the pages file has no reply placeholder: put a line holding only an HTML comment "
                             "with the word REPLY on the back page")
    if audio and not AUDIO_RX.search(body):
        body, n = re.subn(r'<div class="dateline">.*?</div>', lambda m: m.group(0) + "\n" + audio.group(0), body, count=1, flags=re.S)
        if not n:
            raise SystemExit('the cover has no dateline (a div with class dateline): the audio block goes after it')
    pieces, head = [], body[:check_issue.PAGE_RX.search(body).start()] if check_issue.PAGE_RX.search(body) else body
    for tag, chunk in check_issue.pages_of(body):
        if desk and check_issue.READ_RX.search(chunk) and not check_issue.REACT_RX.search(chunk):
            pid = re.search(r'\bid="([^"]*)"', tag)
            at = chunk.find('<div class="folio"') if '<div class="folio"' in chunk else chunk.rfind("</section>")
            chunk = chunk[:at] + f'<div class="react" data-page="{pid.group(1) if pid else ""}" hidden></div>\n    ' + chunk[at:]
        pieces.append(chunk)
    body = head + "".join(pieces)
    bad = check_issue.question_problems(check_issue.asks_of(body))
    if bad:
        raise SystemExit("letter questions: " + "; ".join(bad))
    if re.search(r"<main\b|</main>", body):
        raise SystemExit("the pages file must hold only the page sections, not the book element itself")
    m = MAIN_RX.search(html)
    close = html.rfind("</main>")
    if not m or close < m.end():
        raise SystemExit("the template has no book element (main with class book)")
    return html[:m.end()] + "\n" + body.strip("\n") + "\n" + html[close:]


def with_week(html, data):
    j = re.compile(r'(<script type="application/json" id="week">).*?(</script>)', re.S)
    if not j.search(html):
        raise SystemExit("the template has no #week JSON block")
    data.pop("sample", None)
    blob = json.dumps(data, ensure_ascii=False, indent=1).replace("</", "<\\/")
    return j.sub(lambda m: m.group(1) + "\n" + blob + "\n" + m.group(2), html, count=1)


def with_date(html, date):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", date):
        raise SystemExit("--date must be YYYY-MM-DD")
    return re.sub(r'<meta name="fold:edition" content="[^"]*">', f'<meta name="fold:edition" content="{date}">', html, count=1)


def main(args):
    if args[:1] == ["which"]:
        own = lambda n: "engine" if paths.site_file(n) == os.path.join(paths.ENGINE, "site", n) else "instance"
        print({"home": paths.HOME, **{n: own(n) for n in list(NAMES.values()) + ["desk_snippet.html", "audio_snippet.html"]},
               "theme.css": "instance" if theme_css() else "none"})
        return
    if len(args) < 2 or args[0] != "template" or args[1] not in NAMES:
        sys.exit(__doc__)
    eng_only = "--engine-template" in args
    html, src = render(args[1], eng_only), template_file(args[1], eng_only)
    engine = src == os.path.join(paths.ENGINE, "site", NAMES[args[1]])
    broken = snippet_problem(html)
    if broken and engine:
        raise SystemExit(f"the engine's own template is broken ({broken}): run tools/sync_snippets.py")
    if broken:
        raise SystemExit(f"site/{NAMES[args[1]]} is broken ({broken}); build this run with --engine-template, "
                         f"then fix or delete the file")
    if check_issue.is_old(html):      # neither block: only an instance override from before 0.4.0 may build, with a warning
        if engine:
            raise SystemExit("the engine's own template has no AUDIO/desk block (markers broken?): run tools/sync_snippets.py")
        sys.stderr.write("warning: " + check_issue.OLD + "\n")
    opt = lambda k: args[args.index(k) + 1] if k in args else None
    if opt("--body"):
        html = with_body(html, open(opt("--body"), encoding="utf-8").read())
    if opt("--json"):
        html = with_week(html, json.load(open(opt("--json"), encoding="utf-8")))
    if opt("--date"):
        html = with_date(html, opt("--date"))
    html = fill(html)
    if "--out" in args:
        dst = args[args.index("--out") + 1]
        os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
        open(dst, "w", encoding="utf-8").write(html)
        print(dst)
    else:
        sys.stdout.write(html)


if __name__ == "__main__":
    main(sys.argv[1:])
