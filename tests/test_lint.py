"""tools/lint.py: fixed checks of an issue's text, by item, never a refusal. Fixtures are fictional."""
import json
import os
import sys
import unittest

from common import ENGINE, EXAMPLE, run, tmp_home

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import lint  # noqa: E402


def checks(findings, check=None):
    return [(f["item"], f["severity"]) for f in findings if check in (None, f["check"])]


def issue(**story):
    return {"date": "2026-03-04", "stories": [{"id": "s1", "headline": "Corvane names a claims chief", **story}]}


class Weekday(unittest.TestCase):
    """A weekday beside a date must be that date's weekday, in English and German, with or without the year."""

    def test_wrong_weekdays_are_errors_right_ones_pass(self):
        wrong = ["Corvane said on Monday, 4 March 2026 that", "am Donnerstag, 4. März 2026", "Termin: Mi., 5.3.2026",
                 "Montag, den 1. Dezember 2026", "on Monday, 4 March (2026)"]
        undated = ["the hearing on Tuesday 5 Mar", "results on Monday, March 6", "on Sunday, 2 January",   # near: errors
                   "on Friday, 2 May"]
        right = ["Corvane said on Wednesday, 4 March 2026 that", "the hearing on Thursday 5 Mar",
                 "results on Friday, March 6", "am Mittwoch, 4. März 2026", "Termin: Do., 5.3.2026",
                 "on Friday, 2 January", "on Monday 12 analysts said", "Friday, 14.5% up", "Dienstag, den 1. Dezember 2026",
                 "on Wednesday, 4 March (2026)", "on Sunday 31 May", "on Thursday, 2 October"]     # 2 October: last year's
        for t in wrong + undated:
            self.assertEqual(checks(lint.lint_issue(issue(body=[t]), lang="en"), "weekday"), [("s1", "error")], t)
        for t in right:
            self.assertEqual(checks(lint.lint_issue(issue(body=[t]), lang="en"), "weekday"), [], t)
        far = lint.lint_issue(issue(body=["on Friday, 2 October"]), lang="en")         # nearest 2025 is a Thursday
        self.assertEqual([(f["severity"], f["what"][-14:]) for f in far], [("warning", "(it fits 2026)")])

    def test_the_issue_week_decides(self):
        late = dict(issue(), date="2026-12-22")
        for t in ["Mon 22 Dec", "Montag, 22. Dezember", "Mo., 22.12.", "Wednesday, 24 Dec", "Sat, Dec 27",
                  "Sonnabend, 27. Dezember", "Am Fr., 19.12."]:
            late["stories"][0]["body"] = [t]
            self.assertEqual(checks(lint.lint_issue(late, lang="en"), "weekday"), [("s1", "error")], t)
        late["stories"][0]["body"] = ["Tue 22 Dec, Sun 27 Dec"]
        self.assertEqual(checks(lint.lint_issue(late, lang="en"), "weekday"), [])
        late["stories"][0]["body"] = ["Sunday 31 May"]          # nearest is 2027 (a Monday): 2026 fits, a warning, never silence
        self.assertEqual(checks(lint.lint_issue(late, lang="en"), "weekday"), [("s1", "warning")])

    def test_plain_text_is_checked_by_line(self):
        f = lint.lint_text("Cover\nWednesday, 4 March 2026\nTuesday, 4 March 2026\n**From the memory** Corvane said so."
                           "\n<p class=\"mem\"><b>From the memory</b>On 2 March Corvane said so.</p>\n", "2026-03-04", "en")
        self.assertEqual([(x["item"], x["check"]) for x in f], [("line 3", "weekday"), ("line 4", "memory_date")])

    def test_odd_text_never_raises(self):
        for t in ["Drucksache 21/1234 of 2026", "circular 13/2025", "circular 00/2025", "Monday, 31 February"]:
            self.assertEqual(lint.lint_issue(issue(from_memory=t, body=[t]), lang="en")[0]["check"], "memory_date", t)
        boom = lambda *a: 1 / 0
        self.assertEqual(lint.safe(boom)[0][:2], ("lint", "warning"))


class NumberFormat(unittest.TestCase):
    """German formats in an English paper and English ones in a German paper, outside quotations, are warnings."""

    def test_formats_by_language_quotes_excepted(self):
        en = ["growth of 2,5% in the year", "1.250.000 contracts", "EUR 3 Mrd. of premiums", "1,2 Milliarden euros",
              "a 2 Billion programme"]
        for t in en:
            self.assertEqual(set(checks(lint.lint_issue(issue(deck=t), lang="en"), "number_format")), {("s1", "warning")}, t)
        clean_en = ['the board said "2,5 Prozent mehr" in the letter', "growth of 2.5%", "1,250,000 contracts",
                    "EUR 3bn of premiums", "its 1.250bn programme", "on 3.12.2026", "articles 5, 6 and 7",
                    "pages 12,13", "items 2,3 and 4"]
        self.assertEqual(checks(lint.lint_issue(issue(deck="a fee of €2,50"), lang="en"), "number_format"), [("s1", "warning")])
        for t in ["Version 2.0", "Kapitel 3.2", "IFRS 9.5", "Art. 28.2", "Python 3.12", "bis 2.12"]:
            self.assertEqual(checks(lint.lint_issue(issue(deck=t), lang="de"), "number_format"), [], t)
        for t in clean_en:
            self.assertEqual(checks(lint.lint_issue(issue(deck=t), lang="en"), "number_format"), [], t)
        self.assertEqual(checks(lint.lint_issue(issue(deck="ein Plus von 2.5 Prozent"), lang="de"), "number_format"),
                         [("s1", "warning")])
        self.assertEqual(checks(lint.lint_issue(issue(deck="3 billion Euro Prämien"), lang="de"), "number_format"),
                         [("s1", "warning")])
        self.assertEqual(checks(lint.lint_issue(issue(deck="ein Plus von 2,5 Prozent um 14.30 Uhr"), lang="de"),
                                "number_format"), [])


