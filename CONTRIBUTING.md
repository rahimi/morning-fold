# Contributing to The Morning Fold

Thanks for helping. This repository is the **engine**: tools, method, templates and a fictional example instance. It is public and holds nothing about any real reader.

## The one rule

Nothing about any real reader goes into the engine: no names, employers, sources lists, theses, issue text, graph data or quotes from anyone's paper. Examples in code, docs, templates, tests and pictures stay fictional; extend `examples/instance/`, which is invented from end to end. `tests/test_public_hosts.py` fails on any web address that is not a service the tools themselves use or a reserved example host (`*.invalid`, `example.com`), so a real outlet or feed can't slip in. It does not catch names: read your diff for them before you commit.

If you run your own paper, work in a **separate clone** of the engine, never inside your instance's `engine/` submodule, and grep your diff for your own names, employer, city and watched companies before committing (`SETUP.md`, "Contributing to the engine").

## Pull requests

1. Fork, branch, change.
2. Test against the fictional instance, for example `MORNING_FOLD_HOME=examples/instance python3 tools/graph.py brief`.
3. Run the tests before you open the pull request; they need no network and no models:
   ```bash
   python3 -m unittest discover tests
   cd relay && node --test        # only if you touched relay/
   ```
4. Open the pull request and fill in its template. Keep it small and say what it changes in a reader's paper.

A merged change reaches no paper until the maintainer tags a release; how that works: [`RELEASING.md`](RELEASING.md). A new `reader.md` setting always needs a default in `tools/paths.py`.

## The README's pictures and the site

`docs/img/` holds the README's pictures; `docs/` is also the project site (GitHub Pages, published from `main` `/docs`): `docs/index.html` with its live demo in `docs/demo/` and its film `docs/demo.mp4`; `docs/brand/social-preview.png` is the repository's social preview (GitHub takes it only by hand, in Settings). All of it comes from the fictional example instance. After a change to a template, the widget or the site's page, rebuild and commit the result:

```bash
pip install playwright pillow && python3 -m playwright install chromium    # dev only, not in requirements.txt
python3 tools/face.py                     # --chromium PATH to use a Chromium you already have
python3 tools/face.py --film              # also the film and its poster (needs ffmpeg), after a change to the page's night or the demo
```

A rerun without changes writes the same files (render online: the pages load their fonts from Google Fonts); the film may come out a pixel different, so record it only when it changed. Written by hand: `docs/index.html`, the logos in `docs/brand/` and the weekly-cycle diagram `docs/img/week.svg`. Text on the site follows the rules of the README: every claim must be true of the current release.

## Engine problems from a reader's run

A paper's dreaming run can report engine problems itself when its `reader.md` sets `engine_feedback` (default `off`): `relay` sends them to the maintainer's relay without a GitHub login, `issue` files a GitHub issue, `pr` also opens a pull request for a small fix. Every text first passes `instance.py leakcheck` and a second check by a fresh sub-agent; they lower the risk of a leak, they don't remove it. Details: [`FEEDBACK.md`](FEEDBACK.md). Filing one by hand: use the "Engine problem from a run" issue template, with the steps reproduced on `examples/instance`.

## Conduct and security

[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md) applies everywhere in this project. Security problems: [`SECURITY.md`](SECURITY.md), never a public issue.
