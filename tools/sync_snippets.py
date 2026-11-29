"""Copies the snippets into the edition templates between their markers:
site/desk_snippet.html (reply box, question buttons, reactions, telemetry) between REPLY:start and REPLY:end,
site/audio_snippet.html (the audio player) between AUDIO:start and AUDIO:end.

    python3 tools/sync_snippets.py            the engine's site/ templates, from the engine's snippets
    python3 tools/sync_snippets.py --instance the instance's own site/ templates (overrides), from the effective
                                              snippets (the instance's site/<snippet>, else the engine's)

A template without AUDIO markers (an override made before 0.4.0) gets the player once: the issue template on the
cover after the dateline, the week template after the app element.
"""
import os, re, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

SNIPPETS = (("REPLY", "desk_snippet.html"), ("AUDIO", "audio_snippet.html"))
FIRST_AUDIO = {"issue_template.html": r'<div class="dateline">.*?</div>', "week_template.html": r'<div class="wrap" id="app"[^>]*></div>'}

if any(a not in ("--instance",) for a in sys.argv[1:]):
    sys.exit(__doc__)
inst = "--instance" in sys.argv
folder = os.path.join(paths.HOME if inst else paths.ENGINE, "site")
if inst and os.path.exists(os.path.join(folder, "reply_snippet.html")) and not os.path.exists(os.path.join(folder, "desk_snippet.html")):
    raise SystemExit("your site/reply_snippet.html is no longer read; move your changes into site/desk_snippet.html "
                     "(copy from engine/site/desk_snippet.html), then rerun. Nothing was written.")
done = 0
for name in ("issue_template.html", "week_template.html"):
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        continue
    html = open(path, encoding="utf-8").read()
    for mark, snip in SNIPPETS:
        src = paths.site_file(snip) if inst else os.path.join(paths.ENGINE, "site", snip)
        block = f"<!-- {mark}:start -->\n{open(src, encoding='utf-8').read().split(chr(10), 1)[1].strip()}\n<!-- {mark}:end -->"
        html, n = re.subn(rf"<!-- {mark}:start -->.*?<!-- {mark}:end -->", lambda m: block, html, flags=re.S)
        if n == 0 and mark == "AUDIO":
            html, n = re.subn(FIRST_AUDIO[name], lambda m: m.group(0) + "\n" + block, html, count=1, flags=re.S)
        if n != 1:
            raise SystemExit(f"{path}: expected one {mark} marker pair, found {n}")
    open(path, "w", encoding="utf-8").write(html)
    done += 1
    print(f"{path}: snippets synced")
if not done:
    print(f"no templates in {folder}")
