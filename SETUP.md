# Setting up a reader's Morning Fold

Instructions for Claude. A user pointed you at this engine and wants their own Morning Fold. Work through the steps in order, in their session, and tell them what you are doing at each step. Everything personal you learn goes into **their private instance**, never into this engine.

```
their-fold/                  PRIVATE repo, one per reader
  reader.md                  who they are: profile, beats, watch list, language, schedule, story bar
  sources.json               where the paper reads (feeds, pages, newsrooms, podcasts, calendars) + ranking queries
  theses.json                the forecasts the paper starts with
  site/                      optional overrides: theme.css, or whole templates
  graph/ archive/ index/ issues/ runs/ data/ backfill/ model/    everything the paper learns and writes
  CLAUDE.md                  "this is an instance: follow engine/RUN.md"
  engine/                    THIS repo, as a git submodule (public, read-only from here)
```

Why a submodule: a private repo cannot be a fork of a public one, and with the engine as a submodule a `git add -A` in the instance can never push content into the public engine.

## 0. Check the ground
- Is there an instance already? If the working directory (or a parent) has a `reader.md`, you are in one: do not set up again; follow `RUN.md`, or change what the user asks in `reader.md` / `sources.json` / `theses.json`.
- Tools: `git`, `python3` (3.10+), and `gh` logged in (`gh auth status`). Without `gh`, ask the user to create an empty private repository on their git host and give you its URL.
- Note the engine's public **https** URL for the submodule: start from `git -C <this engine checkout> remote get-url origin`; turn an ssh form (`git@host:owner/repo.git`) into `https://host/owner/repo.git`, and check that `git ls-remote <url>` works without credentials (the scheduled cloud run clones it anonymously). A local path is not usable. If the checkout has no `origin` remote (a downloaded archive, a copy), ask the user for the engine's public repository URL; do not use a local path.
- Install the dependencies for this session: `python3 -m pip install -r <engine>/requirements.txt` (in a venv if the system Python refuses). The model comes in step 2a, inside the instance.
- The headless browser, for sources that block plain requests: `python3 -m pip install playwright && python3 -m playwright install chromium`. If the environment keeps browsers elsewhere, set `PLAYWRIGHT_BROWSERS_PATH` before both the install and the runs. Without it, such sources fail and fall back to WebSearch.

## 1. Interview the user
Three short rounds, one message each. Propose a default for every question, so "yes" or "default" is a full answer. Confirm a summary of all three rounds before writing anything.

**Round 1: who and what**
1. Your name (as the paper should address you), the city for the dateline, and the regions or countries your news is about.
2. What do you do, and what is the paper for? (Role, team, what you want to be better at or known for.)
3. Your beats, most important first: three to six topics. For each, what counts (examples of news you'd want) and what doesn't.
4. Which companies, organisations and people should it watch closely? Any you have a personal stake in (employer, investments)? The paper treats those strictly from public sources.
5. What counts as a fact for you? For example: people moves, deals, launches, results; or bills, rulings, consultations, approvals, projects; or studies and datasets. (Becomes `fact_types` and the "Facts that count" section of `reader.md`; the reporters extract exactly that.)
6. Anything it must never cover or never say?

**Round 2: the paper**
7. **Language**: which language should the paper be written in (propose the one the user writes to you in), and which languages do your sources write in? Sets `language` and `locale`. Quotes always stay in their original language. The page's own labels (page turning, reply box, buttons, player, the week page's headings) come in English and German, by the base of `language` (`de-AT` is `de`); any other language gets the English labels.
8. **Schedule**: your time zone (propose the one this computer is set to), which days you want an issue (default Monday to Friday), and by what time it should be ready (default 06:55). The Sunday week-ahead and the Saturday memory pass (default: both)? Work out the start time (step 8) and say it back in their time zone.
9. Name of the paper (default "The Morning Fold"), tone (plain, dry, opinionated?), and should "My read" give advice or stay analysis?
10. **Engine problems**: "Send engine problems the paper finds to the engine's maintainer? Generic, leak-checked text only, to a server the maintainer runs." Propose yes: `engine_feedback: relay`; no: `off`.
11. **Look**: tell them the paper starts in the default mf look (warm paper, night ink, a blue for links, a small sun-orange rule; a night-blue dark version) and that you will show it in step 3a before anything is published. Ask now only whether they already have a colour or font in mind.
12. **Audio**: "A spoken edition of each weekday issue, about eight minutes, plus two minutes on Sunday, made on the run's own machine and played from the page?" Propose yes when the language is English or German (`audio: on`, voice chosen in step 3b). For any other language there is no voice yet: say so and set `audio: off`.

