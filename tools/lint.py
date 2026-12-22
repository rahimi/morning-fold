#!/usr/bin/env python3
"""Fixed checks of an issue's text: findings by item, never a refusal (RUN.md steps 6 and 7).

    python3 tools/lint.py issues/<YYYY-MM-DD>.json
    python3 tools/lint.py <draft.md|page.html> --date <YYYY-MM-DD>      any text: the weekday and number checks only

Prints {"findings": [{check, item, severity, what, text}], "counts": {check: n}}. `item` is the printed item's id
(s1, b1, ...; by position when the issue has none) or, for a plain text, its line. `error`: wrong for certain, fix it;
`warning`: a person or the desk check decides. Checks:
- weekday: a weekday beside a date ("Monday, 14 December", "Mon 14 Dec", "Monday, December 14", "Montag, 14. Dezember",
  "Mo., 14.12.") that is not that date's weekday (error). A date without a year is read in the year nearest the issue.
- number_format: outside quotations, German formats in an English paper ("2,5", "1.000.000", "Mrd.", "Mio.",
  "Milliarden", "3 Billion": the German Billion is 10^12) and English ones in a German paper ("2.5", "1,000,000",
  "billion": a Milliarde).
- memory_date: From the memory gives no date before the issue's day ("On 3 May", "in April", "07/2025", "2025-05-03"):
  a remembered claim is dated and older than the run.
Reads issues/*.json and the reader's `language` from the instance; writes nothing.
"""
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

MONTHS = {}
for i, names in enumerate([
        "january jan januar jänner jan.", "february feb februar feb.", "march mar märz mär mrz",
        "april apr", "may mai", "june jun juni", "july jul juli", "august aug", "september sep sept",
        "october oct oktober okt", "november nov", "december dec dezember dez"], 1):
    for n in names.split():
        MONTHS[n.rstrip(".")] = i
DAYS = {}
for i, names in enumerate(["monday mon montag", "tuesday tue tues dienstag", "wednesday wed mittwoch",
                           "thursday thu thur thurs donnerstag", "friday fri freitag",
                           "saturday sat samstag sonnabend", "sunday sun sonntag"]):
    for n in names.split():
        DAYS[n] = i
DE_SHORT = dict(zip(["mo", "di", "mi", "do", "fr", "sa", "so"], range(7)))     # only before a numeric date
alt = lambda keys: "|".join(sorted(keys, key=len, reverse=True))
M, D = alt(MONTHS), alt(DAYS)
SUF = r"(?:st|nd|rd|th)?"
YEAR = r"(?:,?\s+(?P<y>\d{4}))?"
WEEKDAY_RX = [re.compile(p, re.I) for p in (
    rf"\b(?P<wd>{D})\b\.?[\s,(]+(?:the\s+)?(?P<d>\d{{1,2}}){SUF}\.?\s+(?:of\s+)?(?P<m>{M})\b\.?{YEAR}",     # Monday, 14 December
    rf"\b(?P<wd>{D})\b\.?[\s,(]+(?P<m>{M})\b\.?\s+(?P<d>\d{{1,2}}){SUF}\b{YEAR}",                        # Monday, December 14
    rf"\b(?P<wd>{alt(DE_SHORT)}|{D})\.?[\s,(]+(?:den\s+)?(?P<d>\d{{1,2}})\.(?P<m>\d{{1,2}})\.(?P<y>\d{{4}}|\d{{2}}(?!\d))?")]  # Mo., 14.12.
DATE_RX = [re.compile(p, re.I) for p in (
    rf"\b(?P<d>\d{{1,2}}){SUF}\.?\s+(?:of\s+)?(?P<m>{M})\b\.?{YEAR}",
    rf"\b(?P<m>{M})\b\.?\s+(?P<d>\d{{1,2}}){SUF}\b(?!\s*(?:%|[.,]\d)){YEAR}",
    r"\b(?P<y>\d{4})-(?P<m>\d{2})-(?P<d>\d{2})\b",
    r"\b(?P<d>\d{1,2})\.(?P<m>\d{1,2})\.(?P<y>\d{4})\b",
    rf"\b(?P<m>{M})\b\.?\s+(?P<y>\d{{4}})\b",                                                            # May 2025: its last day
    r"(?<![\d/.])(?P<m>\d{1,2})/(?P<y>\d{4})\b",                                                             # 07/2025
    rf"\b(?:in|since|from|until|by|im|seit|bis)\s+(?P<m>{M})\b(?!\.?\s*\d)")]                                   # in April
QUOTED = re.compile(r'"[^"\n]{0,800}"|„[^“”"\n]{0,800}[“”"]|“[^”\n]{0,800}”|«[^»\n]{0,800}»|»[^«\n]{0,800}«')
FORMATS = {
    "en": [(r"(?<![\d.,])\d+,\d{1,2}(?![\d,])", "decimal comma (German format): the English paper writes a point"),
           (r"(?<![\d.,])\d{1,3}(?:\.\d{3}){2,}(?![\d.,]*\d)", "thousands dots (German format): the English paper writes commas"),
           (r"\b(?:Mrd|Mio|Bio|Tsd)\.|\b(?:Milliarden?|Millionen|Billionen)\b", "German unit left in English text"),
           (r"\d\s*Billion\b", "German Billion is 10^12 (a trillion), the English billion is a Milliarde")],
    "de": [(r"(?<![\d.,])\d+\.\d{1,2}(?![\d.])(?!\s*Uhr)", "Dezimalpunkt (englisches Format): die deutsche Zeitung schreibt ein Komma"),
           (r"(?<![\d.,])\d{1,3}(?:,\d{3}){2,}(?![\d.,]*\d)", "Tausenderkommas (englisches Format)"),
           (r"\bbillions?\b|\d\s*bn\b", "billion (englisch) ist eine Milliarde, keine Billion")]}


