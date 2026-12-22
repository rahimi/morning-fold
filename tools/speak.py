#!/usr/bin/env python3
"""The audio edition: a script written for the ear (AUDIO.md), spoken locally into one MP4.

  python3 tools/speak.py check SCRIPT.md [--lang en|de] [--max-minutes N]
      Validates without speaking: length (audio_max_minutes), hints, brackets, digits left in, banned words;
      warns (exit 0) about IPA hint phonemes the voice lacks, when the audio extra is installed, and, in a script
      that is not German, about unhinted words with letters outside ASCII (ä ö ü ß é ...).
  python3 tools/speak.py synth SCRIPT.md [--lang en|de] [--voice V] [--threads N] [--max-minutes N] --out EPISODE.mp4
      Speaks the script (after `check`), one sentence per call, into AAC in an MP4 (brand isom). Prints
      JSON {seconds, words, sentences, hints_applied, pronunciations_applied, model, voice, took_s}.
  python3 tools/speak.py remember SCRIPT.md
      Adds the script's inline hints to data/pronunciation.json (created when missing): term -> hint, an entry
      already there always wins, hints over more than four words or on one lower-case word are skipped. Prints JSON {added, kept}; a corrupt
      list is left untouched (a warning, exit 0).
  python3 tools/speak.py sample [--lang en|de] [--voice V] --out DIR
      A 20-second sample per voice offered for the language (or the one given), for the reader to choose.
  python3 tools/speak.py models [--download en|de [--voice V]]
      Status of the pinned voice models (model/TTS.json); --download fetches the files of the model that speaks the
      voice (default: audio_voice, else the language's default) into $MORNING_FOLD_TTS_CACHE (default
      ~/.cache/morning-fold/tts/) and verifies every sha256.
  python3 tools/speak.py install
      Installs the audio extra with this Python's pip: the pins in requirements-audio.txt and what they need from
      requirements.txt (numpy, onnxruntime, av); kokoro-onnx without its dependency and Python-version checks,
      since its Requires-Python excludes 3.14, where it runs. For a German paper also Pocket TTS and torch, CPU
      only (on Linux from the PyTorch CPU index). Exit 0 when the extra is there afterwards, else 3.

--lang defaults to reader.md's language (its base: en-GB is en), --max-minutes to audio_max_minutes (the Sunday
week-ahead passes 2), --voice to audio_voice (else the language's default in TTS.json),
--threads to half the CPUs (all of them for Pocket, which runs near real time on half). Each voice's model names
its backend in model/TTS.json: kokoro (phonemes through espeak) or pocket (plain text; German juergen). Hints in a script: [text](de) German rules, [text](en) English
sounds (also inside a German script), [text](/ipa/) exactly these phonemes. data/pronunciation.json
{"term": "hint"} adds hints to unhinted text, longest term first, whole words only. Pocket takes no phonemes: it
reads every hint as its plain text, skips the list, and gets the digits left in (years) as German words.

Needs the audio extra: speak.py install (only `check` and `models` without --download run without it). Exit codes: 0 done; 1 the script has problems (printed as JSON), a wrong call, or synthesis failed;
3 the audio extra is not installed (nothing downloaded, nothing spoken).
Licence: the engine is MIT and contains none of the following, but the audio extra installs phonemizer and
the espeak-ng library (both GPL-3.0-or-later) on this machine, and this tool calls them. Anyone who
redistributes an environment image with the extra installed is bound by the GPL for those parts. The Kokoro voice
models are Apache-2.0; the German Pocket TTS model and its voice juergen are CC BY 4.0, which asks for the credit
in model/TTS.json ("credit") wherever the model or its files are passed on (AUDIO.md, "Voices and licences").
"""
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

EXTRA = {"kokoro": ("kokoro_onnx", "phonemizer", "espeakng_loader", "av"),   # the audio extra's modules per backend
         "pocket": ("torch", "pocket_tts")}