**Round 3: sources and forecasts**
13. Sources you already trust or read: sites, newsletters with a web archive, regulators, company newsrooms, registers or databases.
14. **Podcasts**, as their own question: which professional podcasts in your field are must-hears (group "trade": relevant episodes read in full), and which shows do you listen to anyway, on any topic (group "heard": only episodes touching your beats, for the "You heard it" column)?
15. **Recommendations**: do you want me to search for feeds, sites and podcasts you haven't named? If yes, step 4 starts with that search and you pick from a shortlist.
16. Two or three things you expect to happen in your field in the next 6 to 18 months (these become the first theses: named forecasts with a date and a probability).

## 2. Create the private instance
The instance is a **sibling** of the engine checkout, never inside it: `cd` to the engine's parent folder (or wherever the user keeps code) first.
```bash
gh repo create <their-name>-fold --private --clone      # ALWAYS --private
cd <their-name>-fold
git checkout -b main 2>/dev/null || git branch -M main   # runs push to main
git submodule add <engine https url> engine
T=$(git -C engine tag --list 'v*' --sort=-v:refname | grep -v -- -rc | head -1)
if [ -n "$T" ]; then git -C engine checkout -q "$T"; fi   # the latest release; with none yet, main's current commit
python3 engine/tools/instance.py init .
```

### 2a. The model, before any tool runs
The submodule has no model (weights are never in the engine repository). From the instance root:
```bash
python3 engine/tools/get_model.py --dest model --split
```
It downloads multilingual-e5-small (int8 ONNX, about 135 MB; licence MIT for the base model), verifies the checksums and writes it in parts under 100 MB, which you commit with the instance so scheduled cloud runs don't download it each morning. Every graph and ranking command needs it; their error message, and `instance.py check`, say exactly this command when it is missing.
Tell the user plainly: **this repository must stay private.** It will hold their profile, their interests, their employer and investments, and every article the paper reads. Never make it public, never add it to a public organisation, never push it to a public remote. (`gh repo view --json visibility` should say PRIVATE; check it.)

