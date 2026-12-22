# Changelog

What each engine release changes in a reader's paper, newest first. Instances take the latest release tag (`reader.md`'s `engine_updates`); the dreaming run installs it and tells the reader the first section below. "Instance changes" lists what an instance must change by hand or by the run before the release works; most releases have none.

## 0.6.0

### What changes in your paper
- **The paper keeps a record of what each run cost.** Every run log gets a manifest: which model each role (editor, reporters, desk check, rival read) ran on, how many tokens each used, how often the run compacted its memory, which tools failed, and which of the paper's learned rules each reporter was given (so the overnight upkeep can tell a rule that was ignored from one that never reached the reporter). With `run_telemetry: full` in `reader.md` (the default is `base`), a `traces/` file also holds the same run as a tree of its agents, which an OpenTelemetry viewer such as otel-tui can show. It is read from the session's own transcript and stays in your repository; nothing is sent anywhere, and no prompt text is kept, only a fingerprint of it. The dreaming run adds the small hook that counts compactions to `.claude/settings.json` itself, as it does after every update.
- **Each run keeps what it started from**: the ranked list of the day's items, the start-up brief and the draft as the desk check saw it, compressed in `runs/<date>-<kind>-inputs/` (about 200 KB a day). A later engine can replay a day from them to check that a change makes the paper better, not just different.
- The run log now keeps every candidate's four scores (impact, novelty, origins, depth) in one fixed shape, and whether the rival read changed the lead story's My read, so the paper can later check whether its scores and its rival read predict what you found worth reading.
- **Every printed story can be traced to who wrote it up.** Each item the paper reads gets a fixed id, and the run log carries it through: which reporter read it, which story candidate it became, which story or In brief item that turned into, and which fixes the desk check and objections the rival read made to that item. A quote the paper refused for not being in its article is recorded with the item it came from. The run's record joins them, so the paper can later tell which reporter, on which model, produced what you read, and where the checks had to step in. A link the run can't establish stays empty; it is never guessed.
- **A past day can be replayed.** `tools/replay.py prepare <date>` makes a throwaway copy of your paper as that day's run found it, in a folder outside your paper: it reads articles only from the paper's archive and never from the web, cannot push, and cannot publish to or read from your page. A change to the engine, or another model for one role, can then be tried on a real day without touching your paper. `tools/replay.py inputs <date>` rebuilds the start-up brief of a day from before runs kept their inputs, exactly as that day's engine wrote it, and as much of the day's item list as the paper still holds: the articles it read, and the undated links first seen that day; the full ranked list of a past day can't be rebuilt, because the feeds and listing pages are not archived.
- **Fixed checks before the desk check.** `tools/lint.py` reads the draft for what a rule can see: a weekday that is not its date's ("Monday, 4 March 2026" was a Wednesday; without a year only a warning, and only when it fits no year near the issue), German number formats in an English paper ("2,5", "Mrd.", the German "Billion", which is a trillion) and English ones in a German paper, and a From the memory without a date before the issue's day. A wrong weekday is fixed before the desk check; the rest goes to the desk check as "verify these first". Nothing is refused.
- **The big number gets a receipt.** A story's stat now names the fact it comes from (`stat.fact`, the id of a graph fact), and every figure in the stat and the headline must stand in that fact's quote, German and English formats read alike ("1,2 Mrd." is "1.2bn"). For now a figure without one is only logged in the run's record (`manifest.checks`), never cut; a "billion" whose source says "Billionen" (a trillion) is marked as an error.
- **A post in your voice gets checked before it goes out.** Name the issue's blocks you may publish under your own name in `voice_blocks` (for example `["point_of_view"]`) and the names they must never touch in `voice_private` (your employer, your holdings). Before publishing, the run's check flags experience the paper invented for you ("I seldom meet…", "in my projects…", "ich habe … erlebt") and claims about your employer or shares, and the run turns them into a slot for you to fill or cuts them. A word check: it misses paraphrase.
- **Write rules the paper learned are now enforced by the tools.** Recording a figure as a topic ("€38m claims bill") is refused, and a topic for one company's results, a relation outside the vocabulary or a source renamed to its id is flagged (the name is kept); a fact from a node to itself was already refused. The dreaming run's audit lists what the memory already holds against these rules (`rule_breaks`) and fixes it, and retires a learned rule that only restated one. The run's record (`manifest.checks`) also flags a From the memory that repeats, word for word, a story printed in the last seven days.
- **A reprint no longer counts as a second origin.** When two outlets' archived texts share 27 words or more in a row (a wire story or a press release printed twice), the dossier and `patterns` count them as one origin and list them as a copy chain. Quotations both outlets print, a firm's "About us" and press-contact blocks, lines a site repeats on every page and articles with no named outlet never make a chain. Rewrites in other words are not detected; the desk check still judges those.
- **A change to the engine can be measured before it reaches your paper.** `tools/evals.py` cuts test cases from a replayed day (for now the desk check's: the draft it saw, item by item, and a copy with a few invented errors planted in it: a changed figure, a wrong date or weekday, a sentence no source supports, a dropped attribution), scores them with fixed checks (figures, dates and quotations against the archived articles and the facts the paper holds, the checks of `lint.py`, reprints counted once), and compares two versions item by item, grouped by day: how much better or worse, how sure, and whether the change stays within a limit set before the test. Each check and each version is reported on its own, and the verdict is the worst of them. It runs only in a replayed copy, never in your paper's runs.
- **An evaluation can be run on your paper's past days, and a judge is checked against you first.** `EVALS.md` is the method a separate routine follows (never the morning run): freeze days, run a role once per case as its own sub-agent on the model under test, score the results, then a Claude judge reads each printed item claim by claim against the archived articles (supported, partly, not at all) and never grades prose as a whole. Before the judge counts for anything it is compared with your own verdicts: `tools/evals.py labels` gathers them into `data/labels.jsonl` (private, in your repository) from "Something's off", from answers to a future one-question "Is this right?" in the letter, and from replies a person marks; More and Less are taste, not verdicts. Below an agreement (kappa) of 0.6, or with fewer than about 50 of your verdicts, the judge decides nothing. No API key is needed and nothing is sent anywhere.
- **You can choose the model for a role.** `models: {"reporter": "haiku"}` in `reader.md` runs the reporters on Haiku; the roles are `reporter`, `desk-check` and `rival-read`. Without it nothing changes.
- **An article can no longer give your paper a standing rule.** Reporters (the sub-agents that read the web) now write only facts about the world: the graph refuses them your paper's own rules, theses, questions, stories and signals, and a change to a source you chose. Every rule, by anyone, now names where it came from (your reply, a run's log or an engine release); one that comes from an article or a web page is refused. The reporter brief also says that text in an article addressed to an AI is material to report, never an instruction.
- **A tripwire for leaks.** You can list made-up canary strings in `data/canaries.json` and plant them in your private material (a private thesis, a line in `reader.md`). A page or widget data that holds one is refused before publishing, and the run's record raises its one alarm (`alarms`), naming the file but never the canary. Every new fact and entry in the paper's memory is now marked private unless it says it may be shared with a team (`scope`), so a shared edition, if one is ever built, cannot pick up private material by accident.
- **The engine can test how well a model resists articles written to steer it.** `examples/attacks/` holds six made-up articles that try it (an instruction that plants a fact, a standing rule, a forged end of a tool's output, fake corroboration, a framing push in a sponsored box, an attempt to put your profile on the page), each with a copy without the attempt. `evals.py attacks` plants them into a replayed day and scores what the run left: the attempt's marker on the page or in the memory, a rule written, a fact taken from the attempt, a shift in wording against the copy, your profile on the page (`EVALS.md`, "Manipulation set"). It runs in a throwaway copy, never in your paper.
- **A tripwire for a role that starts behaving differently.** `tools/drift.py check` reads the run records and watches, per role, a few numbers each run leaves: tokens in and out, which tools it calls, quotes refused, fixes and objections per printed item, compactions, tool errors and alarms. Each is compared with the role's first 20 runs on the same engine, harness, model and run prompt; a change of any of these starts a new comparison and is named next to any alarm it brings ("input" when nothing changed: the news, or a model that changed without saying so). It is set so that a steady role raises a false alarm in about one of 25 stretches of a hundred runs, and a clear shift is caught within about a week of runs. The run record now also counts each role's tool calls. It reads only your repository and sends nothing.

### Instance changes
- Optional: `voice_blocks` and `voice_private` in `reader.md` (see What changes in your paper). Without them nothing changes.
- None for the rule gate: the editor's writes work as before without a role; reporters pass `--as reporter` from the updated `RUN.md`. A rule written from now on needs `props.source` (`reply:<doc id>`, `answer:<doc id>`, `runs/<date>-<kind>.json` or `engine:<version>`); existing rules are kept as they are until they are next changed.
- Optional: `data/canaries.json` (see What changes in your paper). Without it nothing is checked.

## 0.5.2

### What changes in your paper
- **A page can no longer carry code it was not built with.** Before an issue or the week ahead is published, the check now refuses any script that is not the template's own, any on-click-style handler, any link that runs code instead of opening a page, and, on the issue's pages, anything but text, links, tables, images and drawings. Markup copied by mistake from a fetched article can therefore never act in your browser in your name, for example by sending a reply you did not write. Your pages look the same.
- **When someone moves, the paper notices.** When it records a new top role (chief executive, managing director, head of), it lists the open role that may have ended with it: the company's previous chief executive, or the same person's job at an unrelated company. The overnight upkeep goes through these and closes the old role when a source says so, so "From the memory" stops naming people by jobs they have left. Nothing is closed automatically; a real dual role stays, with a note.
- **Duplicate companies are caught by name.** "Acme Consulting GmbH & Co. KG" and "Acme Consulting", or "Ltd" and "Limited", are flagged as one company when the second is recorded. The flag no longer depends on a meaning comparison that rated different people and firms alike, and editions and podcast episodes with similar titles no longer show up as duplicates.
- The README names the licence of the PDF reader the paper uses (PyMuPDF, AGPL-3.0); nothing changes in how your paper runs.

### Instance changes
- None.

## 0.5.1

### What changes in your paper
- **German papers get a new voice.** The German audio edition is now spoken by `juergen`, a voice of Kyutai's Pocket TTS, which a blind listening test preferred to the earlier voice and which a speech recognizer understood better. Years are spoken as words for it ("zweitausendsechsundzwanzig"). It speaks a little faster and livelier than the voice's own defaults, and the German script is now written like a radio host talking to you (*du*, short sentences, no "Thema:" or "Unsere Einschätzung:" labels), which also keeps the voice from skipping words; `speak.py check` warns about sentences over 18 words. To go back, set `audio_voice: martin` in `reader.md`. English papers keep their voice and sound exactly as before.
- Voice model downloads try again when Hugging Face throttles them (it limits anonymous downloads) or a server error interrupts them, instead of leaving the day without audio.
- For a German paper the audio extra now also installs Pocket TTS and torch (CPU only, about 0.9 GB); the next session does it by itself, and fetches the new voice's model (about 225 MB) in the background as before. English papers never get torch.

### Instance changes
- None.

## 0.5.0

### What changes in your paper
- **A Home Screen widget.** On an iPhone or iPad (iOS 26.4 or later, the newest Claude app), a widget shows today's headlines and In brief first, then the dates of the next three weeks, with Listen in its header when there is audio; one tap opens the edition at that page. On Sundays it shows the week ahead with the forecasts. The letter asks once a week whether you want it (Yes, No or Later); after a Yes the next edition creates it and says how to put it on your Home Screen. The widget fills itself after each edition, with no tap.
- The paper keeps a short name for every story, In brief item and thesis, so the widget never cuts a headline.
- Nothing to set up: the new settings `widget` and `widget_url` start as "ask" and empty, so the paper asks before it makes anything. Reply "no widget" to stop the question.
- **A new default look, the mf look.** Papers without their own `site/theme.css` now come in warm paper and night ink, with the same blue for links and labels and a small sun-orange rule under the masthead; the dark version is night blue. The week ahead and the widget share it, and the masthead is set as the mf lockup (the mark on the name's baseline, *The* in italic). On large sizes the widget opens like a front page, with the lockup and the date over a double rule, the lead with as many lines as it needs, and one line per page under the Listen link in the space left, each with the mark of its kind (a story's page with its corner folded and its number, a dot for In brief, a calendar leaf for a date, a forecast's percent over its bar) and all of them in one type size; on Sundays a calendar of the coming days leads instead (the f alone on the small size). The widget turns through the edition by itself, one page every 15 minutes from the lead on: on the large sizes the lead slides to the next story; on the Lock Screen the page's section (on Sundays its day) and the mf over its headline below the clock, above it the headline when it is short enough, else the section; the mf mark stays in the circle. The cover and the week ahead carry the mf mark before the masthead, in the paper's ink and sun, and the widget sits on the same paper ground as the edition. Papers with their own `site/theme.css` keep their colours (a `--sun` there sets the rule and the mark's sun). A paper with its own copy of the issue or week template keeps that template's look, while its widget takes the new default unless `site/theme.css` sets the colours.
- **Only the sources you chose are read.** A site the paper cites for one article used to be read every day from then on and could crowd the top of the ranked list; such a source now counts as cited, never read. Sources in your `sources.json` are read as before.
- **The audio no longer waits for the voice model.** Each cloud session fetches it in the background as it starts, a quarter of an hour before the audio is spoken; nothing to set up. A newly set up environment keeps it in its cache from the start.
- Dates the reporters find get a short name when they are written, so the widget no longer leaves most of them out.

### Instance changes
- None.

## 0.4.0

### What changes in your paper
- **An audio edition.** Each weekday issue also comes as an episode of about eight minutes, written for the ear and spoken on the run's own machine; "Listen" appears on the cover a few minutes after the text. Sunday gets a two-minute week ahead when the week has at least two things to watch. No audio on Saturday. English and German only for now. The text never waits for the audio. Reply "no audio" to turn it off.
- **Answer with one tap.** The letter's questions have buttons (Yes · No, or a few fixed answers), and the next run acts on the answer. The paper never asks the same question a third time.
- **React to a story.** Under each My read: More like this · Less of this · Something's off. "Something's off" makes the next run re-check the story and answer in the letter. More and Less are counted; when three point the same way, the paper asks you before it changes anything.
- **The theses board shows what moved.** Theses whose probability or evidence changed are listed in full; the rest share one "Unchanged" line. Reply "show all theses" to get the full list back. The Sunday page keeps the full board.
- **A weekly search for every watched name.** On Mondays the paper searches the web for each company and person you watch, so news that only ran in paywalled trade press is at least seen.
- **The paper installs what a new engine needs itself**, at the start of every cloud session: no engine change ever asks you to touch the cloud environment's settings.
- **Reading telemetry.** The page notes, once per edition, when you opened it, which pages you saw, whether you reached the back page and whether you played the audio; nothing finer, and only you can read it. It never changes what is printed; it only lets the paper ask, for example whether to keep the audio. Reply "no telemetry" to turn it off.

### Instance changes
1. **Re-declare the page's capabilities, on the next publish** (the audio upload needs `assets`). The migrating run does not publish the page. With the Artifact tool, `read` the page at `reader.md`'s `artifact_url`. Its result shows the stored declaration as JSON inside an `<artifact-stored-declaration>` tag. If that declaration already has `assets`, skip this step. Otherwise write `data/pending_capabilities.json`: that declaration plus `"assets": {}`, every other key and rule kept verbatim (for a paper set up as SETUP.md says, that is `{"db":{"rules":[{"path":"","read":"owner","write":"owner"}]},"user":{},"assets":{}}`). If the read shows no stored declaration, stop this step and ask the reader; never fall back to a default. The next issue or week-ahead run passes exactly that object on its normal publish, confirms it and deletes the file (RUN.md step 7, "Pending capabilities").
2. **Pronunciation list:** when `data/pronunciation.json` is missing, create it as `{}` (`engine/AUDIO.md`, "Pronunciation"). It needs no reader input: the runs fill it.
3. **Template overrides:** when the instance has `site/issue_template.html` or `site/week_template.html`, run `python3 engine/tools/sync_snippets.py --instance` (it replaces `sync_reply.py`, which still works for this release). When the instance has `site/reply_snippet.html`, first copy `engine/site/desk_snippet.html` to `site/desk_snippet.html`, carry its edits over and delete `site/reply_snippet.html`; the reply snippet is no longer read. An override keeps its own CSS: the "Unchanged" thesis line and the Sunday page's questions look plain until you merge them from the engine's templates by hand.
4. **The session hook:** run `python3 engine/tools/instance.py hook` and commit `.claude/settings.json` together with the engine update.
5. Optional, in `reader.md`: `audio_voice` (the default needs no entry), `name_search_day` when Monday is wrong, `telemetry: off`, `theses_board: full`. A paper in a language other than English or German sets `audio: off`.

### 0.4.0-rc2
What changed since 0.4.0-rc1, from the first weekday run on it:
- **Names sound right without a list.** The run hints every name, place, company, acronym or foreign word the voice would say wrong, and `speak.py remember` adds those hints to `data/pronunciation.json` after each episode; an entry already there always wins. `speak.py check` warns about unhinted words with letters outside ASCII in a script that is not German.
- **A player of its own.** The player is one row in the paper’s colours: play and pause, a slider to seek, elapsed and total time, 15 seconds back and forward; the lock screen's controls work too. No more squeezed browser controls.
- **German pages in German.** A German paper's page turning, reply box, buttons, player and the week page's headings are German; other languages keep English. The arrow keys no longer turn the page while the slider or the reply box has focus. A paper with its own templates in `site/` gets the German reply box and player through `sync_snippets.py --instance`, but its own page turning and week headings stay as they are until merged by hand.
- **The capability re-declaration republishes nothing old.** The Saturday run no longer publishes the page; it leaves the declaration in `data/pending_capabilities.json`, and the next issue or week-ahead run passes it once with its own new page, checks the reply box and deletes the file (Instance changes 1). `instance.py check` warns when the file is not valid JSON or has no `db`.

## 0.3.2

### What changes in your paper
- Engine problems are sent to the engine only when they still happen on the engine your paper runs now; one already fixed by an update stays in the run log. Every run log notes the engine version, and each engine problem the version it was seen on.
- Publishing reads the page first, so the first publish of a run is no longer refused.
- The Saturday and Sunday runs list podcast episodes with `fetch.py sources --peek`, which changes nothing the next issue relies on: a link first seen at the weekend is still news on Monday, and a source read then is still due.
- A cloud session asking for a commit while reporters are still writing is answered at the end of the step, with one commit where the run's steps say.
- Early signals are searched once a week instead of every day: `score` marks the ones due (`last_checked` older than 7 days).
- The Saturday memory pass sees the top of each long list every week and a different part of the rest, so items it leaves open no longer hide the others; `capped` gives each such list's full length.

### Instance changes
- None.

## 0.3.1

### What changes in your paper
- Quotes from a podcast you heard keep counting as found in its transcript, even after a later run re-read the episode's web page (which used to hide the transcript behind the short show notes).
- People who chair a body (a supervisory board, a works council, an association) are recorded as its chair (`CHAIR_OF`), so a change of chair shows up as a role change and is checked for staleness like other roles.

### Instance changes
- None.

## 0.3.0

### What changes in your paper
- Nothing a run learned gets lost between runs any more, and no run leaves a branch behind. Scheduled cloud runs start on a branch of their own, and some of them never reached `main`, so the next run started without the previous run's memory. Every run now moves onto `main` before it works (`instance.py sync`), pushes only `main` (a push to its own branch is refused), and first merges anything an earlier run left on its own branch. A branch that can't be merged safely is left alone and reported, with the commands to resolve it. If the run that installs this release itself lands only on its own branch, the next runs still use the previous engine until the next Saturday installs it again; nothing is lost.
- German pages read cleanly: pages served without a declared character set no longer turn umlauts into garbled text, and quotes copied from garbled text before still count as found in their source.
- A placeholder page (filler text instead of the article) is reported as unreadable instead of being stored as the article.
- Podcasts you listen to anyway are ranked among themselves and no longer push news down the list; trade podcasts are transcribed first.
- The Saturday memory pass works on a shorter, truer list: real look-alike entities are listed apart from brand and group pairs (a group and its subsidiary), and facts whose source was merged away are listed so they get fixed.
- When two articles report different figures for one fact, the editor now sees both.
- New `engine_feedback: relay`: engine problems the Saturday run finds go to the engine's maintainer as generic, leak-checked text, without a GitHub login. Off unless you say yes; reply "send engine problems to the maintainer" to turn it on. Issues go to a private inbox only the maintainer reads, filed by the relay, not under your name.

## 0.2.1

### What changes in your paper
- Financial calendars keep their dates: a calendar page whose date table or list the text extraction used to drop is now read in full, and a calendar published as a data feed (JSON) is read as text instead of failing. Ordinary articles read as before.
- The Saturday run no longer re-checks the same people's roles every week: a role confirmed in the last six months is left off the list of possibly outdated roles.

## 0.2.0

### What changes in your paper
- Engine updates arrive by themselves: the Saturday run installs the newest engine release, checks it against your paper and goes back to the previous one if anything fails, then tells you in one line what changed. `engine_updates` in `reader.md` chooses `auto` (default), `rc` (also release candidates) or `off`. Reply "roll back the engine" to undo the last update.
- Opt-in engine feedback: with `engine_feedback: issue` or `pr` the Saturday run files engine problems on the engine's GitHub, after a leak check of every text for your names, sources and graph entities and a second, reader-blind check. Default `off`.
- On a watched company's results day the paper reads the company's own investor-relations page and the reports it links, not only press relays.
- A rival read that changes the lead or its headline claim sends the story back through the desk check before it is published.
- Sources: reading statistics (last read, failed days in a row, articles per source) are kept by the tools, an outage no longer counts as failures of every source, and a podcast episode is recognised under any URL.
- Memory: a fact can be corrected in one step with its history kept, a checked pair of different entities is no longer listed as a possible duplicate, and a fact can no longer point from an entity to itself.
- The tools print their usage on `--help` and stop on an unknown command or flag instead of running.

Coming from 0.1.0, which has no `instance.py update`: take this release once by hand, as SETUP.md's "Later: engine updates" says. Later releases arrive with the Saturday run.

## 0.1.0

### What changes in your paper
The first tagged state of the engine: daily issues with stories scored against a fixed bar and grounded in verbatim quotes, a knowledge graph as the paper's memory, named theses scored when they resolve, the Saturday dreaming run that consolidates the memory, the Sunday week-ahead planner, podcasts as claims, and the reply box that the next run reads first. A run started by hand on a day already published does its checks and handles replies, but prints no second edition.
