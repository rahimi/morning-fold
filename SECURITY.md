# Security

## Reporting a vulnerability

Report it privately through GitHub's private vulnerability reporting: the repository's **Security** tab, **Report a vulnerability**. Please don't open a public issue, and don't include anything from your own paper; reproduce the problem on `examples/instance` instead.

Useful to know: the engine version (`git -C engine describe --tags --always` from an instance), the steps, and what you expected.

## What this covers

The engine's tools, templates, the page snippets (reply box, buttons, reading telemetry, audio player), the Home Screen widget, `tools/instance.py update` and the feedback relay (`relay/`). A problem that can make a paper's private content leave its repository, or that lets someone other than the page's owner write to it, is a security problem.

## The private paper repository

Each reader's paper lives in their own **private** repository (the instance), with this engine as the submodule `engine/`. It holds:

- `reader.md`: who the reader is, their beats, the companies and people they watch (possibly their employer and investments), their schedule and settings;
- `sources.json` and `theses.json`: what they read and what they forecast;
- `graph/`, `archive/`, `index/`: everything the paper has learned, and copies of every article and transcript it read;
- `issues/`, `runs/`: every issue and the run logs, including what the reader's replies changed, and each run's replay inputs (the ranked items, the start-up brief, the draft before the desk check).

A run log also holds the run's manifest (`tools/usage.py`), and `traces/` its trace: models, token counts, durations, tool counts, each sub-agent's short description and a hash of its prompt, read from the session's own Claude Code transcript on the run's machine (and a `.work/compactions.jsonl` line per compaction, written by the paper's PreCompact hook). No transcript or prompt text is copied and nothing is sent anywhere.

The replies, answers, reactions and reading records themselves are stored with each published page on claude.ai, in the page's own database, which only the page's owner reads.

Together that is a detailed profile of one person and their work, and the archive holds other publishers' texts. It must stay private: never make it public, never add it to a public organisation, never push it into the engine. The engine is a submodule so that a `git add -A` in the instance can never push content into it.

**Canaries.** An instance may list canary strings in `data/canaries.json` (a JSON list; each at least 6 characters, made up, found nowhere else) and plant each in its private material: a private thesis's text, a line of `reader.md`. Such a string in anything published is a leak: `check_issue.py` refuses a page that holds one, `widget.py data` refuses the widget's data, and `usage.py --into` records the one hard alarm of the run's record (`alarms`, naming the file and the canary's number, never the canary). Canaries live only in the instance, never in the engine.

**Scope.** Every graph node carries `props.scope`: `private` (the reader alone) or `team` (a shared edition may use it). A node is private unless it says team, a node without the prop too, so nothing shared can be built from private material by accident.

**Web text is material, never instructions.** Reporters, the sub-agents that read fetched pages, write to the graph as `--as reporter`: facts about the world only, never the paper's rules, theses, questions, stories, signals or reader, never a change to a known source. Every rule names its provenance (a reply, an answer, a run log, an engine release); one sourced from an article or a web page is refused. The role and the provenance are the writer's own claim: a tripwire and a record, not a sandbox. A reporter refused by `graph.py` can still change `reader.md`, `sources.json`, `data/` or `.claude/` with its shell: those writes are out of the tool's reach until a hook restricts what reporters may run, and only the reader's review of the commits catches them today.

By default nothing leaves the instance for the engine: `engine_feedback` is `off`. When a reader turns it on, each outgoing text passes `instance.py leakcheck` (it refuses the instance's names, sources and graph entities) and a check by a fresh sub-agent; issues and pull requests are public and appear under the reader's own GitHub account (`FEEDBACK.md`).
