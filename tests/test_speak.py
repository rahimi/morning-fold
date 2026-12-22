"""tools/speak.py: the script's pure functions without a model; with FOLD_TEST_MODELS=1 one real sentence per language."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from common import ENGINE, MODELS, run, run_json, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import speak  # noqa: E402


class Script(unittest.TestCase):
    def test_paragraphs_drop_markup_and_split_headings(self):
        self.assertEqual(speak.paragraphs("# Thema eins\nDer **erste** Satz.\nNoch einer.\n\n- Punkt"),
                         ["Thema eins", "Der erste Satz. Noch einer.", "Punkt"])

    def test_sentences_keep_german_abbreviations_and_hints(self):
        s = speak.sentences("Das gilt z. B. für Dr. Ada Brant. Sie sagt [St. Gallen Re](en) zu. Gut!", "de")
        self.assertEqual(s, ["Das gilt z. B. für Dr. Ada Brant.", "Sie sagt [St. Gallen Re](en) zu.", "Gut!"])

    def test_pronunciation_longest_first_whole_words_not_inside_hints(self):
        table = {"Corvane": "en", "Corvane Insurance": "/kˈɔːɹveɪn/", "Solberg": "de"}
        text, n = speak.pronounce("Corvane Insurance and Corvanes, not [Solberg](en), but Solberg.", table)
        self.assertEqual(text, "[Corvane Insurance](/kˈɔːɹveɪn/) and Corvanes, not [Solberg](en), but [Solberg](de).")
        self.assertEqual(n, 2)

    def test_check_finds_each_problem(self):
        md = "Die [Halcyon](fr) meldet 38 Prozent im Jahr 2026. Meine Lesart: [kaputt.\n\nEine Geschichte."
        probs = " | ".join(speak.check(md, "de", 8)["problems"])
        for want in ("unknown hint (fr)", "unbalanced", "'38'", "Meine Lesart", "Geschichte"):
            self.assertIn(want, probs)
        self.assertNotIn("'2026'", probs)                            # years stay

    def test_digits_inside_hints_and_listed_names_pass(self):
        md = "Die Nord 7 Re meldet, [3D Claims](en) auch."
        self.assertTrue(speak.check(md, "de", 8)["problems"])                         # unlisted: the 7 is a digit
        res = speak.check(md, "de", 8, {"Nord 7 Re": "en"})
        self.assertEqual((res["problems"], res["pronunciations_applied"], res["hints_applied"]), ([], 1, 1))

    def test_a_script_without_words_is_a_check_failure(self):
        for md in ("", "# \n\n—\n"):
            self.assertTrue(speak.check(md, "en", 8)["problems"], repr(md))

    def test_no_audio_extra_means_exit_3_and_no_download(self):
        with mock.patch.object(speak.importlib.util, "find_spec", return_value=None), \
                mock.patch.object(speak, "model_files") as fetch:
            for cmd in (["models", "--download", "en"], ["synth", "x.md", "--out", "x.mp4"], ["sample", "--out", "d"]):
                with self.assertRaises(SystemExit) as e:
                    speak.main(cmd)
                self.assertEqual(e.exception.code, 3, cmd)
            fetch.assert_not_called()

    def test_check_refuses_a_long_script(self):
        res = speak.check("wort " * 1041, "de", 8)                  # 8 minutes x 130 words
        self.assertEqual((res["words"], res["max_words"], len(res["problems"])), (1041, 1040, 1))
        self.assertFalse(speak.check("word " * 1200, "en", 8)["problems"])

    def test_clean_maps_short_u_umlaut_before_the_vocab_filter(self):
        vocab = set("ʁyk ˈ")                                          # like Kokoro's: y is in it, ʏ is not
        self.assertEqual(speak.clean("ʁˈʏk", vocab), "ʁˈyk")         # filtering first would give ʁˈk
        self.assertEqual(speak.clean("(en)kˈyk(de) ʁ", vocab), "kˈyk ʁ")

    def test_check_warns_about_ipa_the_voice_lacks(self):
        md = "Die [Corvane](/kˈɔːɹveɪn/) und [Rück](/ʁˈʏk/) und [Ojo](/oʘo/) mit Solberg."
        res = speak.check(md, "de", 8, {"Solberg": "/sˈɔlbɛɐ̯k/"}, vocab=set("kˈɔːɹveɪnʁyoslbɛɐ "))
        self.assertEqual(res["problems"], [])                         # a warning, never a refusal
        self.assertEqual(len(res["warnings"]), 2, res["warnings"])     # ʘ, and the list's ̯ ; ʏ becomes y: no warning
        self.assertIn("ʘ", " ".join(res["warnings"]))
        self.assertIn("'Solberg'", " ".join(res["warnings"]))
        self.assertEqual(speak.check(md, "de", 8, vocab=None)["warnings"], [])            # no extra: skipped
        with mock.patch.object(speak.importlib.util, "find_spec", return_value=None):
            self.assertIsNone(speak.kokoro_vocab())
            self.assertEqual(speak.check(md, "de", 8)["warnings"], [])

    def test_phonemes_route_hints(self):
        calls = []
        g2p = lambda t, l: calls.append((t.strip(), l)) or "a"
        speak.phonemes("Die [Halcyon](en) und [Rück](de) mit [x](/ʁyk/).", "de", set("aʁyk "), g2p)
        self.assertIn(("Halcyon", "en-us"), calls)                    # variant B: (en) is English sounds
        self.assertIn(("Rück", "de"), calls)
        self.assertNotIn(("x", "de"), calls)                          # IPA passes through

    def test_cli_check_on_the_sample_scripts(self):
        for lang in ("en", "de"):
            r = run("speak.py", "check", os.path.join(ENGINE, "examples", "audio", f"script-{lang}.md"), "--lang", lang)
            self.assertEqual(r.returncode, 0, r.stdout)
        bad = os.path.join(tempfile.mkdtemp(), "bad.md")
        self.addCleanup(__import__("shutil").rmtree, os.path.dirname(bad), True)
        open(bad, "w").write("Eine Geschichte mit 38 Prozent.")
        self.assertEqual(run("speak.py", "check", bad, "--lang", "de").returncode, 1)

    def test_language_base_and_max_minutes(self):
        self.assertEqual([speak.base_lang(x) for x in ("en-GB", "EN", "de_AT", "de")], ["en", "en", "de", "de"])
        md = os.path.join(tempfile.mkdtemp(), "week.md")
        self.addCleanup(__import__("shutil").rmtree, os.path.dirname(md), True)
        open(md, "w").write("word " * 301)                          # 2 minutes x 150 words = 300
        self.assertEqual(run("speak.py", "check", md, "--lang", "en-GB").returncode, 0)
        r = run("speak.py", "check", md, "--lang", "en-GB", "--max-minutes", "2")
        self.assertEqual(r.returncode, 1)
        self.assertIn("2 minutes", r.stdout)
        self.assertNotEqual(run("speak.py", "check", md, "--max-minutes", "0").returncode, 0)

    def test_remember_merges_keeps_and_skips_phrases(self):
        md = "Die [Ingrid  Solberg](en) und [Lüneburg](de) und [Corvane](de).\n\n[the long name of a group](en) [Kø](/kø/)"
        table, added, kept = speak.remember(md, {"Corvane": "/kˈɔːɹveɪn/"})
        self.assertEqual(added, ["Ingrid Solberg", "Lüneburg", "Kø"])
        self.assertEqual((table["Corvane"], kept), ("/kˈɔːɹveɪn/", 1))          # the list's entry wins
        self.assertNotIn("the long name of a group", table)
        self.assertEqual(speak.remember("Sie senden [live](en) aus dem [Home Office](en).", {})[1], ["Home Office"])

    def test_remember_leaves_a_corrupt_list_alone(self):
        home = tmp_home(self)
        pron, md = os.path.join(home, "data", "pronunciation.json"), os.path.join(home, "s.md")
        open(md, "w", encoding="utf-8").write("[Corvane](en) meldet.")
        for bad in ("{not json", '["Corvane"]'):
            open(pron, "w", encoding="utf-8").write(bad)
            r = run("speak.py", "remember", md, home=home)
            self.assertEqual((r.returncode, json.loads(r.stdout)["added"]), (0, []), r.stderr)
            self.assertIn("warning", r.stderr)
            self.assertNotIn("Traceback", r.stderr)
            self.assertEqual(open(pron, encoding="utf-8").read(), bad)

    def test_remember_cli_creates_the_list_and_never_overwrites(self):
        home = tmp_home(self)
        pron = os.path.join(home, "data", "pronunciation.json")
        os.remove(pron)
        md = os.path.join(home, "s.md")
        open(md, "w", encoding="utf-8").write("[NMIA](de) meldet. [Corvane](en) auch.")
        self.assertEqual(run_json("speak.py", "remember", md, home=home), {"added": ["NMIA", "Corvane"], "kept": 0})
        json.dump({"Corvane": "/kˈɔːɹveɪn/"}, open(pron, "w", encoding="utf-8"))
        self.assertEqual(run_json("speak.py", "remember", md, home=home), {"added": ["NMIA"], "kept": 1})
        self.assertEqual(json.load(open(pron, encoding="utf-8")), {"Corvane": "/kˈɔːɹveɪn/", "NMIA": "de"})

    def test_check_warns_about_unhinted_umlaut_words_outside_german(self):
        warn = lambda md, lang, table=None: [w for w in speak.check(md, lang, 8, table, vocab=None)["warnings"]
                                             if "unhinted" in w]
        self.assertIn("Lüneburg", " ".join(warn("The office in Lüneburg opens.", "en")))
        self.assertEqual(warn("The office in [Lüneburg](de) opens.", "en"), [])
        self.assertEqual(warn("The office in Lüneburg opens.", "en", {"Lüneburg": "de"}), [])
        self.assertEqual(warn("Das Büro in Lüneburg öffnet.", "de"), [])

    def test_help_prints_the_gpl_note(self):
        self.assertIn("GPL-3.0-or-later", run("speak.py", "--help").stderr)


    def test_check_warns_about_long_sentences_for_juergen_only(self):
        long = "Die Corvane Insurance Group will ihre Schadenabteilung im kommenden Jahr neu ordnen und dafür zwei kleine Anbieter aus dem Norden übernehmen."
        md = "# Kurz\n\nEin kurzer Satz. " + long
        warn = lambda v: [w for w in speak.check(md, "de", 8, vocab=None, voice=v)["warnings"] if "words" in w and "skip" in w]
        self.assertEqual(len(warn("juergen")), 1)
        self.assertIn("1 sentence(s) over 18 words", warn("juergen")[0])
        self.assertEqual(warn("martin"), [])
        self.assertEqual(warn(None), warn("juergen"))      # the language's default voice


class Backends(unittest.TestCase):
    """Each voice's model names its backend: Kokoro (phonemes) for English and German martin, Pocket (plain text) for
    German juergen, the German default."""
    def test_voice_picks_the_model(self):
        pick = lambda lang, voice=None: (lambda n, m: (n, m["backend"]))(*speak.voice_model(lang, voice))
        self.assertEqual(pick("de"), ("pocket-german.safetensors", "pocket"))
        self.assertEqual(pick("de", "martin"), ("kokoro-martin.onnx", "kokoro"))
        self.assertEqual(pick("en"), ("kokoro-v1.0.int8.onnx", "kokoro"))
        self.assertEqual(pick("en", "bf_emma"), ("kokoro-v1.0.int8.onnx", "kokoro"))     # unlisted: Kokoro checks its file
        self.assertEqual(speak.backends("en"), {"kokoro"})
        self.assertEqual(speak.backends("de"), {"kokoro", "pocket"})
        self.assertEqual(speak.backends("fr"), {"kokoro"})

    def test_pocket_reads_hints_as_plain_words_and_years_as_words(self):
        s = "Die [UniCorp](en) und [Corvane](/kˈɔːɹveɪn/) melden seit 2026 [Claims and Code](en)."
        self.assertEqual(speak.pocket_text(s, "de"), "Die UniCorp und Corvane melden seit zweitausendsechsundzwanzig Claims and Code.")
        self.assertEqual(speak.pocket_text("Since 2026 at [Corvane](de).", "en"), "Since 2026 at Corvane.")   # no German numbers

    def synth(self, voice):
        got = {}
        fake = lambda backend: lambda *a: got.update(backend=backend) or (lambda s: got.setdefault("said", []).append(s))
        with mock.patch.object(speak, "model_files", return_value={}), \
                mock.patch.object(speak, "kokoro", fake("kokoro")), mock.patch.object(speak, "pocket", fake("pocket")):
            speak.synthesize([["Ein Satz.", "Noch einer."]], "de", voice, 1)
        return got

    def test_pocket_gets_all_cpus_kokoro_half_by_default(self):
        got = []
        fake = lambda *a: got.append(a[4]) or (lambda s: None)
        with mock.patch.object(speak, "model_files", return_value={}), mock.patch.object(speak.os, "cpu_count", return_value=4), \
                mock.patch.object(speak, "kokoro", fake), mock.patch.object(speak, "pocket", fake):
            for voice in ("juergen", "martin"):
                speak.synthesize([["Satz."]], "de", voice, 0)
            speak.synthesize([["Satz."]], "de", "juergen", 3)                   # --threads wins
        self.assertEqual(got, [4, 2, 3])

    def test_sample_skips_a_voice_whose_extra_is_missing(self):
        """A German paper on martin has no torch: sample renders martin and names juergen's fix instead of dying."""
        out = []
        with mock.patch.object(speak, "missing_extra", lambda lang=None, v=None: ["torch"] if v == "juergen" else []), \
                mock.patch.object(speak, "speak", lambda md, lang, v, *a: {"voice": v}), \
                mock.patch("builtins.print", lambda *a, **k: out.append((a[0], k.get("file")))), \
                self.assertRaises(SystemExit) as e:
            speak.main(["sample", "--lang", "de", "--out", "d"])
        self.assertEqual(e.exception.code, 0)
        self.assertIn("audio_voice: juergen", out[0][0])
        self.assertIs(out[0][1], sys.stderr)
        self.assertEqual(json.loads(out[1][0]), [{"voice": "martin"}])

    def test_synthesize_dispatches_by_the_voice(self):
        self.assertEqual(self.synth("juergen"), {"backend": "pocket", "said": ["Ein Satz.", "Noch einer."]})
        self.assertEqual(self.synth("martin")["backend"], "kokoro")

    def test_the_pronunciation_list_is_for_kokoro_only(self):
        table = {"Corvane": "/kˈɔːɹveɪn/"}
        for voice, want, applied in (("juergen", "Die Corvane meldet.", 0), ("martin", "Die [Corvane](/kˈɔːɹveɪn/) meldet.", 1)):
            seen = []
            with mock.patch.object(speak.paths, "load_json", return_value=table), \
                    mock.patch.object(speak, "synthesize", lambda pars, *a, **k: seen.append(pars) or (__import__("numpy").zeros(24000), 24000)), \
                    mock.patch.object(speak, "mux"):
                res = speak.speak("Die Corvane meldet.", "de", voice, 1, os.path.join(tempfile.gettempdir(), "x.mp4"))
            self.assertEqual((seen[0], res["pronunciations_applied"]), ([[want]], applied), voice)