## 3. Write the instance files
Use `engine/examples/instance/` (a fictional reader) as the **format** reference only. Its sources, queries, theses, people and companies belong to that fictional reader (the feeds are real, but chosen for her): never copy any of them. Every source comes from the user's answers or from your search in step 4; `instance.py check` warns about leftovers from the example.
- **`reader.md`**: front matter with the settings below, then the prose: a first paragraph that says who the reader is and what the paper is for (the ranking embeds it, so make it dense and specific), `## Beats` as a numbered list with priority (high / medium / low / wildcard) and what belongs to each, `Skip:` what never to print, `## Watched` organisations, people, projects or policies (mark personal stakes and say "public sources only"), `## Facts that count`, `## Voice`; optionally `## Extra pages` (a recurring page the issue adds, e.g. a weekly opinion piece on a given weekday, with what it may and may not be about) and `## Reporter notes` (extraction hints handed to every reporter, e.g. how people moves and dates are phrased in the sources' language).
- **`sources.json`**: `{"queries": [...], "sources": [...]}`. `queries`: one short ranking text per beat (keywords in the languages the sources write in). Each source: `id` ("source:<slug>"), `name`, `kind` (feed | page | newsroom | podcast | calendar | register | web), `url` (the site or listing page), `feed` (RSS/Atom when there is one), `lang`, `cadence` (daily | weekly | monthly), `status` (active | candidate), and for podcasts `group` ("trade": read in full; "heard": the reader's own shows, checked for claims). A third list, `sites`, only when a site asks about the reader (step 4).
- **`theses.json`**: a list of `{name, claim, probability, resolves, why}`. The claim says exactly what makes it true and by when; the name is short and readable. Probabilities are honest starting points, not cheerleading.
- **`site/theme.css`** (optional): written with the user in step 3a.

### reader.md settings (front matter)
| Key | Meaning | Default |
|---|---|---|
| `name`, `masthead`, `place` | how the paper addresses them; its name; the dateline place | "the reader", "The Morning Fold", "" |
| `language`, `locale` | language the paper is written in; locale for reading sources (Accept-Language, browser) | en, en-US |
| `timezone` | IANA zone the schedule is in | UTC |
| `issue_days`, `dreaming_day`, `week_ahead_day` | which run happens on which weekday (`""` skips one) | Mon–Fri, Sat, Sun |
| `publish_by`, `quiet_window` | issue ready by; window the backfill never pushes in | 06:55, 05:00-07:30 |
| `artifact_url` | the claude.ai artifact every edition is published to (set after step 7) | "" |
| `watch` | names that always get a ranking boost and early-signal checks | [] |
| `regions`, `other_regions`, `region_boost` | items naming one of `regions` rank a little higher; items naming only `other_regions` a little lower | [], [], 0.04 |
| `fact_types` | what counts as a fact for this reader (the reporters' extraction list) | [] = default list in `run/reporter-brief.md` |
| `primary_counts_as` | how many origins a primary document counts for its own claim | 2 |
| `profile` | override for the ranking paragraph | first paragraph of the body |
| `story_bar`, `min_origins`, `corroboration_trigger` | story bar: points of 12, independent origins, when to search for a second origin | 8, 2, 7 |
| `min_stories`, `max_stories`, `max_in_brief`, `max_pages` | issue size | 2, 6, 8, 10 |
| `max_item_age_days`, `recency_grace_days`, `recency_decay`, `name_boost` | ranking | 21, 2, 0.01, 0.08 |
| `podcast_budget_weekday`, `podcast_budget_weekend` | minutes of audio transcribed locally per run | 90, 240 |
| `engine_feedback` | engine problems a run finds: `off` tells the reader only; `relay` sends them to the maintainer's relay (no login; generic, leak-checked text); `issue` files them on the engine's GitHub; `pr` also opens a pull request for small fixes (`issue` and `pr` need `gh` logged in; without it, use `relay`). Issues and pull requests are public: two gates check every text, but can't make it risk-free | off |
| `feedback_relay` | the relay's URL (`relay/` in the engine) | the maintainer's |
| `engine_updates` | engine releases the dreaming run installs: `auto` the newest release (major ones too), `rc` also release candidates, `off` none (`instance.py update`, see "Later: engine updates") | auto |
| `audio`, `audio_voice` | the spoken edition (`on` or `off`, `engine/AUDIO.md`; English and German only); the voice, `""` = the language's default (`af_heart`; German `juergen`, `audio_voice: martin` for the earlier German voice) | on, "" |
| `audio_max_minutes`, `audio_keep_days`, `audio_timeout_minutes` | longest script; days an episode stays on the page; minutes after which synthesis is abandoned | 8, 14, 10 |
| `telemetry` | `on`: the page keeps one coarse reading record per edition (step 9); any other value: none | on |
| `run_telemetry` | what each run records about itself, in the paper's repository only: `base` a manifest in the run log (models per role, tokens, compactions, failures); `full` also the run's trace in `traces/` (one span per agent, a few KB a run) and the weekly drift tripwire (`tools/drift.py`) | base |
| `calibration` | `on`: at most one letter question per issue, "Was this right?" about one printed figure the paper is least sure of (Yes · No, skippable, never repeated); your answers check the paper's own checks (`EVALS.md`, step 7); `off`: none | on |
| `models` | a model per sub-agent role instead of the engine's choice, e.g. `{"reporter": "haiku"}`; roles `reporter`, `desk-check`, `rival-read`; values `haiku`, `sonnet`, `opus`, `fable` or a model id | {} |
| `theses_board` | `moved`: the back page lists the theses that moved and one "Unchanged" line; `full`: every open thesis | moved |
| `name_search_day`, `name_search_window_days` | the weekday the issue run searches the web for every watched name (`""` skips it); how many days back | Mon, 14 |
| `voice_blocks`, `voice_private` | the issue JSON keys whose text is in your own voice (a post you may publish under your name, e.g. `["point_of_view"]`); names that text never mentions (your employer, your holdings). The run's check warns on invented first-person experience and on those names, before publishing; both stay in your paper only | [], [] |
| `widget`, `widget_url` | the Home Screen widget for an iPhone or iPad (`engine/site/widget/`, iOS 26.4 or later, the newest Claude app): `ask` the letter asks once a week until Yes or No; `on` the run creates the widget, fills it after each edition and writes its address to `widget_url`; `off` none. `widget_url` stays empty until the run created it | ask, "" |

Runs merge only `main` and branches named like the cloud's session branches (`claude/<name>-<suffix>`, `main-<suffix>`, the suffix six lower-case letters and digits) that change `runs/` or `graph/`; they delete such a branch once `main` holds it and its suffix has a digit. Any other branch is listed as skipped and never merged. Don't give your own branches such names.

Values are `key: value` lines; lists and quoted strings are JSON (`issue_days: ["Mon", "Wed", "Fri"]`). `python3 engine/tools/instance.py check` validates all of it. The tools read `locale`, `timezone`, `quiet_window`, `profile`, `watch`, `regions`, the ranking keys, `podcast_budget_weekday`, the audio keys, `telemetry`, `run_telemetry` and the masthead/place/language (templates); the rest (story bar, issue size, schedule, `name`) is read by the editor from `graph.py brief`. Set `quiet_window` to the scheduled run's start time through `publish_by` plus 30 minutes (step 8).

### 3a. Look and feel
Show the user the default design before anything is published, and adapt it with them.
1. `python3 engine/tools/site.py template issue --out .work/preview.html` renders the edition template with its fictional sample pages, their masthead and place, and the current `site/theme.css`. Open it for them (`open` on macOS, `xdg-open` on Linux), or send them the file in a remote session.
2. Offer two answers: keep the mf look (the default), or their own colours. Say what can change: accent colour, paper and page colours, ink, the sun colour of the masthead rule (`--sun`), and the display, body and mono fonts (any Google Font). The page has a light and a dark version; show both. Text colours on their page and paper should keep at least 4.5:1 contrast.
3. For changes, write only the changed tokens to `site/theme.css` (token names: the template's `:root`; format: the example's `site/theme.css`, including its two dark-mode blocks; a font needs an `@import` of the web font at the top). Re-render and show again until they say it's right. Keeping the mf look means no theme.css at all; the widget follows theme.css too.
4. Changes to structure (sections, layout) are "Overriding templates" below; offer them only if the user asks.

### 3b. The voice
Only with `audio: on` (round 2).
1. Install the audio extra: `python3 engine/tools/speak.py install`. Tell the user it installs phonemizer and the espeak-ng library, which are GPL-3.0-or-later, on this machine; the engine contains none of their code. For a German paper it also installs Pocket TTS and torch (CPU only, about 0.9 GB more).
2. `python3 engine/tools/speak.py models --download <language>` fetches the voice's model (about 120 MB for English, 225 MB for German `juergen`, 330 MB for `martin`) into `~/.cache/morning-fold/tts/` and verifies its checksums. It is never committed to the instance.
3. `python3 engine/tools/speak.py sample --out .work/voices` renders 20 seconds per voice offered for the paper's language (English three, German two). Play them (`afplay` on macOS, `xdg-open` on Linux), or send the files in a remote session. Write the user's pick as `audio_voice`; the default needs no entry.
4. Write `data/pronunciation.json` as `{}`. It needs no input from the user: every run hints the names the voice would say wrong and adds them to the list itself (`engine/AUDIO.md`, "Pronunciation"). Optional: when the user names a hard name now, add it with a hint (`de`, `en` or `/ipa/`), write a sentence with it to `.work/names.md`, run `python3 engine/tools/speak.py synth .work/names.md --out .work/names.mp4` and play it.

### 3c. Optional: canaries (a leak tripwire)
- Where: `data/canaries.json` in the instance (never the engine), a JSON list of made-up strings, each with at least 8 letters and digits, digits among them, and found nowhere else (`["Quillmoss-7Q4"]`; ask the user to invent them or make them up together). Plant each in the private material it guards: a private thesis's text, a line of `reader.md`.
- What happens: a page, week page, widget data or audio script holding one (also split by spaces, tags or dashes, in any case) is refused before publishing, and the run's record raises its one alarm (`alarms`, the file and the canary's number, never the canary). `instance.py check` refuses an unreadable file and a canary the empty issue or week template already holds (it would block every page), and warns about one shorter than 8 or without a digit.

## 4. Find and test sources
**Recommendations first**, if the user asked for them (round 3): per beat, search with WebSearch for trade press, regulators' and associations' news pages, newsrooms of watched companies, research publishers and event calendars; for podcasts, `python3 engine/tools/fetch.py podcast-find "<topic>"` plus WebSearch. Present a shortlist grouped by beat: name, what it covers, how often it publishes, one recent headline or episode as evidence, feed yes/no. Only what the user picks goes in. Then add the sources they named themselves.

Aim for 4 to 10 article sources per beat that publish concrete facts, and a few podcasts.

**Podcasts** need their own care:
- Each needs its feed URL (`fetch.py podcast-find "<show>"`) and a `group`: "trade" or "heard" (round 3). Check the feed with `fetch.py check <feed>`: valid, with recent episodes.
- Episodes without a publisher transcript are transcribed locally with Whisper, about 13 minutes per hour of audio on 4 CPUs, inside the run. `podcast_budget_weekday` / `podcast_budget_weekend` (default 90 / 240 minutes of audio) cap it; agree the budget with the user, and start the schedule earlier for a long podcast list (step 8). Episodes over budget wait for a later run.
- Tell the user how the paper treats them: what is said on a show is reported as said, by whom, never as a confirmed fact, and never as a story's independent origin (`run/podcasts.md`).
- To start with the past year of episodes in memory, see step 6 (backfill).

**Article sources:**
- Test every candidate: `python3 engine/tools/fetch.py check <url>` (status, feed found, whether the browser was needed). Prefer the feed when one exists. A page that only works in the browser needs Playwright in the scheduled environment; note it.
- **A site that asks who is reading** (`check` shows its words as `site_says`): tell the user what it wants and that sharing can't be taken back. They decide what it gets and where this paper keeps it; a cloud session starts from a fresh copy of this repository, and what is in the repository is on its server too. Work out with them how a run fetches such a page, write the entry (`engine/run/sites.md`) and try it with `fetch.py hand-in` and `article`.
- Then `python3 engine/tools/graph.py seed --sync` and `python3 engine/tools/fetch.py sources --top 20`. This reads every source once, **sets the first_seen baseline** (undated links already on listing pages count as backlog, so later issues aren't flooded with old items), and shows what the ranking puts on top. Warning: the baseline also drops everything currently on undated listing pages, which for a reader who relies on regulator or ministry pages without feeds can leave the first issue nearly empty. For the first issue only, you may read with `fetch.py sources --no-baseline` (undated links count as today's news); every later run uses the baseline. Items dated ahead (consultation deadlines, hearings) appear under `upcoming`, not in the ranking. If the top is off-beat, sharpen the profile paragraph and the `queries`, then re-rank without fetching: `python3 engine/tools/fetch.py rank .work/items.json`.
- Drop or demote sources that fail or only produce noise: change their `status` in `sources.json` ("dead", or "candidate") and run `graph.py seed --sync`, which copies url, feed, kind, group, lang, cadence and status from the file onto existing Source nodes (`seed` alone only adds missing ones). `fetch.py sources` reads sources with status active, seed and candidate; "dead", "trial" and "citation" are not read. A Source the run creates for an article it cites gets `citation`; a Source without a status counts as `citation` unless `sources.json` declares it. Keep the list short and good; the paper adds candidates as it goes.

## 5. The check
- The model is in `model/` since step 2a; commit it with the instance.
- `python3 engine/tools/instance.py check` must say `"ok": true`. Fix every problem; read the warnings.
- `python3 engine/tools/instance.py hook` writes `.claude/settings.json`: in every cloud session its SessionStart hook installs what the engine needs and the environment's cached setup lacks (the audio extra too), so no engine change ever needs the environment's settings changed.
- Commit: `git add -A && git commit -m "Set up the Morning Fold" && git push -u origin main`.

## 6. Optional: backfill
If the user wants the paper to start with a memory (people moves, deals, what was said on their podcasts over the last year), follow `engine/BACKFILL.md` on their own computer. It is long-running and can come after the first issue.

## 7. The first issue
Run an issue by following `engine/RUN.md` and `engine/run/issue.md` in this session, start to finish, so the user sees it work. Differences on the first run:
- There is no artifact yet. Publish the checked page as a **new** artifact with the Artifact tool. The page needs three capabilities: the database (replies, answers, reactions, reading records and the audio docs, readable and writable by the owner only), viewer identity (so only the owner sees the box and the buttons) and assets (the audio episodes the run uploads). The declaration a working Morning Fold uses is `{"db":{"rules":[{"path":"","read":"owner","write":"owner"}]},"user":{},"assets":{}}`; load the `artifact-capabilities` skill first and adjust if its current contract differs. Only this first publish passes `capabilities`; every later run publishes to the same URL without them, so the declaration is kept. The one exception is a declaration an engine update leaves in `data/pending_capabilities.json`, passed once by the next publishing run (`engine/run/issue.md`, step 7).
- Write the artifact's URL into `reader.md` as `artifact_url`, commit, push.
- Show the user the page, the Reply box on the back page, and ask for their first reactions there.

## 8. Cloud run, phone and schedule
Goal: the paper runs in the cloud every morning while their computer sleeps, and lands on their phone. **Do everything you can yourself. For the few steps only the user can do, guide one step at a time:** say exactly where to click and what to choose, wait for "done", verify, then give the next step. Never put several click-steps in one message; many users are not technical.

Before starting, ask: is their Claude plan Pro, Max, Ultra, Team or Enterprise? Cloud runs need one of these; on Team and Enterprise an admin must have scheduled tasks turned on, and on Enterprise their seat must include Claude Code. Without one, use the local fallback at the end of this step.

**You prepare, without the user:**
- The setup script: copy `engine/tools/env_setup.sh` to the clipboard (`pbcopy < engine/tools/env_setup.sh` on macOS; `wl-copy` or `xclip -sel c` on Linux) and save a copy as `.work/setup-script.txt` in case the clipboard is lost. The cloud never reads this file from the repository, and it never has to be pasted again: whatever a later release needs, the paper's session hook (`engine/tools/session_start.sh`) installs or fetches at the start of each session.
- The schedule: start time about two hours before `publish_by`, earlier with many podcasts to transcribe (step 4); as cron `CRON_TZ=<their timezone> <min> <hour> * * *` (a cron without `CRON_TZ` is UTC and drifts an hour with daylight saving). Say the start time back to them in their time zone; set `quiet_window` from it (step 3).

**The user does, one step at a time:**
1. **Give the cloud access to the private repository.** Easiest: ask them to type `/web-setup` in this Claude Code session (it hands their GitHub login to claude.ai). If that isn't available, open `https://github.com/apps/claude` for them (`open <url>`): Install (or Configure), choose their account, "Only select repositories", pick the instance repository, Save.
2. **Create the cloud environment.** Open `https://claude.ai/code` for them. Then, one at a time: click the environment selector (the first control in the row under the message box) → "New environment"; name it "Morning Fold"; **Network access: Full**; **Setup script**: paste (it is on the clipboard); **Environment variables**: leave them empty; click "Add environment". Ask them to confirm the name.
3. **The phone (optional, the best experience).** The edition arrives as a notification and opens on the phone. Install the Claude app (App Store or Google Play), sign in with the **same account** as claude.ai, and **allow notifications** when the app asks. If they missed that prompt: phone Settings → Notifications → Claude → Allow.

**Then you again:**
4. **Create the scheduled task** with the `schedule` skill (`/schedule`), or the scheduled-task tools if this session has them. Repository: their instance. Environment: the one from step 2 (look its id up; never invent one). Prompt: `Follow engine/RUN.md.` Schedule: the cron prepared above. Turn push notifications on if they set up the phone. If a tool asks the user to approve, tell them in one line what they are approving.
   - **Model: name none.** Leave `model` out of the request (on the task's page: "Default"), whatever default the skill suggests. The task then follows the plan's default model; a named one stays for good, also when a newer one is out. It is the editor's model only: the reporters' is the engine's choice.
   - **Connectors: none.** Left unsaid, the task gets every connector of their Claude account (mail, calendar, GitHub), and a run may use them without asking while it reads strangers' web pages. The paper needs none of them; access to the repository comes from step 1. Tell them so and, once they agree, create the task with `clear_mcp_connections: true`.
   - Read the task back: it names no model and lists no connectors.
5. **Run it once now** (run-now), and explain the page (step 9) while it works. Then `git pull` and read the run log in `runs/`. Check:
   - On the day of the first issue (step 7) the edition is already out, so this run only checks and writes `runs/<date>-check.json`; that is the log to read. To test publishing too, start it with a prompt that asks for a second edition, or wait for the first scheduled run.
   - `environment_cached` is true. False means the setup script didn't run or wasn't cached: in step 2, check that the script was pasted whole.
   - The engine was there. If git couldn't fetch it, the run downloaded it instead (the run log says which way it came): the paper works, but takes no engine updates until git can. Attach only the paper's repository to the task: with a second one the session starts in the folder above both, and the paper's session hook doesn't run.
   - No source failed for network reasons, and the page was published.
   - With `audio: on` (on a weekday): the run log's `audio` has `seconds`, and the cover shows "Listen". `skipped_reason: "audio extra not installed"`: the run log's `session_start` says whether the hook ran (`hook_ran`) and what the install did (`audio_extra`); a missing hook is `python3 engine/tools/instance.py hook`, committed.
   - On the phone: a notification arrived, and the link opens the edition. If not: same account in the app? Notifications allowed in the phone's settings?
   Fix and run again until all of these hold. Then tell them: runs approve their own tool use; if a run ever stops to ask, the question is on the task's page at claude.ai/code.

Fallback: a local schedule on a computer that is on at that time. In the instance directory, a cron line such as
`30 4 * * * cd <instance path> && git pull -q && git submodule update --init -q engine && claude -p "Follow engine/RUN.md." --allowedTools "Bash Read Write Edit Agent WebSearch Artifact ArtifactData" >> runs/cron.log 2>&1`
with `CRON_TZ=<their timezone>` on the line above where the cron supports it (otherwise the time is the computer's local time), or a launchd agent on macOS with the same command. The run is unattended, so every tool it uses must be pre-approved; check the first log for a denied tool. Tell the user the computer must be awake; on macOS `pmset` can schedule a wake.

Install the dependencies on that computer once (step 0), and run the line once by hand before leaving it alone.

## 9. Explain the page to the user
- **Reply to the editor**, on every edition's back page. Whatever they type there (one line is enough) is stored with the page. The next run reads new replies first and acts on them: a preference becomes a lasting rule, a new interest goes into `reader.md`, a correction gets checked, a question gets answered in the next letter to the editor, and a thesis can be added, rephrased or dropped.
- **Questions:** the letter asks at most three, each with buttons (Yes · No, or up to four fixed answers). One tap answers; a second tap on the same button takes it back. The paper never asks a question a third time.
- **Reactions** under each story's My read: More like this · Less of this · Something's off. "Something's off" makes the next run re-check the story's claim and answer in the letter. More and Less are only counted; when three point the same way, the paper asks before it changes anything.
- Under each reply, answer and reaction the page shows one line saying what changed. Only the page's owner sees the box and the buttons.
- **Audio** (with `audio: on`): "▶ Listen · N min" on the cover once the episode is ready, usually a few minutes after the text. None on Saturday; on Sunday only when the week has at least two things to watch. Episodes are deleted after `audio_keep_days` (14).
- **Reading telemetry** (with `telemetry: on`, the default): the page keeps one record per edition in its own database, readable only by the owner, with exactly these fields: `edition`, `kind`, `opened_at` and `last_open` (first and last open), `opens` (how often), `pages_seen` (which page ids), `reached_back_page`, `audio` (`started`, `finished`, and `seconds`, the furthest second played), `updated_at`. Nothing else: no time per page, no scroll positions, nothing about the device. It never changes what the paper prints; it only lets the paper ask, for example whether to keep the audio. `telemetry: off` (any value but `on`) stops it from the next edition on; records already stored stay in the page's database.

## Later: engine updates
The instance runs the engine's latest release tag, never `main`. The dreaming run keeps it current (`engine_updates`): `instance.py update` moves `engine/` to the newest release, self-tests it with the new tools and returns to the previous commit on a failure; the run commits the pointer and tells the reader what changes. By hand, from the instance root:
```bash
python3 engine/tools/instance.py update --check     # what would change: changelog and instance_changes
python3 engine/tools/instance.py update             # needs_migration: make the instance_changes, then update --verify
python3 engine/tools/sync_snippets.py --instance    # only if the instance overrides whole templates in site/
git add engine && git commit -m "Engine <current> → <target>" && git push
```
An instance whose engine predates releases (its `instance.py` has no `update`) takes its first release by hand with these two lines, then `instance.py check` and the commit above:
```bash
git -C engine fetch --tags
git -C engine checkout "$(git -C engine tag --list 'v*' --sort=-v:refname | grep -v -- -rc | head -1)"
```
To undo an update: `git revert --no-edit` that commit, then `git submodule update engine`; `update` then skips that release and takes the next newer one.

## Overriding templates
- Colours and fonts: `site/theme.css` (tokens only). The tools pour it into the template's `fold-theme` slot.
- Anything more: copy `engine/site/issue_template.html` (or the week template, `desk_snippet.html` or `audio_snippet.html`) into the instance's `site/` and edit it there. The instance file wins over the engine's, file by file (`python3 engine/tools/site.py which`). Keep the contract described at the top of each template: sample pages inside `<main>` marked `data-sample`, the REPLY and AUDIO markers, the theme slot. After editing a snippet, `python3 engine/tools/sync_snippets.py --instance` copies it into the instance's templates. You then own that copy: engine improvements to the template, a new default look included, no longer reach it until you merge them by hand. The widget takes its colours only from `site/theme.css`, so with a copied template and no theme.css it shows the engine's default look.

## Contributing to the engine
Engine changes (a tool fix, a better method in `RUN.md` or `run/`, a template improvement) go to the engine repository, never with content:
- Work in a **separate clone** of the engine, not inside the instance's `engine/` submodule.
- Nothing personal: no names, employers, sources lists, theses, issue text, graph data or quotes from any instance. Examples in docs and templates must be fictional (extend `examples/instance/`, which is fictional).
- Before committing, grep the diff for the user's own names, employer, city and watched companies; it must find nothing.
- Test the change against `examples/instance` (`MORNING_FOLD_HOME=examples/instance python3 tools/graph.py brief`, `check_issue.py`, `fetch.py rank`) and, privately, against the user's own instance.
- **Replaying a day** tests a change on a real day of your own paper without touching it. From the instance, with the engine checkout to test (its committed HEAD is what gets copied): `python3 <engine>/tools/replay.py prepare <YYYY-MM-DD> --out <folder outside the instance>`. It prints `env` (`MORNING_FOLD_HOME`, `MORNING_FOLD_WORK`): set both, work from that folder, and run one role (a reporter batch on the day's `.work/items.json`, the desk check on its `draft.md`) or the whole run from `engine/RUN.md`, which tells a replay what to skip. The copy reads only the archive, has no remote and a blanked page URL: it never publishes, never pushes and never reaches the reader's page. For days before runs kept their inputs, `replay.py inputs <date> --out <folder>` rebuilds what it can (its `report.json` says what) and `prepare --inputs <folder>` uses it. Delete the folder when done.
- **Measuring a change** (a brief, a model for a role) on many replayed days, with fixed scorers, a judge and a decision rule written before the runs: [`EVALS.md`](EVALS.md) and `tools/evals.py`.
- Then open a pull request against the engine. How changes become releases: [`RELEASING.md`](RELEASING.md).
- Runs can do this themselves when `engine_feedback` is `relay`, `issue` or `pr` (`FEEDBACK.md`). Issues and pull requests are public. Every text and diff first passes `instance.py leakcheck`, which refuses the instance's names, sources, graph entities, theses, questions, rules and canaries, and a sub-agent that sees only `reader.md` and the text; together they lower the risk of a leak, they don't remove it.
- Filed issues and pull requests appear under the reader's own GitHub account and git identity: the gates protect the content, not the author name.