def unquoted(text):
    """The text with its quotations blanked (same length, so offsets stay): quotes keep their own language."""
    return QUOTED.sub(lambda m: " " * len(m.group()), text)


def month(s):
    return int(s) if s.isdigit() else MONTHS.get(s.lower().rstrip("."))


def nearest(day, mon, year, ref, ahead=183):
    """The date (day, month, year or None) nearest to ref and at most `ahead` days after it: a date without a year is
    read in ref's year, the one before or the one after. None when it is no date."""
    out = []
    for y in ([int(year) + (2000 if len(year) == 2 else 0)] if year else [ref.year - 1, ref.year, ref.year + 1]):
        try:
            d = datetime.date(y, mon, day)
            if year or (d - ref).days <= ahead:
                out.append(d)
        except (ValueError, TypeError):
            pass
    return min(out, key=lambda d: abs((d - ref).days)) if out else None


def dates(text, ref, ahead=31):
    """Every date the text gives, read as nearest() (a memory looks back: a date without a year more than `ahead`
    days after ref is last year's); a month without a day counts as its last day."""
    found, taken = [], []
    for rx in DATE_RX:
        for m in rx.finditer(text):
            if any(a <= m.start() < b for a, b in taken):
                continue
            g = m.groupdict()
            mon = month(g["m"])
            if g.get("d") is None and mon in range(1, 13):
                last = lambda y: datetime.date(y + mon // 12, mon % 12 + 1, 1) - datetime.timedelta(days=1)
                d = last(int(g["y"])) if g.get("y") else nearest(last(ref.year).day, mon, None, ref, ahead)
            else:
                d = nearest(int(g["d"]), mon, g.get("y"), ref, ahead)
            if d:
                found.append(d)
                taken.append((m.start(), m.end()))
    return found


def weekday_findings(text, ref):
    out = []
    for rx in WEEKDAY_RX:
        for m in rx.finditer(text):
            wd = m.group("wd").lower().rstrip(".")
            want = DAYS.get(wd, DE_SHORT.get(wd))
            d = nearest(int(m.group("d")), month(m.group("m")), m.group("y"), ref)
            if d and want is not None and d.weekday() != want:
                out.append(("weekday", "error", "%s is a %s, not a %s" % (d.isoformat(), d.strftime("%A"), m.group("wd")),
                            m.group(0)))
    return out


def format_findings(text, lang):
    t = unquoted(text)
    return [("number_format", "warning", why, t[max(0, m.start() - 20):m.end() + 20].strip())
            for rx, why in FORMATS.get(lang[:2], []) for m in re.finditer(rx, t)]


def memory_findings(mem, ref):
    if not any(d < ref for d in dates(mem, ref)):
        return [("memory_date", "warning", "From the memory gives no date before the issue's day: a claim from the memory "
                 "is dated, and in the graph or archive before this run", mem[:120])]
    return []


def flat(v):
    """Every string in a value (lists and dicts, the stat's {num, label} too), joined by newlines."""
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return "\n".join(flat(x) for k, x in v.items() if k not in ("fact", "from", "sources", "id"))
    if isinstance(v, list):
        return "\n".join(flat(x) for x in v)
    return ""


TEXT_KEYS = ("kicker", "headline", "deck", "stat", "body", "from_memory", "my_read", "text")


def items(issue):
    """(item id, item dict) for every story (s1, ...), In brief item (b1, ...), the back page and the letter."""
    out = []
    for key, p in (("stories", "s"), ("in_brief", "b")):
        for k, it in enumerate(x for x in issue.get(key) or [] if isinstance(x, dict)):
            out.append((it.get("id") or "%s%d" % (p, k + 1), it))
    for key in ("back_page", "letter"):
        if isinstance(issue.get(key), dict):
            out.append((key, issue[key]))
    return out


def finding(check, item, sev, what, text):
    return {"check": check, "item": item, "severity": sev, "what": what, "text": text}


def lint_text(text, date, lang):
    """A plain text (the draft, a page): weekday and number formats, by line."""
    ref, out = datetime.date.fromisoformat(date), []
    for n, line in enumerate(text.splitlines(), 1):
        out += [finding(c, "line %d" % n, s, w, t) for c, s, w, t in weekday_findings(line, ref) + format_findings(line, lang)]
    return out


def lint_issue(issue, lang=None):
    lang = lang or paths.cfg("language") or "en"
    ref = datetime.date.fromisoformat(str(issue["date"])[:10])
    out = []
    for iid, it in items(issue):
        text = "\n".join(flat(it.get(k)) for k in TEXT_KEYS if it.get(k))
        res = weekday_findings(text, ref) + format_findings(text, lang)
        if isinstance(it.get("from_memory"), str) and it["from_memory"].strip():
            res += memory_findings(it["from_memory"], ref)
        out += [finding(c, iid, s, w, t) for c, s, w, t in res]
    return out


def report(findings):
    counts = {}
    for f in findings:
        counts[f["check"]] = counts.get(f["check"], 0) + 1
    return {"findings": findings, "counts": counts,
            "errors": sum(f["severity"] == "error" for f in findings)}


def main(args):
    if not args or {"-h", "--help"} & set(args):
        sys.exit(__doc__)
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else d
    f = args[0]
    if not os.path.isfile(f):
        sys.exit(f"no such file: {f}")
    if f.endswith(".json"):
        res = lint_issue(json.load(open(f, encoding="utf-8")))
    else:
        date = opt("--date")
        if not date:
            sys.exit("a plain text needs --date YYYY-MM-DD")
        res = lint_text(open(f, encoding="utf-8").read(), date, paths.cfg("language") or "en")
    print(json.dumps(report(res), ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
