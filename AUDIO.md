# The audio edition

The paper can also be heard: a short spoken edition of each weekday issue and a two-minute Sunday week-ahead,
spoken on the run's own machine by `tools/speak.py` and played from the edition's page. This file is the method
for the script. `run/audio.md` says when the run writes it and how the episode reaches the page.

It is an **edited edition, not a reading of the page**. A full issue read aloud runs well over twenty minutes;
the audio keeps what a listener on the way to work needs and leaves the rest on the page.

## When

- Every issue day except Saturday (`issue_days` in reader.md). Saturday never has audio, also when it is an
  issue day; the dreaming run makes none.
- Sunday (`week_ahead_day`): the week-ahead audio, about two minutes. **Skip it when fewer than two watch items
  carry a real signal** (a non-empty `signal` that says what would count); the page then shows no player.
- Only with `audio: on`, a voice model for the base of reader.md's `language` (`en-GB` is `en`; `model/TTS.json`:
  English and German; the player's labels follow the same language, else English) and the audio extra installed. `run/audio.md` (step 7a) checks all of it before a script is written.
- The text edition never waits for the audio. When the script fails `check`, synthesis fails, or it runs past
  `audio_timeout_minutes`, there is no audio that day (`run/audio.md` says what to log and when to tell the reader).

## The script

Write it in reader.md's `language`, from the issue record (`issues/<date>.json`; Sunday: the week JSON), into
`.work/audio-script.md`. **Written natively, never translated**: a German paper gets a script a German editor
would write for German ears, not an English script put into German.

Markdown, kept simple: a `#` heading starts a section (and is spoken, so make it a short spoken line, a longer
pause follows; the paragraph after it never repeats it), paragraphs are separated by a blank line, nothing else. No lists, links, tables or emphasis.

### Weekday issue, in this order

1. Dateline: one sentence with the paper's name, weekday and date ("This is your Morning Fold for Wednesday,
   the fourth of March").
