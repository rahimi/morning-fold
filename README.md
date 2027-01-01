<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/brand/lockup-stacked-dark.svg">
    <img src="docs/brand/lockup-stacked-light.svg" alt="The Morning Fold" width="300">
  </picture>
</p>

# The Morning Fold

A personal newspaper that Claude writes overnight for one reader. Every morning it reads your sources, keeps what it learns in a memory where every fact carries a verbatim quote, and publishes an issue you swipe through on your phone.

**To start:** point Claude Code at this repository and say "Set up my Morning Fold." ([Getting started](#getting-started))

**See it:** [rahimi.github.io/morning-fold](https://rahimi.github.io/morning-fold/), the project site, with a demo issue to page through and the widget.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/issue-phone-dark.png">
    <img src="docs/img/issue-phone-light.png" alt="The cover of an example issue on a phone: masthead, date, place and four headlines" width="260">
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/story-phone-dark.png">
    <img src="docs/img/story-phone-light.png" alt="A story page of the example issue: kicker, headline, a key figure, the story and From the memory" width="260">
  </picture>
</p>

<sub>Every picture here comes from the fictional example instance in <code>examples/instance/</code> and is rebuilt by <code>tools/face.py</code>.</sub>

## A morning with it

- **The push.** The edition arrives as a notification from the Claude app on your phone and opens there: a small book you swipe through, two pages side by side on a wide screen.
- **The pages.** The cover lists the headlines. Each story carries **From the memory**, a dated claim the paper knew before today, and **My read**, what it means for you. Then In brief, and on the back page the letter to the editor.
- **Listen.** "▶ Listen · N min" appears on the cover a few minutes after the text: an episode of about eight minutes, written for the ear and spoken on the run's own machine. English and German only for now; the text never waits for it.
- **Answer with a tap.** The letter asks at most three questions, each with buttons. Under each story: More like this · Less of this · Something's off. The back page has a reply box; whatever you type there is read first by the next run and changes what the paper does. Only you see the box and the buttons.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/issue-desktop-dark.png">
    <img src="docs/img/issue-desktop-light.png" alt="The example issue on a wide screen: the cover and the first story side by side" width="720">
  </picture>
</p>

### The Home Screen widget

A widget on your iPhone or iPad Home Screen shows today's edition: the headlines, In brief, the dates due in the next three weeks and, when the edition has audio, the Listen row. On Sundays it shows the week ahead: its dates and the forecasts. One tap opens the edition at that page. It fills itself after each edition, with no tap.

How you get it: while `reader.md`'s `widget` setting is `ask` (the default), the letter asks once a week: Yes, No or Later. After a Yes (or with `widget: on`) the next edition creates it and tells you how to put it on your Home Screen; `widget: off` means none. It needs iOS 26.4 or later and the newest Claude app, signed in to the same account. It comes with 0.5.0.

<p align="center">
  <img src="docs/img/widget-small.png" alt="The widget, small: Friday's first story, Halcyon's claims bot goes live" width="162">
  <img src="docs/img/widget-medium.png" alt="The widget, medium: the date and the first two stories" width="342">
  <img src="docs/img/widget-large.png" alt="The widget, large: the lead story above a fold, then the other pages: a story, Listen, dates due" width="342">
  <img src="docs/img/widget-week.png" alt="The widget, large, on Sunday: the week ahead, led by its next date" width="342">
</p>

<sub>Small, medium and large on a weekday, and large on Sunday: drawn by <code>site/widget/widget.js</code> from its fictional sample, as on the <a href="https://rahimi.github.io/morning-fold/#widget">project site</a>. On a phone it uses the system's fonts.</sub>

## The week

<p align="center"><img src="docs/img/week.svg" alt="The week: an issue Monday to Friday, the dreaming run on Saturday, the week ahead on Sunday; every run reads your replies first" width="760"></p>

- **Monday to Friday: the issue.** A story must clear a bar (by default 8 of 12 points for impact, novelty, origins and depth) and have two independent origins for its headline claim. On Mondays the paper also searches the web for every company and person you watch.
- **Saturday: the dreaming run.** No edition. It consolidates the memory, verifies weak facts, merges duplicates, learns rules from the week's run logs and installs engine updates.
- **Sunday: the week ahead.** A planner for the coming week with the full theses board, and about two minutes of audio when the week has at least two things to watch.

Days, times, audio and the widget are settings in your `reader.md`.

## What you need and what it costs

- **A Claude plan with Claude Code cloud sessions and scheduled tasks:** Pro, Max, Ultra, Team or Enterprise. On Team and Enterprise an admin must have scheduled tasks turned on, and an Enterprise seat must include Claude Code. Each run draws on your plan's usage the way an interactive session does. Without such a plan, a computer that is awake at that time can run the paper on a local schedule instead.
- **A GitHub account** for your private paper repository, and for the setup Claude Code with `git`, Python 3.10+ and `gh` logged in (without `gh`, you create the empty private repository yourself).
- **A cloud environment with full network access:** the run reads your sources itself. It starts about two hours before the issue is due (default 06:55), earlier when it has many podcasts to transcribe (locally, with Whisper, inside the run).
- **Optional:** the Claude app on your phone with notifications allowed, for the push and the widget.

## Getting started

Point Claude Code at this repository and say:

> Set up my Morning Fold.

Claude follows [`SETUP.md`](SETUP.md): it interviews you (your beats, the companies and people to watch, your sources, language and schedule), creates your private repository, finds and tests sources, shows you the design to adjust, publishes a first issue and schedules the daily run in the cloud. It does what it can itself and walks you through the few clicks only you can make, one at a time.

To try the tools on the fictional instance first:

```bash
pip install -r requirements.txt
python3 tools/get_model.py
MORNING_FOLD_HOME=examples/instance python3 tools/graph.py brief
MORNING_FOLD_HOME=examples/instance python3 tools/site.py template issue --out /tmp/issue.html
```

## How it works

Reporter sub-agents read the day's articles and podcast transcripts and file facts into a knowledge graph; the editor scores the candidate stories, searches for a second origin, writes, and checks the issue before it is published. The full method is [`RUN.md`](RUN.md) and, for each kind of day, the files in [`run/`](run/).

- **The graph** is plain text (`graph/nodes.jsonl`, `graph/edges.jsonl`) with a local embedding model for search and duplicate detection; every article and transcript is archived and searchable by meaning.
- **Theses** are named forecasts with a claim that says how it resolves, a date and a probability. They move with evidence and are scored with the Brier score when they resolve. The back page lists the ones that moved.
- **Rules:** a reply that states a preference becomes a lasting rule, and the dreaming run learns rules from the week's run logs.
- **Sources** are feeds, pages, newsrooms, podcasts and calendars, listed in your `sources.json` and tested during setup.

The honesty rules:

- **No quote, no fact.** A fact enters the graph only with a short verbatim quote, and the tool refuses it when the quote isn't in the archived source text.
- **Origins, not URLs.** A press release and its rewrites count once. Verbatim copies (27 words or more in a row shared by two outlets' texts, quotations and boilerplate aside) are folded by the tools; a rewrite in other words is left to the editor's judgement.
- **From the memory.** Each story carries at least one dated claim the paper knew before today.
- **Contradictions are kept;** facts are invalidated rather than deleted, so the paper can say what it knew on any day.
- **Podcasts are claims, not facts,** with capped confidence, and never count as an origin.
- **Forecasts are scored honestly;** probability history is never edited after the fact.
- **The issue check** refuses to publish a page with template leftovers, broken structure or the wrong date.
- **Never invent** facts, numbers or quotes.

## Privacy

Your paper lives in your own **private** GitHub repository: your profile, sources and theses, the graph, the archive of everything it read, every issue and run log. This engine sits inside it as a submodule, so nothing from your paper can be pushed into the engine. The scheduled run reaches the repository through the GitHub access you give claude.ai during setup.

Each edition is published to an artifact in your own claude.ai account. Your replies, answers and reactions are stored with that page. So is the reading record (when you opened an edition, which pages you saw, whether you played the audio; nothing finer), which only you can read and which `telemetry: off` turns off.

Nothing goes to the engine's maintainer unless you turn it on: `engine_feedback` is `off` by default. With `relay`, `issue` or `pr`, the dreaming run reports engine problems, and every text first passes a leak check against your names, sources and graph and a second check by a fresh sub-agent ([`FEEDBACK.md`](FEEDBACK.md)). Issues and pull requests are public. More in [`SECURITY.md`](SECURITY.md).

## Updates and release candidates

Your paper runs the engine's latest release tag, never `main`. The Saturday run installs a new release, tests it with the new tools and returns to the previous one if that fails; then it tells you what changed ([`CHANGELOG.md`](CHANGELOG.md)). The `engine_updates` setting: `auto` (the default), `rc` to take release candidates too, `off` for none. To roll back, revert the commit that moved the engine; the update then skips that release ([`SETUP.md`](SETUP.md), "Later: engine updates").

Latest release: 0.6.3 (each run reads its whole start-up view and every learned rule in full, the reply box says whether your line was sent). Before it, 0.6.2 (you decide what a site that asks about you may know), 0.6.1 (articles a reporter read and skipped stay away, one page under two addresses counts once, a cloud session without a branch works on main), 0.6.0 (a record of what each run cost and who wrote what, fixed checks before the desk check, a past day can be replayed, no web page can give the paper a standing rule) and 0.5.0 (the iPhone and iPad widget, the mf look).

## Contributing

Pull requests are welcome: [`CONTRIBUTING.md`](CONTRIBUTING.md). The engine stays generic and holds nothing about any real reader; examples are fictional. Papers can report engine problems themselves through the feedback relay (above). The maintainer cuts releases as [`RELEASING.md`](RELEASING.md) says.

| Path | What |
|---|---|
| `SETUP.md`, `RUN.md`, `run/` | setting up a paper; the method every scheduled run follows |
| `AUDIO.md`, `BACKFILL.md`, `FEEDBACK.md` | the audio edition; giving a new paper its history; reporting engine problems |
| `tools/` | the tools the runs use (`graph.py`, `fetch.py`, `site.py`, `speak.py`, `widget.py`, `instance.py`, …) |
| `site/` | the issue and week-ahead templates, the page snippets, the widget |
| `examples/instance/` | a complete fictional paper |
| `relay/` | the maintainer's feedback relay |
| `tests/` | `python3 -m unittest discover tests` |

## Licence

MIT, see [LICENSE](LICENSE).

The embedding model is downloaded on setup, not stored here: `python3 tools/get_model.py` fetches [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) (MIT; int8 ONNX conversion by [Xenova](https://huggingface.co/Xenova/multilingual-e5-small), which declares no separate licence) at a pinned revision and verifies its checksums.

The audio edition is an optional extra (`requirements-audio.txt`, installed only when a paper has audio on). It pulls in phonemizer and the espeak-ng library, both GPL-3.0-or-later; `speak.py` imports phonemizer directly when it speaks a script. The engine contains none of their code. Anyone who redistributes an environment image with the extra installed is bound by the GPL for those parts. A German paper also gets Pocket TTS and torch. The Kokoro voice models are Apache-2.0; the German Pocket TTS model is CC BY 4.0, credited in `AUDIO.md` (`model/TTS.json`).

PDF reading uses PyMuPDF (`pymupdf` in `requirements.txt`), licensed under the GNU AGPL-3.0 or a commercial licence from Artifex (PyPI and the project's COPYING file, checked December 2026). The engine contains none of its code; `fetch.py` imports it at run time to read PDFs and render their charts. The AGPL's conditions attach to conveying PyMuPDF (for example in an environment image you hand on) and to offering a modified PyMuPDF to others over a network; running an unmodified install for your own paper does neither. Whoever does either is bound by the AGPL for that part, or needs Artifex's licence. Without it, `fetch.py` reads PDF text with pypdf (BSD-3-Clause) when that is installed, and renders no charts.

The logo is Bodoni Moda (SIL Open Font License 1.1), set and outlined.
