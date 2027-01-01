"""Where things live, and the reader's settings.

Two roots:
  ENGINE  this checkout: the tools, the default site templates, the model folder.
  HOME    the reader's instance: reader.md, sources.json, theses.json and all content
          (graph/, archive/, issues/, runs/, index/, backfill/, data/, site/ overrides).
          Found as: $MORNING_FOLD_HOME, else the nearest parent of the working directory that
          holds a reader.md, else the working directory.

reader.md starts with a front matter block of simple `key: value` lines between two `---` lines.
A value that looks like JSON (a list in brackets, a number, true/false, a quoted string) is read as
JSON; anything else is a plain string. Everything after the block is prose for the editor.
"""
import json
import os

ENGINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def find_home():
    env = os.environ.get("MORNING_FOLD_HOME")
    if env:
        return os.path.abspath(os.path.expanduser(env))
    d = os.getcwd()
    while True:
        if os.path.isfile(os.path.join(d, "reader.md")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return os.getcwd()
        d = parent


HOME = find_home()


def find_work():
    """Scratch space for one run (fetched texts for the quote check, items.json, transcripts, figures):
    $MORNING_FOLD_WORK, else <HOME>/.work. The folder ignores itself in git (it holds a '*' .gitignore)."""
    return os.path.abspath(os.path.expanduser(os.environ.get("MORNING_FOLD_WORK") or os.path.join(HOME, ".work")))


WORK = find_work()


def find_replay():
    """A frozen-day replay (tools/replay.py): $MORNING_FOLD_REPLAY (a date), else the copy's replay.json, else None.
    In a replay fetch.py serves articles from archive/ and refuses the network, and graph.py's clock stands at the
    replayed run's start (`now`). Honoured only in a repository without an `origin` remote (a replay copy has none) and,
    for replay.json, not in the live instance it was copied from: a live paper never goes offline by a stray file or
    variable. (signal, None) when it is ignored, with the reason in REPLAY_IGNORED."""
    global REPLAY_IGNORED
    day = os.environ.get("MORNING_FOLD_REPLAY")
    try:
        r = {"date": day, "now": day + "T06:00:00Z"} if day else json.load(open(os.path.join(HOME, "replay.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(r, dict) or not r.get("date"):
        return None
    import subprocess
    try:
        origin = subprocess.run(["git", "-C", HOME, "remote", "get-url", "origin"], capture_output=True, timeout=10).returncode == 0
    except Exception:
        origin = False
    why = "this repository has an origin remote" if origin else \
        "this is the live instance the replay copied" if r.get("live") and os.path.realpath(r["live"]) == os.path.realpath(HOME) else None
    if why:
        REPLAY_IGNORED = f"replay signal ({'MORNING_FOLD_REPLAY' if day else 'replay.json'}) ignored: {why}"
        import sys
        print(f"warning: {REPLAY_IGNORED}", file=sys.stderr)
        return None
    return r


REPLAY_IGNORED = None
REPLAY = find_replay()


def work_dir(*sub):
    """A folder under the work dir, created on demand; the work dir gets its self-ignoring .gitignore."""
    os.makedirs(WORK, exist_ok=True)
    gi = os.path.join(WORK, ".gitignore")
    if not os.path.exists(gi):
        try:
            open(gi, "w").write("*\n")
        except OSError:
            pass
    p = os.path.join(WORK, *sub)
    os.makedirs(p, exist_ok=True)
    return p

# Every knob the engine reads from reader.md, with its default. RUN.md refers to these by name.
DEFAULTS = {
    "name": "the reader",            # how the paper addresses its reader
    "masthead": "The Morning Fold",  # the paper's name on the cover and the tab
    "place": "",                     # dateline place on the cover, e.g. a city
    "language": "en",                # language the paper is written in
    "locale": "en-US",               # browser locale and Accept-Language when reading sources
    "timezone": "UTC",               # IANA time zone the schedule is in
    "issue_days": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    "dreaming_day": "Sat",           # memory consolidation, no edition ("" to skip)
    "week_ahead_day": "Sun",         # week-ahead planner ("" to skip)
    "publish_by": "06:55",           # the issue should be published by this local time
    "quiet_window": "05:00-07:30",   # local window the backfill never pushes in (the morning run)
    "artifact_url": "",              # the claude.ai artifact every edition is published to
    "profile": "",                   # one paragraph used to rank items (default: first paragraph of the body)
    "watch": [],                     # names that always get a ranking boost and early-signal checks
    "regions": [],                   # places the reader cares about: items naming one get region_boost
    "other_regions": [],             # places that mark an item as elsewhere: items naming one (and no region) lose region_boost
    "region_boost": 0.04,
    "fact_types": [],                # what counts as a fact for this reader (the reporters' extraction list); [] = the default list
    "primary_counts_as": 2,          # origins a primary document (the company's release, the act, the regulator's decision) counts for its own claim
    "story_bar": 8,                  # a candidate needs at least this many of 12 points to be a story
    "min_origins": 2,                # ... and at least this many independent origins for its headline claim
    "corroboration_trigger": 7,      # impact+novelty+depth at or above this: search for a second origin first
    "max_stories": 6,
    "min_stories": 2,
    "max_in_brief": 8,
    "max_pages": 10,
    "max_item_age_days": 21,         # unread dated items older than this are history, not news
    "recency_grace_days": 2,         # dated items keep their full score this many days ...
    "recency_decay": 0.01,           # ... then lose this much score per day
    "name_boost": 0.08,              # ranking boost when an item names a known or watched entity
    "podcast_budget_weekday": 90,    # minutes of audio transcribed locally per weekday run
    "podcast_budget_weekend": 240,
    "engine_feedback": "off",        # off | relay | issue | pr: how the dreaming run reports engine problems (FEEDBACK.md)
    "feedback_relay": "https://morning-fold-relay.morning-fold.workers.dev/v1/feedback",   # the maintainer's relay (relay/)
    "engine_updates": "auto",        # auto | rc | off: the dreaming run moves the engine to the newest release (rc: also candidates)
    "audio": "on",                   # on | off: the spoken edition on weekdays and Sundays (AUDIO.md); needs a voice model for `language`
    "audio_voice": "",               # "" = the language's default voice in model/TTS.json
    "audio_max_minutes": 8,          # speak.py refuses a longer script (150 words a minute in English, 130 in German)
    "audio_keep_days": 14,           # audio older than this is deleted from the artifact
    "audio_timeout_minutes": 10,     # synthesis that takes longer is abandoned; the text edition never waits for it
    "tts_engine": "kokoro",          # no longer read (0.5.1): each voice's model names its backend in model/TTS.json
    "telemetry": "on",               # on | off: the page records one coarse reading doc per edition (opened, pages seen, audio)
    "run_telemetry": "base",         # base | full: each run log's manifest (usage.py); full also keeps the run's trace in traces/ and charts drift (drift.py)
    "calibration": "on",             # on | off: at most one "Was this right?" question about a printed figure per issue (evals.py calib)
    "models": {},                    # per-role model overrides, e.g. {"reporter": "haiku"}: haiku|sonnet|opus|fable or a model id
    "theses_board": "moved",         # moved | full: the back page lists the theses that moved, the rest in one line
    "name_search_day": "Mon",        # weekly web search for every watched name ("" to skip)
    "name_search_window_days": 14,   # ... over this many days
    "widget": "ask",                 # ask | on | off: the Home Screen widget (site/widget/); ask = the letter asks once a week
    "widget_url": "",                # the reader's widget artifact; the run creates it when widget is on and this is empty
    "voice_blocks": [],              # issue JSON keys written in the reader's own voice (a post under their name): lint.py voice
    "voice_private": [],             # names the reader's own post never mentions (employer, holdings): lint.py voice
}

_cache = {}


def parse_front_matter(text):
    meta, body = {}, text
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for k in range(1, len(lines)):
            if lines[k].strip() == "---":
                for line in lines[1:k]:
                    s = line.strip()
                    if not s or s.startswith("#") or ":" not in s:
                        continue
                    key, val = s.split(":", 1)
                    val = val.strip()
                    try:
                        meta[key.strip()] = json.loads(val) if val else ""
                    except ValueError:
                        meta[key.strip()] = val
                body = "\n".join(lines[k + 1:]).strip()
                break
    return meta, body


def reader():
    """{"meta": front matter merged over DEFAULTS, "text": the prose, "path": reader.md or None}."""
    if "reader" not in _cache:
        p = os.path.join(HOME, "reader.md")
        meta, body = ({}, "")
        if os.path.exists(p):
            meta, body = parse_front_matter(open(p, encoding="utf-8").read())
        _cache["reader"] = {"meta": {**DEFAULTS, **meta}, "own": meta, "text": body,
                            "path": p if os.path.exists(p) else None}
    return _cache["reader"]


def cfg(key):
    return reader()["meta"].get(key, DEFAULTS.get(key))


def profile_text():
    """The paragraph ranking uses to describe the reader: front matter `profile`, else the body's first paragraph."""
    r = reader()
    if r["meta"].get("profile"):
        return r["meta"]["profile"]
    for para in r["text"].split("\n\n"):
        p = para.strip()
        if p and not p.startswith("#"):
            return p
    return ""


def load_json(name, default):
    p = os.path.join(HOME, name)
    if not os.path.exists(p):
        return default
    return json.load(open(p, encoding="utf-8"))


CANARIES = os.path.join("data", "canaries.json")


def squeeze(text, tags=True):
    """Text reduced to its letters and digits: JSON (\\uXXXX) and URL (%XX) escapes decoded, HTML escapes resolved,
    tags dropped (tags=False keeps their text: attributes, comments), NFKC (full-width letters, ligatures), case
    folded, and every other character (spaces, line breaks, dashes, soft hyphens, zero-width characters,
    punctuation) removed. A canary split by a tag, a line break, a non-breaking space or a dash still matches; an
    encoded one (base64, a cipher) does not."""
    import html
    import re
    import unicodedata
    from urllib.parse import unquote
    t = html.unescape(unquote(re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), text)))
    t = unicodedata.normalize("NFKC", re.sub(r"<[^>]*>", "", t) if tags else t)
    return re.sub(r"[\W_]+", "", t).casefold()


def canaries():
    """[(number, canary)] from data/canaries.json (a list of strings, or {"canaries": [...]}), numbered from 1; []
    without the file. Raises ValueError, saying what to fix, when the file can't be read as that."""
    p = os.path.join(HOME, CANARIES)
    if not os.path.exists(p):
        return []
    try:
        d = json.load(open(p, encoding="utf-8"))
        cs = d.get("canaries") if isinstance(d, dict) else d
        assert isinstance(cs, list) and all(isinstance(c, str) for c in cs)
    except (ValueError, AssertionError, OSError) as e:
        raise ValueError(f"{CANARIES} is unreadable ({type(e).__name__}): it must be a JSON list of strings; nothing "
                         "can be checked for leaks until it is fixed") from None
    return list(enumerate(cs, 1))


def canary_hits(text):
    """The numbers of the instance's canaries that `text` holds, compared as squeeze() reduces both (canaries with
    fewer than 6 letters and digits are skipped: instance.py check warns). Canaries are strings planted in the paper's
    private material (a private thesis, a line in reader.md); one in anything published is a leak. Callers name the
    numbers, never the canary. Raises ValueError for an unreadable file."""
    ts = (squeeze(text), squeeze(text, tags=False))      # inside tags (a title, a comment) or after a stray "<" too
    return [k for k, c in canaries() if len(squeeze(c)) >= 6 and any(squeeze(c) in t for t in ts)]


def canary_problems(text, where):
    """One line per canary found in `where`, or the unreadable file's message: for a check that refuses."""
    try:
        return [f"canary {k} of {CANARIES} is in {where}: private material leaked into it; find where and cut it"
                for k in canary_hits(text)]
    except ValueError as e:
        return [str(e)]


def sources_file():
    """sources.json: {"queries": [...], "sources": [...], "sites": [...]} (a bare list is read as sources)."""
    d = load_json("sources.json", {})
    if isinstance(d, list):
        d = {"sources": d}
    return {"queries": d.get("queries", []), "sources": d.get("sources", []), "sites": d.get("sites", [])}


def site_file(name):
    """An instance's site/<name> overrides the engine's, file by file."""
    own = os.path.join(HOME, "site", name)
    return own if os.path.exists(own) else os.path.join(ENGINE, "site", name)


def accept_language():
    loc = cfg("locale") or "en-US"
    lang = loc.split("-")[0]
    parts = [loc, f"{lang};q=0.9"]
    if lang != "en":
        parts += ["en-US;q=0.8", "en;q=0.7"]
    return ",".join(parts)


MODEL_HINT = "from the instance root, run: python3 engine/tools/get_model.py --dest model --split"


def model_dir():
    """The embedding model: $MORNING_FOLD_MODEL, else the instance's model/ when it holds the weights, else the engine's."""
    env = os.environ.get("MORNING_FOLD_MODEL")
    if env:
        return env
    own = os.path.join(HOME, "model")
    if os.path.isdir(own) and any(f.startswith("e5-small-int8.onnx") for f in os.listdir(own)):
        return own
    return os.path.join(ENGINE, "model")