POCKET = 'extra == "pocket"'                                  # requirements-audio.txt: only for a pocket voice
TORCH_CPU = "https://download.pytorch.org/whl/cpu"           # torch on Linux: the CPU build, never PyPI's CUDA one
SPEC = json.load(open(os.path.join(paths.ENGINE, "model", "TTS.json"), encoding="utf-8"))
CACHE = os.path.abspath(os.path.expanduser(os.environ.get("MORNING_FOLD_TTS_CACHE") or "~/.cache/morning-fold/tts"))
WPM = {"en": 150, "de": 130}
BANNED = {"de": ["Geschichte", "Meine Lesart"], "en": []}       # AUDIO.md, Register
ESPEAK = {"de": "de", "en": "en-us", "en-us": "en-us"}         # a hint's language -> espeak voice; (en) is en-us
HINT = re.compile(r"\[([^\[\]\n]+)\]\(([^()\n]+)\)")
MARK = re.compile(r"\([a-z]{2}(?:-[a-z]+)?\)")                 # espeak's language-switch flags in its output
YEAR = re.compile(r"(1[89]|2[01])\d\d")
ABBR = {"de": ["z. B.", "d. h.", "u. a.", "s. o.", "Dr.", "Prof.", "Mio.", "Mrd.", "Nr.", "bzw.", "ca.", "vgl.",
               "usw.", "etc.", "St.", "Hr.", "Hrn.", "Fr."],
        "en": ["Dr.", "Mr.", "Mrs.", "Ms.", "Prof.", "St.", "Inc.", "Ltd.", "Co.", "e.g.", "i.e.", "vs.", "etc."]}
SENTENCE_PAUSE, SECTION_PAUSE = 0.12, 0.35      # the timing approved by ear in listening tests
SAMPLE = {
    "en": "Good morning. This is your Morning Fold for Tuesday, the third of March. Halcyon Mutual says its claims "
          "assistant now settles simple glass claims without a handler, and the Northmark Insurance Authority wants "
          "every insurer to list the models that touch a customer. Here is what that means for you.",
    "de": "Guten Morgen. Hier ist deine [Morning Fold](en) für Dienstag, den dritten März. [Halcyon Mutual](en) meldet, "
          "dass ihr Schadenassistent einfache Glasschäden jetzt ohne Sachbearbeiter reguliert. Und die Aufsicht in "
          "[Northmark](en) will von jedem Versicherer wissen, welche Modelle Kunden berühren. Was das für dich heißt, "
          "hörst du gleich.",
}


def base_lang(lang):
    """reader.md's language -> the voice models' key: en-GB, EN, en_US -> en."""
    return re.split(r"[-_]", str(lang or ""))[0].lower()


def valid_hint(h):
    return h in ESPEAK or len(h) > 2 and h[0] == h[-1] == "/"


def kokoro_vocab():
    """The phonemes the voice can say: kokoro-onnx's own config.json, read without importing the extra (a model may
    carry its own vocab; this is the package's). None when the extra is not installed."""
    spec = importlib.util.find_spec("kokoro_onnx")
    try:
        loc = list(spec.submodule_search_locations or []) if spec else []
        return set(json.load(open(os.path.join(loc[0], "config.json"), encoding="utf-8"))["vocab"]) if loc else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def voice_model(lang, voice=None):
    """(name, spec) of the model that speaks `voice` (default: the language's): the one that lists it, else the
    language's kokoro model, whose voice file holds more voices than TTS.json offers."""
    models = SPEC["languages"][lang]["models"]
    voice = voice or SPEC["languages"][lang]["voice"]
    return next(((n, m) for n, m in models.items() if voice in m["voices"]),
                next((n, m) for n, m in models.items() if m["backend"] == "kokoro"))


def backends(lang, voice=None):
    """The backends the paper's voice needs (default: audio_voice, else the language's): kokoro always (the English
    voices, and check's phoneme vocab), plus the voice's own. A German paper on martin never needs torch."""
    if lang not in SPEC["languages"]:
        return {"kokoro"}
    return {"kokoro", voice_model(lang, voice or paths.cfg("audio_voice") or None)[1]["backend"]}


def extra_modules(lang=None, voice=None):
    """The audio extra's modules the voice's backends need (default: reader.md's language and voice)."""
    need = backends(base_lang(lang or paths.cfg("language")), voice)
    return [m for b in EXTRA if b in need for m in EXTRA[b]]


def missing_extra(lang=None, voice=None):
    """The audio extra's modules that are not installed (looked up, not imported)."""
    return [m for m in extra_modules(lang, voice) if importlib.util.find_spec(m) is None]


def req_name(r):
    return re.split(r"[<>=!~;\[ ]", r)[0].lower()


def extra_requirements(pocket=False):
    """(plain, no_deps): the pip arguments for the audio extra. requirements-audio.txt holds the versions; kokoro-onnx's
    own dependencies (numpy, onnxruntime) and av come from requirements.txt; the lines marked extra == "pocket"
    (torch, pocket-tts) only with pocket=True."""
    def read(name):
        return [ln.split("#")[0].strip() for ln in open(os.path.join(paths.ENGINE, name), encoding="utf-8")
                if ln.split("#")[0].strip()]
    audio = [r.split(";")[0].strip() for r in read("requirements-audio.txt") if pocket or POCKET not in r]
    core = [r for r in read("requirements.txt") if req_name(r) in ("numpy", "onnxruntime", "av")]
    return [r for r in audio if req_name(r) != "kokoro-onnx"] + core, [r for r in audio if req_name(r) == "kokoro-onnx"]