class MemoryDate(unittest.TestCase):
    """From the memory names a date before the issue's day; a claim dated today or undated is a warning."""

    def test_undated_or_todays_memory_warns(self):
        for mem in ["Corvane said this morning it would hire.", "On 4 March Corvane said it would hire.",
                    "Corvane will report on 20 March."]:
            self.assertEqual(checks(lint.lint_issue(issue(from_memory=mem), lang="en"), "memory_date"),
                             [("s1", "warning")], mem)
        for mem in ["On 27 February the supervisor proposed an inventory.", "In its deck dated 07/2025 Tallyfern said",
                    "In December Halcyon said", "Am 3. März 2026 sagte Halcyon", "Halcyon said (2025-11-30) that",
                    "In May 2025 Halcyon said", "On 20 April Halcyon said"]:     # 20 April: last year's, not next month's
            self.assertEqual(checks(lint.lint_issue(issue(from_memory=mem), lang="en"), "memory_date"), [], mem)


class Receipt(unittest.TestCase):
    """Every figure of the stat and the headline stands in the quote of the stat's fact, German or English format."""
    EDGES = {"e:1": {"quote": "Die Halcyon Mutual zahlte rund 255,8 Mio. Euro, 4.600 Schäden wurden in 12 Prozent der Zeit erledigt"},
             "e:2": {"quote": "an investment of 1.250 billion", "also": [{"quote": "Volumen von 3 Billionen Euro"}]}}

    def found(self, stat, headline="Halcyon settles"):
        return [(f["severity"], f["what"].split(" ")[0]) for f in
                lint.lint_issue(issue(stat=stat, headline=headline), lang="en", edges=self.EDGES) if f["check"] == "receipt"]

    def test_figures_trace_to_the_facts_quote(self):
        self.assertEqual(self.found({"num": "€256m", "label": "paid in 2025, on 3 March", "fact": "e:1"},
                                    "Halcyon settles 4,600 claims at 12%"), [])
        self.assertEqual(self.found({"num": "4.6k", "label": "claims", "fact": ["e:1"]}), [])
        self.assertEqual(self.found({"num": "€1.25bn", "label": "invested", "fact": "e:2"}), [])
        self.assertEqual(self.found("€257m paid (e:1 says otherwise)"), [("warning", "the")])          # no fact id
        self.assertEqual(self.found({"num": "€257m", "label": "paid", "fact": "e:1"}), [("warning", "257m")])
        self.assertEqual(self.found({"num": "13%", "label": "of the time", "fact": "e:1"}), [("warning", "13%")])
        self.assertEqual(self.found({"num": "12", "label": "teams", "fact": "e:1"}), [("warning", "12")])   # 12 Prozent
        self.assertEqual(self.found({"num": "38%", "label": "settled", "fact": "e:9"}),
                         [("warning", "fact"), ("warning", "38%")])
        self.assertEqual(self.found({"num": "€3bn", "label": "volume", "fact": "e:2"}), [("error", "3bn:")])
        self.assertEqual(self.found({"num": "€3tn", "label": "volume", "fact": "e:2"}), [])
        self.assertEqual(self.found({"num": "", "label": "no figure in 2025"}), [])

    def test_numbers_read_both_formats(self):
        val = lambda t: sorted({str(v.normalize()) for _, _, rs in lint.numbers(t) for v, _, _ in rs})
        self.assertEqual(val("1,2 Mrd."), ["1.2E+9"])
        self.assertEqual(val("1.234,5"), ["1234.5"])
        self.assertEqual(val("4.600"), ["4.6", "4.6E+3"])
        self.assertEqual(val("92.8%gross"), ["92.8"])
        self.assertEqual(val("in 2025, Q3 and on 3 March, 4changes"), [])