2. Each story, in the page's order:
   - the headline claim in one sentence;
   - two to four sentences of substance: who, what, the figure that matters, who reported it ("two trade
     outlets reported", "the company confirmed");
   - the memory line: what the paper knew before today, with its date;
   - the read, at most two sentences: what it means for the reader, what to watch.
3. In brief: one sentence per item.
4. Theses: only those that moved today, with the new probability in words and why. None moved: one sentence.
5. Close: "The letter is on the back page."

### Sunday week-ahead, about two minutes

1. The week in one sentence.
2. At most three things to watch, each with the signal that would count.
3. Theses that moved this week or resolve this week.
4. Close: "Everything else is in the calendar."

Dates only where they carry meaning ("results on Thursday"), not for every calendar item. A fictional sample: `examples/audio/week.json` (two of its three watch items carry a signal, so the audio is
made) and `examples/audio/script-week-en.md`.

### Register

German: spoken like a radio host talking to one listener, not a newspaper read aloud. The listener is *du*
(unless reader.md's Voice asks for *Sie*). A story's heading is its spoken headline ("Corvane holt den Lieferchef"),
with no "Thema:" in front; the short items are *Kurzmeldungen*, Sunday is the *Wochenvorschau*. No fixed label
before the memory line or the read: lead into them as a host would ("Neu ist die Nähe nicht.", "Was heißt das
für dich?"), different each time. Never *Geschichte* and never *Meine Lesart*; `speak.py check`
refuses both. English: the page's words (story, in brief, week ahead) and "our read" for the read.

### For the ear

- **Numbers and dates spelled out** in the script's language, the way a newsreader says them: "two point three
  billion", "zwei Komma drei Milliarden", "the third of March", "am dritten März", "thirty-eight percent". No
  digits except years ("2026" may stay; `check` refuses any other digit). The German voice `juergen` would garble
  digits, so `speak.py` says the years left in as words for it ("zweitausendsechsundzwanzig"); write them as
  digits all the same.
- No sources list, no URLs, no quotation marks: say "said", "according to", "told the trade weekly".
- Abbreviations a listener cannot see: say them in full the first time ("the Northmark Insurance Authority",
  later "the authority"), or as letters only when that is how people say them.
- Short sentences; one idea each. Each sentence is spoken on its own, so a sentence must make sense alone. A
  question where it fits ("Der Preis? Nennt niemand.") keeps the ear awake. For `juergen` keep every sentence at
  18 words or fewer: on longer ones the voice can skip words, and `check` warns about each.
- `juergen` takes no hints (it reads plain text, so a hint only helps the other voices). It is given acronyms
  said as letters as the letters' names ("KI" as "Ka-I", "HRB" as "Ha-Er-Be"): two capitals, or capitals
  with no vowel. One said as a word stays a word (DAX, DORA).
- Every term the voice of the script's language would say wrong gets a hint (below), by your own judgement:
  names, places, companies, acronyms said in another language, foreign words. English terms in a German script
  get `(en)`. A term already in the pronunciation list needs none.

### Length

At most `audio_max_minutes` (default 8) of speech: 150 words a minute in English, 130 in German (8 minutes:
1,200 and 1,040 words). `speak.py check` counts and refuses a longer script; cut, don't speed up.

## Pronunciation

**Hints**, inline, around the words they apply to:

| hint | meaning |
|---|---|
| `[Lüneburg](de)` | say it by German rules (in an English script) |
| `[Claims and Code](en)` | say it with English sounds (in a German script, too: the German voice keeps them English) |
| `[Corvane](/kˈɔːɹveɪn/)` | exactly these phonemes (IPA as espeak writes it, stress marks included) |

Hints steer the Kokoro voices (English, German `martin`), which speak phonemes. The German default `juergen` reads
plain text: it says every hinted term as written, ignores the hint and the list, and needs neither. Write the
hints anyway: they cost nothing, fill the list and keep `martin` one setting away.

**The pronunciation list** `data/pronunciation.json` is the paper's memory for names: `{"term": "hint"}`, hint
`de`, `en` or `/ipa/`. `speak.py` adds the hint to every unhinted occurrence, longest term first, whole words
only. It fills itself: after each episode, `speak.py remember` adds the script's hints (up to four words, not a single lower-case word);
an entry already there always wins. The reader never has to maintain it. When the reader reports a
mispronounced name (a reply, or "Something's off" on the audio), the dreaming run overwrites that entry and
checks it by ear with `speak.py synth` on one sentence. A fictional sample:
`examples/instance/data/pronunciation.json`; sample scripts: `examples/audio/`.

## Making it

```bash
python3 engine/tools/speak.py check .work/audio-script.md               # length, hints, digits, register
python3 engine/tools/speak.py synth .work/audio-script.md --out .work/audio-<date>.mp4
python3 engine/tools/speak.py remember .work/audio-script.md            # the hints into data/pronunciation.json
# Sunday: add --max-minutes 2 to both
```

`check` also warns (it never refuses) about unhinted words with letters outside ASCII in a script that is not
German: most are German names the English voice would say with English sounds. `synth` checks first, then speaks one sentence at a time (a short pause between sentences, a longer one between
sections; for `juergen` a livelier delivery and a tenth faster at the same pitch, set in `model/TTS.json`) and writes AAC in an MP4 that the page can play. It prints seconds, words, sentences, the hints and list
entries applied, model, voice and the time it took. The voice: reader.md `audio_voice`, else the language's
default (`af_heart` for English, `juergen` for German; `audio_voice: martin` brings back the earlier German
voice); `speak.py sample` renders 20 seconds per voice for the reader to choose.

The voice models are pinned by sha256 in `model/TTS.json` and downloaded on first use into
`$MORNING_FOLD_TTS_CACHE` (default `~/.cache/morning-fold/tts/`): `speak.py models` shows their state. The audio
needs the optional extra `requirements-audio.txt` (`speak.py install`; in the cloud the paper's SessionStart hook
installs it). It installs phonemizer and espeak-ng, which are GPL-3.0-or-later; the engine itself contains none of
their code (`speak.py --help`). A German paper's extra also has Pocket TTS and torch, CPU only (about 0.9 GB).

### Voices and licences

| voice | language | backend | model | licence |
|---|---|---|---|---|
| `af_heart`, `af_bella`, `am_michael` | English | Kokoro (ONNX, phonemes from espeak-ng) | Kokoro-82M v1.0 | Apache-2.0 |
| `juergen` (default) | German | Pocket TTS (torch, plain text) | Kyutai Pocket TTS, German, without voice cloning | CC BY 4.0 |
| `martin` | German | Kokoro (ONNX, phonemes from espeak-ng) | Kokoro-82M German fine-tune | Apache-2.0 |

Each model's backend, files and revision are in `model/TTS.json`. CC BY 4.0 asks for this credit wherever the
model or its files are passed on (an environment image with the cache, a copy of the files):

> Pocket TTS by Kyutai (https://huggingface.co/kyutai/pocket-tts-without-voice-cloning), licensed under CC BY 4.0
> (https://creativecommons.org/licenses/by-4.0/); used unmodified.

The licence of the recording behind `juergen` is not stated by Kyutai; the voice ships in their official
repository.

The German voice `juergen` needs Python 3.11 or later on 64-bit Linux or an Apple-silicon Mac (torch has no wheels
elsewhere); otherwise set `audio_voice: martin`, which needs no torch.

Kyutai's model card also sets terms of use: among others, no voice impersonation and no generated speech
presented as a genuine recording of real people or events.