def install(lang=None):
    """Installs the audio extra into this Python, Pocket TTS and torch only when the paper's voice is a pocket voice
    (default: reader.md's language and audio_voice); returns what is still missing afterwards. On Linux torch comes
    from the PyTorch CPU index first, so PyPI's CUDA build is never fetched."""
    lang = base_lang(lang or paths.cfg("language"))
    pip = [sys.executable, "-m", "pip", "install", "-q"] + ([] if sys.prefix != sys.base_prefix else ["--break-system-packages"])
    plain, no_deps = extra_requirements("pocket" in backends(lang))
    torch = [r for r in plain if req_name(r) == "torch"]
    ok = True
    if torch and sys.platform.startswith("linux"):
        ok = subprocess.run(pip + ["--index-url", TORCH_CPU] + torch).returncode == 0
        plain = [r for r in plain if r not in torch]
    if ok and subprocess.run(pip + plain).returncode == 0:
        subprocess.run(pip + ["--no-deps", "--ignore-requires-python"] + no_deps)
    probe = "import importlib.util as u, sys; print(' '.join(m for m in sys.argv[1:] if u.find_spec(m) is None))"
    return subprocess.run([sys.executable, "-c", probe, *extra_modules(lang)], capture_output=True, text=True).stdout.split()


# ---------------------------------------------------------------- the script (pure functions, no model)
def paragraphs(md):
    """Markdown -> paragraphs of spoken text (hints kept). A heading is its own paragraph; markup is dropped."""
    out, cur = [], []
    for line in md.splitlines() + [""]:
        s = line.strip()
        head = s.startswith("#")
        s = re.sub(r"^(#+|[-*+]|>)\s*", "", s).replace("**", "").replace("*", "")
        if (not s or head) and cur:
            out.append(" ".join(cur)); cur = []
        if s and head:
            out.append(s)
        elif s:
            cur.append(s)
    return out


def spoken(text):
    """What the listener hears: hints replaced by their text."""
    return HINT.sub(lambda m: m.group(1), text)


def sentences(par, lang):
    """One paragraph -> sentences; abbreviations and hints never end one."""
    keep = []
    def hold(s):
        keep.append(s)
        return f"\x00{len(keep) - 1}\x00"
    t = HINT.sub(lambda m: hold(m.group(0)), par)
    for a in sorted(ABBR.get(lang, []), key=len, reverse=True):
        t = re.sub(r"(?<!\w)" + re.escape(a), lambda m: hold(m.group(0)), t)
    parts = re.split(r"(?<=[.?!])\s+", t)
    back = lambda s: re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], s)
    return [back(p).strip() for p in parts if p.strip()]


def pronounce(text, table):
    """Adds the pronunciation list's hints to unhinted text: longest term first, whole words, never inside a hint.
    Returns (text, count)."""
    terms = sorted((t for t in table if t.strip()), key=len, reverse=True)
    if not terms:
        return text, 0
    rx = re.compile(r"(?<!\w)(" + "|".join(map(re.escape, terms)) + r")(?!\w)")
    n, out, pos = 0, [], 0
    for m in list(HINT.finditer(text)) + [None]:
        plain = text[pos:m.start() if m else len(text)]
        plain, k = rx.subn(lambda x: f"[{x.group(1)}]({table[x.group(1)]})", plain)
        out.append(plain + (m.group(0) if m else ""))
        n += k
        pos = m.end() if m else len(text)
    return "".join(out), n


def prepared(md, table):
    """The script's paragraphs with the pronunciation list applied, and how many hints that added."""
    done = [pronounce(p, table) for p in paragraphs(md)]
    return [p for p, _ in done], sum(n for _, n in done)


def remember(md, table):
    """The script's inline hints merged into the pronunciation list: (new table, terms added, terms already listed).
    A listed term keeps its hint; a hint over more than four words is a phrase, and one lower-case word an ordinary
    word: both stay in their script."""
    hints = [(" ".join(m.group(1).split()), m.group(2)) for p in paragraphs(md) for m in HINT.finditer(p)]
    new, added = dict(table), []
    for term, hint in hints:
        if term not in new and valid_hint(hint) and len(term.split()) <= 4 and not (term.islower() and " " not in term):
            new[term] = hint
            added.append(term)
    return new, added, len({t for t, _ in hints} & set(table))