class MemoryRepeat(unittest.TestCase):
    """From the memory never repeats, word for word, what the last seven days printed."""

    def test_twelve_words_from_last_weeks_body_warn(self):
        home = tmp_home(self)          # issues/2026-03-03.json: "Halcyon Mutual says its claims assistant settles simple ..."
        def found(date, mem):
            f = os.path.join(home, "issues", date + ".json")
            json.dump({"date": date, "stories": [{"id": "s1", "from_memory": mem}]}, open(f, "w"))
            r = json.loads(run("lint.py", f, home=home, check=True).stdout)["findings"]
            os.remove(f)
            return [(x["item"], x["what"][:40]) for x in r if x["check"] == "memory_repeat"]
        copy = "As we noted on 2 March, Halcyon Mutual says its claims assistant settles simple glass claims end to end."
        self.assertEqual(found("2026-03-06", copy), [("s1", "From the memory repeats 2026-03-03 s1 wo")])
        self.assertEqual(found("2026-03-11", copy), [])                                         # eight days on
        self.assertEqual(found("2026-03-06", "On 2 March: Halcyon Mutual says its claims assistant settles simple glass claims end"), [])   # 11 words


class Voice(unittest.TestCase):
    """Text in the reader's own voice: invented experience and ownership claims are warnings, quotations aside."""

    def test_experience_and_ownership_claims_fire_argument_does_not(self):
        fire = ["I seldom meet a team with a plan.", "In my experience this always fails.", "I've seen this twice.",
                "In my projects the budget is missing.", "When I was at a carrier we tried.", "My team built one.",
                "Ich habe das oft erlebt.", "Ich sehe immer wieder dasselbe.", "I once met a claims chief.", "In meinen Projekten fehlt der Owner.",
                "As a shareholder I welcome it.", "Meine Aktien steigen.", "Our investors want a dividend."]
        calm = ["I see three reasons this matters.", "I think the plan is missing.", "Who maintains the system?",
                'Its chief said "I have seen this before".', "Ich glaube, das ist falsch.", "Insurers rarely publish it.",
                "Halcyon's chief: I've seen this twice.", "I've seen this twice, says the CEO.", "Müller: Ich habe das oft erlebt.",
                "I've seen it before, according to Solberg.", "When I was reading the filing, one line stood out."]
        for t in ["Honestly: I have seen this twice.", "My take: I have seen this twice.", "Fazit: Ich habe das oft erlebt."]:
            self.assertEqual(len(lint.voice_findings(t, [])), 1, t)        # the reader's own labels, no attribution
        for t in fire:
            self.assertEqual(len(lint.voice_findings(t, [])), 1, t)
        for t in calm:
            self.assertEqual(lint.voice_findings(t, []), [], t)
        self.assertEqual(len(lint.voice_findings("Tallyfern's owners may sell; tallyfern is a vendor.", ["Tallyfern"])), 2)
        self.assertEqual(lint.voice_findings("Tallyferns and Corvane", ["Tallyfern"]), [])

    def test_a_private_name_warns_in_reported_speech_too(self):
        for t in ["Halcyon: a strong year.", "A strong year, says Halcyon.", "Ruth Calder: Halcyon had a strong year."]:
            self.assertEqual([w[:25] for _, _, w, _ in lint.voice_findings(t, ["Halcyon"])], ["names Halcyon, which read"], t)

    def test_only_the_blocks_reader_md_names_and_its_private_names(self):
        home = tmp_home(self)
        iss = {"date": "2026-03-06", "stories": [{"id": "s1", "body": "I seldom meet this."}],
               "point_of_view": {"headline": "Who runs the bot?", "text": ["I seldom meet a budget.", "Halcyon will sell."]}}
        f = os.path.join(home, "issues", "2026-03-06.json")
        json.dump(iss, open(f, "w"))
        voice = lambda: [(x["item"], x["what"][:5]) for x in json.loads(run("lint.py", f, home=home, check=True).stdout)["findings"]]
        self.assertEqual(voice(), [])                                      # no voice_blocks: nothing is the reader's voice
        p = os.path.join(home, "reader.md")
        text = open(p).read()
        open(p, "w").write(text.replace("\n---\n", '\nvoice_blocks: ["point_of_view"]\nvoice_private: ["Halcyon"]\n---\n', 1))
        self.assertEqual(voice(), [("point_of_view", "first"), ("point_of_view", "names")])
        open(p, "w").write(text.replace("\n---\n", '\nvoice_blocks: point_of_view\nvoice_private: Halcyon\n---\n', 1))
        self.assertEqual(voice(), [("point_of_view", "first"), ("point_of_view", "names")])     # one name, not a list


class Cli(unittest.TestCase):
    def test_example_issues_are_clean_and_items_are_named(self):
        for f in ("2026-03-03.json", "2026-03-04.json"):
            r = run("lint.py", os.path.join(EXAMPLE, "issues", f), check=True)
            self.assertEqual(json.loads(r.stdout)["findings"], [], f)
        iss = {"date": "2026-03-04", "stories": [{"deck": "Monday, 4 March 2026"}, {"deck": "Wednesday, 4 March 2026"}],
               "in_brief": [{"text": "Tuesday, 4 March 2026"}]}
        self.assertEqual(checks(lint.lint_issue(iss, lang="en")), [("s1", "error"), ("b1", "error")])


if __name__ == "__main__":
    unittest.main()
