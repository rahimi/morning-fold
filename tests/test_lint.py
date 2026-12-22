"""tools/lint.py: fixed checks of an issue's text, by item, never a refusal. Fixtures are fictional."""
import json
import os
import sys
import unittest

from common import ENGINE, EXAMPLE, run

sys.path.insert(0, os.path.join(ENGINE, "tools"))
import lint  # noqa: E402


def checks(findings, check=None):
    return [(f["item"], f["severity"]) for f in findings if check in (None, f["check"])]


def issue(**story):
    return {"date": "2026-03-04", "stories": [{"id": "s1", "headline": "Corvane names a claims chief", **story}]}


class Weekday(unittest.TestCase):
    """A weekday beside a date must be that date's weekday, in English and German, with or without the year."""

    def test_wrong_weekdays_are_errors_right_ones_pass(self):
        wrong = ["Corvane said on Monday, 4 March 2026 that", "the hearing on Tuesday 5 Mar",
                 "results on Thursday, March 6", "am Donnerstag, 4. März 2026", "Termin: Mi., 5.3.2026",
                 "on Thursday, 2 January"]
        right = ["Corvane said on Wednesday, 4 March 2026 that", "the hearing on Thursday 5 Mar",
                 "results on Friday, March 6", "am Mittwoch, 4. März 2026", "Termin: Do., 5.3.2026",
                 "on Friday, 2 January", "on Monday 12 analysts said", "Friday, 14.5% up"]
        for t in wrong:
            self.assertEqual(checks(lint.lint_issue(issue(body=[t]), lang="en"), "weekday"), [("s1", "error")], t)
        for t in right:
            self.assertEqual(checks(lint.lint_issue(issue(body=[t]), lang="en"), "weekday"), [], t)

    def test_plain_text_is_checked_by_line(self):
        f = lint.lint_text("Cover\nWednesday, 4 March 2026\nTuesday, 4 March 2026\n", "2026-03-04", "en")
        self.assertEqual([(x["item"], x["check"]) for x in f], [("line 3", "weekday")])


class NumberFormat(unittest.TestCase):
    """German formats in an English paper and English ones in a German paper, outside quotations, are warnings."""

    def test_formats_by_language_quotes_excepted(self):
        en = ["growth of 2,5% in the year", "1.250.000 contracts", "EUR 3 Mrd. of premiums", "1,2 Milliarden euros",
              "a 2 Billion programme"]
        for t in en:
            self.assertEqual(set(checks(lint.lint_issue(issue(deck=t), lang="en"), "number_format")), {("s1", "warning")}, t)
        clean_en = ['the board said "2,5 Prozent mehr" in the letter', "growth of 2.5%", "1,250,000 contracts",
                    "EUR 3bn of premiums", "its 1.250bn programme", "on 3.12.2026", "articles 5, 6 and 7"]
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


class Cli(unittest.TestCase):
    def test_example_issues_are_clean_and_items_are_named(self):
        for f in ("2026-03-03.json", "2026-03-04.json"):
            r = run("lint.py", os.path.join(EXAMPLE, "issues", f), check=True)
            self.assertEqual(json.loads(r.stdout)["findings"], [], f)
        iss = {"date": "2026-03-04", "stories": [{"deck": "Monday, 4 March"}, {"deck": "Wednesday, 4 March"}],
               "in_brief": [{"text": "Tuesday, 4 March"}]}
        self.assertEqual(checks(lint.lint_issue(iss, lang="en")), [("s1", "error"), ("b1", "error")])


if __name__ == "__main__":
    unittest.main()