class Delivery(unittest.TestCase):
    def test_trim_keeps_the_speech_and_a_short_tail(self):
        import numpy as np
        a = np.concatenate([np.full(2400, 0.5, np.float32), np.zeros(24000, np.float32)])
        self.assertEqual(len(speak.trimmed(a, 24000)), 2400 + 1440)
        self.assertEqual(len(speak.trimmed(np.zeros(100, np.float32), 24000)), 100)      # silence stays as it is
        short = np.full(100, 0.5, np.float32)
        self.assertEqual(len(speak.trimmed(short, 24000)), 100)                          # never longer than it was

    @unittest.skipUnless(MODELS or speak.importlib.util.find_spec("av"), "needs PyAV")
    def test_tempo_shortens_at_the_same_rate(self):
        import numpy as np
        sr = 24000
        x = np.sin(np.arange(sr * 2) * 2 * np.pi * 220 / sr).astype(np.float32) * 0.5
        y = speak.tempo(x, sr, 1.1)
        self.assertAlmostEqual(len(y) / len(x), 1 / 1.1, delta=0.02)


class Numbers(unittest.TestCase):
    def test_german_acronyms_said_as_letters_become_letter_names(self):
        self.assertEqual(speak.buchstaben("Die KI von TKMB, BvW und der HRB, ein IT-Projekt der EU"),
                         "Die Ka-I von Te-Ka-Em-Be, Be-Vau-We und der Ha-Er-Be, ein I-Te-Projekt der E-U")
        for w in ("DAX", "DORA", "NATO", "OPAL", "NORDA", "Er", "Am", "a1B"):
            self.assertEqual(speak.buchstaben(w), w)

    """The German number speller the Pocket voice gets: it garbles digits, and years stay digits in a script."""
    def test_years(self):
        for n, w in ((2026, "zweitausendsechsundzwanzig"), (1999, "neunzehnhundertneunundneunzig"), (2000, "zweitausend"),
                     (2001, "zweitausendeins"), (2099, "zweitausendneunundneunzig"), (1900, "neunzehnhundert"),
                     (1100, "elfhundert"), (1066, "tausendsechsundsechzig"), (1000, "tausend"), (1010, "tausendzehn")):
            self.assertEqual(speak.zahl(n, year=True), w, n)

    def test_any_integer(self):
        for n, w in ((0, "null"), (1, "eins"), (11, "elf"), (17, "siebzehn"), (21, "einundzwanzig"), (30, "dreißig"),
                     (100, "hundert"), (101, "hunderteins"), (121, "hunderteinundzwanzig"), (1500, "tausendfünfhundert"),
                     (21000, "einundzwanzigtausend"), (101000, "hunderteintausend"),
                     (999999, "neunhundertneunundneunzigtausendneunhundertneunundneunzig"), (1000000, "eine Million"),
                     (2500000, "zwei Millionen fünfhunderttausend"), (1000000000, "eine Milliarde"),
                     (3000000005, "drei Milliarden fünf"), (10 ** 12 + 5, "eins" + " null" * 11 + " fünf")):
            self.assertEqual(speak.zahl(n), w, n)

    def test_digits_in_text(self):
        self.assertEqual(speak.zahlen("Seit 1999, ab 2027."), "Seit neunzehnhundertneunundneunzig, ab zweitausendsiebenundzwanzig.")
        self.assertEqual(speak.zahlen("3D-Druck bei Nord 7 Re"), "drei D-Druck bei Nord sieben Re")
        self.assertEqual(speak.zahlen("1.500 Kunden, 2,5 Prozent, 12,05"), "tausendfünfhundert Kunden, zwei Komma fünf Prozent, zwölf Komma null fünf")
        self.assertEqual(speak.zahlen("Ohne Ziffern."), "Ohne Ziffern.")
        self.assertEqual(speak.zahlen("die 1990er, den 1990ern, des 2000ers, 3Der"),
                         "die neunzehnhundertneunziger, den neunzehnhundertneunzigern, des zweitausenders, drei Der")