def foreign_words(pars, lang):
    """Unhinted words with letters outside ASCII in a script that is not German: the voice likely says them wrong."""
    if lang == "de":
        return []
    words = (w for p in pars for w in re.findall(r"\w+", HINT.sub("", p)))
    return sorted({w for w in words if any(c.isalpha() and not c.isascii() for c in w)})


def check(md, lang, max_minutes, table=None, vocab=False, voice=None):
    """Problems that stop synthesis, warnings that don't, plus counts. The pronunciation list is applied first, so a
    listed name with digits in it is no problem: text inside hints is never checked for digits. vocab: the voice's
    phonemes (default: kokoro_vocab(); None skips the IPA warning). voice: whose sentence limit applies (default: the
    language's voice)."""
    hints = [m for p in paragraphs(md) for m in HINT.finditer(p)]
    pars, applied = prepared(md, table or {})
    talk = [spoken(p) for p in pars]
    words = sum(len(re.findall(r"\w+", t)) for t in talk)
    limit = max_minutes * WPM.get(lang, 150)
    problems = []
    if lang not in SPEC["languages"]:
        problems.append(f"no voice model for language {lang!r} (model/TTS.json has {sorted(SPEC['languages'])})")
    if not words:
        problems.append("nothing to say: the script has no words")
    if words > limit:
        problems.append(f"{words} words, the limit is {limit} ({max_minutes} minutes); cut the script")
    for m in hints:
        if not valid_hint(m.group(2)):
            problems.append(f"unknown hint ({m.group(2)}) on {m.group(1)!r}: use de, en, en-us or /ipa/")
    for p in pars:
        bad = re.search(r"[\[\]]", HINT.sub("", p))
        if bad:
            rest = HINT.sub("", p)
            problems.append(f"unbalanced or broken hint brackets near {rest[max(0, bad.start() - 20):bad.start() + 40]!r}")
    for p, t in zip(pars, talk):
        for d in re.findall(r"\d+(?:[.,:]\d+)*", HINT.sub("", p)):
            if not YEAR.fullmatch(d):
                problems.append(f"digits left in: {d!r} (spell numbers and dates for the ear; only years stay)")
        for w in BANNED.get(lang, []):
            if re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", t, re.I):
                problems.append(f"banned word {w!r} (AUDIO.md, Register)")
    problems += paths.canary_problems(md, "the script")
    vocab = kokoro_vocab() if vocab is False else vocab
    warnings = []
    for m in (m for p in pars for m in HINT.finditer(p) if m.group(2).startswith("/")) if vocab else ():
        lost = sorted(set(clean_marks(m.group(2).strip("/"))) - set(vocab) - {" "})
        w = f"IPA hint on {m.group(1)!r}: the voice has no {' '.join(lost)} and drops it; use phonemes it has"
        if lost and w not in warnings:
            warnings.append(w)
    odd = foreign_words(pars, lang)
    if odd:
        warnings.append(f"unhinted words the {lang} voice may say wrong: {', '.join(odd)}; hint them, e.g. [{odd[0]}](de)")
    most = SPEC["languages"].get(lang) and voice_model(lang, voice)[1].get("max_sentence_words")
    long = [x for p in talk for x in sentences(p, lang) if most and len(re.findall(r"\w+", x)) > most]
    if long:
        warnings.append(f"{len(long)} sentence(s) over {most} words, where this voice may skip words; split them: "
                        + "; ".join(repr(" ".join(x.split()[:6]) + " ...") for x in long[:3]))
    return {"words": words, "max_words": limit, "paragraphs": len(pars),
            "sentences": sum(len(sentences(p, lang)) for p in pars), "hints_applied": len(hints),
            "pronunciations_applied": applied, "problems": problems, "warnings": warnings}


def clean_marks(ph):
    """espeak's switch flags stripped, ʏ -> y (Kokoro has no ʏ): what clean() does before it filters by the vocab."""
    return MARK.sub("", ph).replace("ʏ", "y")


def clean(ph, vocab):
    """espeak output -> what the model can say: switch flags stripped, ʏ -> y (Kokoro has no ʏ), then the vocab
    filter. The order matters: filtering first silently drops every short ü."""
    ph = clean_marks(ph)
    return re.sub(r"\s+", " ", "".join(c for c in ph if c in vocab)).strip()