@unittest.skipUnless(MODELS, "FOLD_TEST_MODELS=1 runs the voice models")
class Models(unittest.TestCase):
    def test_rueck_has_y(self):
        from kokoro_onnx.config import DEFAULT_VOCAB
        speak.paths.WORK = tempfile.mkdtemp()          # a long espeak path gets its symlink here, not in the checkout
        self.addCleanup(__import__("shutil").rmtree, speak.paths.WORK, True)
        with mock.patch.dict(os.environ, {"ESPEAK_DATA_PATH": "no/such/dir"}):   # an inherited path that doesn't work
            self.assertIn("y", speak.phonemes("Rückenwind Versicherung", "de", DEFAULT_VOCAB, speak.g2p))

    def test_one_sentence_per_language(self):
        home = tmp_home(self)
        for lang, voice, text in (("en", "af_heart", "Halcyon Mutual settles glass claims."),
                                  ("de", "martin", "Die Rückenwind Versicherung meldet fünf Abschlüsse."),
                                  ("de", "juergen", "Die Rückenwind Versicherung meldet seit 2026 fünf [Claims](en).")):
            md, out = os.path.join(home, f"s-{voice}.md"), os.path.join(home, f"s-{voice}.mp4")
            open(md, "w", encoding="utf-8").write(text)
            r = run("speak.py", "synth", md, "--lang", lang, "--voice", voice, "--out", out, home=home)
            self.assertEqual(r.returncode, 0, r.stderr[-800:])
            import json
            self.assertGreater(json.loads(r.stdout)["seconds"], 0)
            self.assertIn(b"ftypisom", open(out, "rb").read(32))


if __name__ == "__main__":
    unittest.main()