def phonemes(sentence, lang, vocab, g2p):
    """A sentence with hints -> phonemes. g2p(text, espeak_lang) is espeak; [x](/ipa/) passes through."""
    parts, pos = [], 0
    for m in HINT.finditer(sentence):
        parts.append(g2p(sentence[pos:m.start()], ESPEAK[lang]))
        h = m.group(2)
        parts.append(h.strip("/") if h.startswith("/") else g2p(m.group(1), ESPEAK[h]))
        pos = m.end()
    parts.append(g2p(sentence[pos:], ESPEAK[lang]))
    return clean(" ".join(p for p in parts if p and p.strip()), vocab)


# ---------------------------------------------------------------- models
def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def model_files(lang, voice=None, download=False):
    """{name: local path} for the pinned files of the model that speaks the voice (default: the language's), each
    verified; download=True fetches what is missing or wrong (a download that fails its checksum is deleted and stops
    the tool)."""
    if lang not in SPEC["languages"]:
        raise SystemExit(f"no voice model for language {lang!r} in model/TTS.json")
    d = os.path.join(CACHE, lang)
    res = {}
    for name, f in voice_model(lang, voice)[1]["files"].items():
        p = os.path.join(d, name)
        if not (os.path.exists(p) and os.path.getsize(p) == f["size"] and sha256(p) == f["sha256"]):
            if not download:
                raise SystemExit(f"{lang} voice model missing or not verified ({name}): "
                                 f"python3 tools/speak.py models --download {lang}")
            import get_model
            os.makedirs(d, exist_ok=True)
            tmp = f"{p}.part.{os.getpid()}"   # a second download at the same time (the session hook's) never shares it
            print(f"downloading {name} ({f['size'] / 1e6:.0f} MB)", file=sys.stderr)
            try:
                get_model.download(f["from"], tmp)
                got = sha256(tmp)
                if got != f["sha256"]:
                    raise SystemExit(f"{name}: checksum mismatch (got {got}, expected {f['sha256']}); file deleted")
                os.replace(tmp, p)
            finally:
                if os.path.exists(tmp):
                    os.remove(tmp)
        res[name] = p
    return res


# ---------------------------------------------------------------- the backends (model/TTS.json names each model's)
def espeak_path():
    """espeak-ng ignores a data path longer than its buffer (about 160 characters) and falls back to a path baked in
    at build time; ESPEAK_DATA_PATH, relative where that is shorter, is what it then reads."""
    if os.path.exists(os.path.join(os.environ.get("ESPEAK_DATA_PATH") or "-", "phontab")):
        return                    # an inherited path that works from here
    import espeakng_loader
    d = espeakng_loader.get_data_path()
    short = min(d, os.path.relpath(d), key=len)
    if len(short) > 150:          # a short symlink in the work dir
        link = os.path.join(paths.work_dir(), "espeak-ng-data")
        if os.path.realpath(link) != os.path.realpath(d):
            if os.path.lexists(link):
                os.remove(link)
            os.symlink(d, link)
        short = min(link, os.path.relpath(link), key=len)
    if len(short) > 150:
        raise SystemExit(f"the espeak-ng data path is too long for espeak ({len(short)} characters): "
                         f"symlink {d} to a short path and set ESPEAK_DATA_PATH to it")
    os.environ["ESPEAK_DATA_PATH"] = short


def g2p(text, lang):
    """espeak-ng through phonemizer, called directly: kokoro-onnx's own phonemize filters by its vocab first."""
    if not text.strip():
        return ""
    import espeakng_loader
    import phonemizer
    from phonemizer.backend.espeak.wrapper import EspeakWrapper
    espeak_path()
    EspeakWrapper.set_library(espeakng_loader.get_library_path())
    EspeakWrapper.set_data_path(None)      # a path set here is made absolute (too long); espeak reads ESPEAK_DATA_PATH
    return phonemizer.phonemize(text, lang, preserve_punctuation=True, with_stress=True)


def kokoro(name, files, lang, voice, threads):
    """Kokoro (ONNX): a sentence with hints -> phonemes through espeak -> (samples, rate), None when nothing to say."""
    espeak_path()
    import onnxruntime as rt
    from kokoro_onnx import Kokoro
    so = rt.SessionOptions()
    so.intra_op_num_threads, so.inter_op_num_threads = threads, 1
    k = Kokoro.from_session(rt.InferenceSession(files[name], so, providers=["CPUExecutionProvider"]),
                            next(p for n, p in files.items() if n != name))
    if voice not in k.get_voices():
        raise SystemExit(f"voice {voice!r} is not in the {lang} model (it has {', '.join(k.get_voices()[:12])} ...)")
    def say(s):
        ph = phonemes(s, lang, k.tokenizer.vocab, g2p)
        return k.create(ph, voice=voice, is_phonemes=True) if any(c.isalpha() for c in ph) else None
    return say


UNITS = "null eins zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn".split()
TENS = "_ _ zwanzig dreißig vierzig fünfzig sechzig siebzig achtzig neunzig".split()


def zahl(n, year=False):
    """A whole number in German words, as one word below a million: 21 einundzwanzig, 1001 tausendeins, 2026
    zweitausendsechsundzwanzig; year=True says 1100-1999 in hundreds (1999 neunzehnhundertneunundneunzig). Millions
    and billions as separate words; from a trillion on, digit by digit."""
    lead = lambda k: zahl(k)[:-1] if zahl(k).endswith("eins") else zahl(k)       # ein- before hundert, tausend, und
    if n < 20:
        return UNITS[n]
    if n < 100:
        return (lead(n % 10) + "und" if n % 10 else "") + TENS[n // 10]
    if year and 1100 <= n < 2000:
        return zahl(n // 100) + "hundert" + (zahl(n % 100) if n % 100 else "")
    for size, one, many in ((10 ** 9, "eine Milliarde", "Milliarden"), (10 ** 6, "eine Million", "Millionen")):
        if size <= n < 1000 * size:
            q, r = divmod(n, size)
            return " ".join([one if q == 1 else f"{lead(q)} {many}"] + ([zahl(r)] if r else []))
    if n < 10 ** 6:
        for size, word in ((1000, "tausend"), (100, "hundert")):
            if n >= size:
                q, r = divmod(n, size)
                return ("" if q == 1 else lead(q)) + word + (zahl(r) if r else "")
    return " ".join(UNITS[int(d)] for d in str(n))


def zahlen(text):
    """The digits left in German text, as words: four digits as a year, 1.000-style thousands as one number, 2,5 as
    zwei Komma fünf; a word glued to the digits ("3D") keeps a space from them, a decade's -er stays on."""
    def word(m):
        d, dec = m.group(1).replace(".", ""), m.group(2)
        w = zahl(int(d), year=len(m.group(1)) == 4) + (" Komma " + " ".join(UNITS[int(c)] for c in dec) if dec else "")
        before, after = text[m.start() - 1:m.start()], text[m.end():m.end() + 1]
        glued = re.match(r"er[ns]?(?!\w)", text[m.end():])                  # die 1990er: neunzehnhundertneunziger
        return (" " if before.isalpha() else "") + w + (" " if after.isalpha() and not glued else "")
    return re.sub(r"(\d{1,3}(?:\.\d{3})+(?![\d.]\d)|\d+)(?:,(\d+))?", word, text)


BUCHSTABE = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ", "A Be Tse De E Ef Ge Ha I Jot Ka El Em En O Pe Ku Er Es Te U Vau We Ix "
                                                   "Ypsilon Zett".split()))


def buchstaben(text):
    """German acronyms said as letters, written as the letters' names for Pocket, which reads KI as "Kie" and TKMB
    as a word: two capitals (KI, IT, EU) and capitals with no vowel (TKMB, HRB, BvW). One with vowels is left as a
    word (DAX, DORA, NATO)."""
    def say(m):
        w = m.group(0)
        up = w.upper()
        if len(re.sub(r"[a-z]", "", w)) < 2 or not (len(w) == 2 and w.isupper() or not re.search("[AEIOU]", up)):
            return w
        return "-".join(BUCHSTABE[c] for c in up)
    return re.sub(r"(?<![\w-])[A-Z][A-Za-z]{1,3}(?![\w])", say, text)


def pocket_text(sentence, lang):
    """What Pocket TTS reads: plain text, every hint replaced by its words (it takes no phonemes), and in German the
    digits left in (years) as words, which it would garble."""
    return buchstaben(zahlen(spoken(sentence))) if lang == "de" else spoken(sentence)


def pocket(name, files, lang, voice, threads):
    """Pocket TTS (torch), loaded from the pinned files only: the package's own config for the language with its
    hf:// paths replaced by the local ones, and the hub kept offline, so nothing is fetched while speaking."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    import tempfile
    from pathlib import Path
    import torch
    from pocket_tts import TTSModel
    from pocket_tts.utils.config import CONFIGS_DIR, load_config
    spec = voice_model(lang, voice)[1]
    cfg = load_config(CONFIGS_DIR / f"{spec['config']}.yaml").model_dump()
    cfg.update(weights_path=files[name], weights_path_without_voice_cloning=None)
    cfg["flow_lm"]["lookup_table"]["tokenizer_path"] = next(p for n, p in files.items() if n.endswith(".json"))
    with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False) as f:
        json.dump(cfg, f)                  # JSON is YAML
    try:
        m = TTSModel.load_model(config=f.name, temp=spec.get("temp"))
    finally:
        os.remove(f.name)
    torch.set_num_threads(threads)         # pocket_tts sets 1 on import
    state = m.get_state_for_audio_prompt(Path(files[f"{voice}.safetensors"]))
    def say(s):
        t = pocket_text(s, lang)
        if not any(c.isalpha() for c in t):
            return None
        return trimmed(m.generate_audio(state, t).numpy().reshape(-1), m.sample_rate), m.sample_rate
    return say


def trimmed(a, sr, floor=0.01, keep=0.06):
    """Pocket ends each sentence with its own silence; cut it to `keep` seconds so the pauses are ours alone."""
    loud = abs(a) > floor
    if not loud.any():
        return a
    return a[:min(len(a), len(a) - int(loud[::-1].argmax()) + int(sr * keep))]


def tempo(samples, sr, factor):
    """Faster speech at the same pitch (ffmpeg's atempo through PyAV, which the audio edition has anyway)."""
    import av
    import numpy as np
    g = av.filter.Graph()
    src, t, sink = g.add_abuffer(sample_rate=sr, format="flt", layout="mono"), g.add("atempo", str(factor)), g.add("abuffersink")
    src.link_to(t)
    t.link_to(sink)
    g.configure()
    fr = av.AudioFrame.from_ndarray(samples.reshape(1, -1).astype(np.float32), format="flt", layout="mono")
    fr.sample_rate, fr.pts = sr, 0
    g.push(fr)
    g.push(None)
    out = []
    while True:
        try:
            out.append(g.pull().to_ndarray().reshape(-1))
        except (EOFError, BlockingIOError, av.error.EOFError):
            return np.concatenate(out) if out else samples[:0]


def synthesize(pars, lang, voice, threads, deadline=None):
    """The whole backend contract: paragraphs of sentences (text with hints) -> (float32 samples, sample rate). The
    voice's model in model/TTS.json names its backend; a new one is a function like kokoro() plus its entry there."""
    name, spec = voice_model(lang, voice)
    threads = threads or max(1, (os.cpu_count() or 2) // (1 if spec["backend"] == "pocket" else 2))   # the text is out
    files = model_files(lang, voice, download=True)
    import numpy as np
    say = {"kokoro": kokoro, "pocket": pocket}[spec["backend"]](name, files, lang, voice, threads)
    out, sr = [], 24000
    sp, sec = spec.get("pauses", (SENTENCE_PAUSE, SECTION_PAUSE))
    for par in pars:
        for i, s in enumerate(par):
            got = say(s)
            if got:
                a, sr = got
                out += [a.astype(np.float32), np.zeros(int(sr * (sec if i == len(par) - 1 else sp)), np.float32)]
            if deadline and time.time() > deadline:
                raise SystemExit(f"synthesis passed audio_timeout_minutes ({paths.cfg('audio_timeout_minutes')}); no audio")
    samples = np.concatenate(out) if out else np.zeros(0, np.float32)
    return (tempo(samples, sr, spec["tempo"]) if spec.get("tempo", 1) != 1 and len(samples) else samples), sr


def mux(samples, sr, out):
    """AAC 64 kbit/s mono in an MP4 with major brand isom (an .m4a brand is refused by the artifact upload)."""
    import av
    tmp = out + ".part"
    try:
        with av.open(tmp, "w", format="mp4", options={"brand": "isom"}) as c:
            st = c.add_stream("aac", rate=sr, layout="mono")
            st.bit_rate = 64000
            fr = av.AudioFrame.from_ndarray(samples.reshape(1, -1), format="fltp", layout="mono")
            fr.sample_rate = sr
            for pk in [*st.encode(fr), *st.encode(None)]:
                c.mux(pk)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def speak(md, lang, voice, threads, out, deadline=None, max_minutes=None):
    """check, then synthesize and mux; the JSON synth prints."""
    t0 = time.time()
    table = paths.load_json(os.path.join("data", "pronunciation.json"), {})
    res = check(md, lang, max_minutes or paths.cfg("audio_max_minutes"), table, voice=voice)
    if res["problems"]:
        print(json.dumps({**res, "ok": False}, ensure_ascii=False, indent=1))
        sys.exit(1)
    kokoro_voice = voice_model(lang, voice)[1]["backend"] == "kokoro"      # the list's hints are phonemes: Kokoro only
    pars = [sentences(p, lang) for p in prepared(md, table if kokoro_voice else {})[0]]
    samples, sr = synthesize(pars, lang, voice, threads, deadline)
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    mux(samples, sr, out)
    return {"seconds": round(len(samples) / sr, 1), "words": res["words"], "sentences": sum(map(len, pars)),
            "hints_applied": res["hints_applied"], "pronunciations_applied": res["pronunciations_applied"] if kokoro_voice else 0,
            "model": voice_model(lang, voice)[0], "voice": voice,
            "took_s": round(time.time() - t0, 1), "out": out}


# ---------------------------------------------------------------- command line
def main(args):
    if not args or args[0] not in ("check", "synth", "sample", "models", "install", "remember") or {"-h", "--help"} & set(args) \
            or args[0] == "install" and len(args) > 1:
        sys.exit(__doc__)
    if args[0] == "install":
        left = install()
        print(json.dumps({"missing": left, "ok": not left}))
        sys.exit(3 if left else 0)
    if args[0] == "remember":
        if len(args) != 2:
            sys.exit(__doc__)
        path = os.path.join(paths.HOME, "data", "pronunciation.json")
        try:
            table = paths.load_json(path, {})
        except ValueError:
            table = None
        if not isinstance(table, dict):             # never cancels the audio; the file stays for a person to fix
            print(f"warning: {path} is not one JSON object; nothing remembered", file=sys.stderr)
            print(json.dumps({"added": [], "kept": 0}))
            return
        table, added, kept = remember(open(args[1], encoding="utf-8").read(), table)
        if added or not os.path.exists(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                f.write(json.dumps(table, ensure_ascii=False, indent=1) + "\n")
        print(json.dumps({"added": added, "kept": kept}, ensure_ascii=False))
        return
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else d
    cmd = args[0]
    lang = base_lang(opt("--lang") or paths.cfg("language"))
    mins = opt("--max-minutes")
    if mins is not None and not (mins.isdigit() and int(mins) >= 1):
        sys.exit("--max-minutes must be a whole number of at least 1")
    mins = int(mins) if mins else paths.cfg("audio_max_minutes")
    voice = opt("--voice") or paths.cfg("audio_voice") or SPEC["languages"].get(lang, {}).get("voice")
    threads = int(opt("--threads") or 0)
    if cmd == "check":
        if len(args) < 2:
            sys.exit(__doc__)
        res = check(open(args[1], encoding="utf-8").read(), lang, mins,
                    paths.load_json(os.path.join("data", "pronunciation.json"), {}), voice=voice)
        print(json.dumps({**res, "ok": not res["problems"]}, ensure_ascii=False, indent=1))
        sys.exit(1 if res["problems"] else 0)
    need = (opt("--download") or lang, opt("--voice"))
    if (cmd != "models" or opt("--download")) and missing_extra(*need):
        print(f"audio extra not installed (missing {', '.join(missing_extra(*need))}): "
              "python3 engine/tools/speak.py install", file=sys.stderr)
        sys.exit(3)
    if cmd == "models":
        if opt("--download"):
            model_files(opt("--download"), opt("--voice") or paths.cfg("audio_voice") or None, download=True)
        res, lic = {}, {}
        for lg, spec in SPEC["languages"].items():
            res[lg] = {n: ("ok" if os.path.exists(p) and sha256(p) == f["sha256"] else
                           "checksum mismatch" if os.path.exists(p) else "missing")
                       for m in spec["models"].values() for n, f in m["files"].items() for p in [os.path.join(CACHE, lg, n)]}
            lic.update({n: m["license"] for n, m in spec["models"].items()})
        print(json.dumps({"cache": CACHE, "files": res, "license": lic}, indent=1))
        return
    if not opt("--out") or cmd == "synth" and len(args) < 2:
        sys.exit(__doc__)
    if cmd == "sample":
        made = []
        for v in [opt("--voice")] if opt("--voice") else [v for m in SPEC["languages"][lang]["models"].values() for v in m["voices"]]:
            if missing_extra(lang, v):          # another backend's extra (juergen's torch on a paper set to martin)
                print(f"skipped voice {v}: its extra is not installed (missing {', '.join(missing_extra(lang, v))}); "
                      f"set audio_voice: {v}, then python3 engine/tools/speak.py install", file=sys.stderr)
                continue
            made.append(speak(SAMPLE[lang], lang, v, threads, os.path.join(opt("--out"), f"{lang}-{v}.mp4")))
        print(json.dumps(made, ensure_ascii=False, indent=1))
        sys.exit(0 if made else 3)
    made = speak(open(args[1], encoding="utf-8").read(), lang, voice, threads, opt("--out"),
                 time.time() + 60 * paths.cfg("audio_timeout_minutes"), mins)
    print(json.dumps(made, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main(sys.argv[1:])
