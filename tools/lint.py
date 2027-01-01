#!/usr/bin/env python3
"""Fixed checks of an issue's text: findings by item, never a refusal (run/issue.md, steps 6 and 7).

    python3 tools/lint.py issues/<YYYY-MM-DD>.json
    python3 tools/lint.py <draft.md|page.html> --date <YYYY-MM-DD>      any text: the weekday and number checks only

Prints {"findings": [{check, item, severity, what, text}], "counts": {check: n}}. A check that breaks on odd text is a
`lint` warning, never an exception. `item` is the printed item's id
(s1, b1, ...; by position when the issue has none) or, for a plain text, its line. `error`: wrong for certain, fix it;
`warning`: a person or the desk check decides. Checks:
- weekday: a weekday beside a date ("Monday, 14 December 2026", "Mon 14 Dec", "Monday, December 14", "Montag, den 14.
  Dezember", "Mo., 14.12.") that is not that date's weekday: an error with the year given, a warning without one when the
  weekday fits the date in none of the issue's year, the one before and the one after.
- number_format: outside quotations, German formats in an English paper ("2,5%", "€2,5", "1.000.000", "Mrd.", "Mio.",
  "Milliarden", "3 Billion": the German Billion is 10^12) and English ones in a German paper ("2.5 Prozent", "1,000,000",
  "billion": a Milliarde). A decimal counts only beside a unit or currency: "Version 2.0" and "pages 12,13" are no figures.
- memory_date: From the memory gives no date before the issue's day ("On 3 May", "in April", "07/2025", "2025-05-03"):
  a remembered claim is dated and older than the run. In a plain text: each line with the label "From the memory" or
  class="mem".
- memory_repeat: From the memory repeats 12 words in a row of a story body or In brief text printed in the 7 days
  before (issues/*.json): the memory is for what the reader hasn't just read.
- receipt: every number in a story's stat and headline stands in the quote of the stat's fact (`stat.fact`: the id of
  the graph edge, or a list of ids), after reading German and English formats alike ("1,2 Mrd." = "1.2bn", "4.600" =
  "4,600"), to the stat's own precision ("€256m" holds for "255,8 Mio."); years and dates are not figures. A stat
  without a fact id, an id the graph doesn't hold and a number no quote holds are warnings, logged by usage.py; a
  "billion" whose quote says "Billionen" (10^12) is an error.
- voice: in the issue's blocks written in the reader's own voice (reader.md `voice_blocks`, e.g. ["point_of_view"]: a
  post the reader may publish under their name), invented first-person experience ("I've seen", "I seldom meet", "in my
  projects", "ich habe ... erlebt") and claims about the reader's employer or holdings: first-person ones ("my shares",
  "our shareholders", "mein Arbeitgeber") and any name in reader.md `voice_private` (the employer, the holdings). A
  lexical check: it misses paraphrase and hints. Warnings: the run rewrites the sentence as a slot for the reader
  ("[your example: ...]") or cuts it.
Reads the issue, the graph's edges and reader.md from the instance; writes nothing.
"""
import datetime
import json
from decimal import Decimal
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
YEAR = r"(?:,?\s+\(?(?P<y>\d{4})\)?)?"
WEEKDAY_RX = [re.compile(p, re.I) for p in (
    rf"\b(?P<wd>{D})\b\.?[\s,(]+(?:(?:the|den)\s+)?(?P<d>\d{{1,2}}){SUF}\.?\s+(?:of\s+)?(?P<m>{M})\b\.?{YEAR}",     # Monday, 14 December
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
    "en": [(r"(?<![\d.,])\d+,\d{1,2}(?![\d,])\s*(?:%|percent\b|per cent\b|pc\b|m\b|bn\b|million|billion|euros?\b|EUR\b|€|points?\b)"
            r"|[€$£]\s?\d+,\d{1,2}(?![\d,])", "decimal comma (German format): the English paper writes a point"),
           (r"(?<![\d.,])\d{1,3}(?:\.\d{3}){2,}(?![\d.,]*\d)", "thousands dots (German format): the English paper writes commas"),
           (r"\b(?:Mrd|Mio|Bio|Tsd)\.|\b(?:Milliarden?|Millionen|Billionen)\b", "German unit left in English text"),
           (r"\d\s*Billion\b", "German Billion is 10^12 (a trillion), the English billion is a Milliarde")],
    "de": [(r"(?<![\d.,])\d+\.\d{1,2}(?![\d.])\s*(?:%|Prozent|Mio\b|Mrd\b|Millionen|Milliarden|Euro\b|EUR\b|€|Dollar\b|"
            r"USD\b|Punkte|Prozentpunkte)|[€$]\s?\d+\.\d{1,2}(?![\d.])", "Dezimalpunkt (englisches Format): die deutsche Zeitung schreibt ein Komma"),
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
            if mon not in range(1, 13):       # "Drucksache 21/1234", "circular 13/2025": no date
                continue
            if g.get("d") is None:
                last = lambda y: datetime.date(y + mon // 12, mon % 12 + 1, 1) - datetime.timedelta(days=1)
                d = last(int(g["y"])) if g.get("y") else nearest(last(ref.year).day, mon, None, ref, ahead)
            else:
                d = nearest(int(g["d"]), mon, g.get("y"), ref, ahead)
            if d:
                found.append(d)
                taken.append((m.start(), m.end()))
    return found


def weekday_findings(text, ref):
    """A date with its year: the weekday must be its own (error). Without a year the date is read in the year (the
    issue's, the one before or after) that puts it nearest the issue; within 90 days of the issue that reading decides
    (error). Further away, a weekday that fits another of those years is a warning naming that year, else an error."""
    out = []
    for rx in WEEKDAY_RX:
        for m in rx.finditer(text):
            wd = m.group("wd").lower().rstrip(".")
            want, day, mon, y = DAYS.get(wd, DE_SHORT.get(wd)), int(m.group("d")), month(m.group("m")), m.group("y")
            ds = [d for d in ([nearest(day, mon, y, ref)] if y else
                              [nearest(day, mon, str(ref.year + k), ref) for k in (-1, 0, 1)]) if d]
            if not ds or want is None:
                continue
            d = min(ds, key=lambda x: abs((x - ref).days))
            if d.weekday() == want:
                continue
            fits = [x for x in ds if x.weekday() == want]
            far = not y and abs((d - ref).days) > 90
            out.append(("weekday", "warning" if far and fits else "error", "%s is a %s, not a %s%s" % (
                d.isoformat(), d.strftime("%A"), m.group("wd"), " (it fits %d)" % fits[0].year if far and fits else ""),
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


SCALE = {"k": 3, "tsd": 3, "tausend": 3, "thousand": 3, "m": 6, "mn": 6, "mio": 6, "million": 6, "millions": 6,
         "millionen": 6, "bn": 9, "billion": 9, "billions": 9, "mrd": 9, "milliarde": 9, "milliarden": 9, "bio": 12,
         "billionen": 12, "trillion": 12, "trillions": 12, "tn": 12}
PCT = {"%", "prozent", "percent", "per cent", "pc"}
NUM_RX = re.compile(r"(?<![\w.,/])(\d{1,3}(?:[.,]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)(?:\s?(%)|\s?("
                    + alt(SCALE.keys() | PCT - {"%"}) + r")(?![^\W\d_])\.?|(?![\w%]|[.,]\d))", re.I)


def readings(s):
    """The values a numeral can be: (Decimal, digits after the separator). "1.234,5" and "1,234.5" are one value;
    "4.600" and "4,600" are both 4.6 and 4600; "2,5" is 2.5."""
    seps = re.findall(r"[.,]", s)
    if not seps:
        return [(Decimal(s), 0)]
    if len(set(seps)) == 2:
        dec = seps[-1]
        whole, frac = s.rsplit(dec, 1)
        return [(Decimal(re.sub(r"[.,]", "", whole) + "." + frac), len(frac))]
    parts = s.split(seps[0])
    if len(parts) > 2:
        return [(Decimal("".join(parts)), 0)]
    out = [(Decimal(parts[0] + "." + parts[1]), len(parts[1]))]
    return out + [(Decimal(parts[0] + parts[1]), 0)] if len(parts[1]) == 3 else out


def numbers(text):
    """[(numeral as written, kind, [(value, quantum, power)])]: kind "%" or ""; quantum is half a unit of the
    numeral's last digit, so "4.6m" stands for 4.55m to 4.65m. Years (1900 to 2100, bare) and dates are no figures.
    "Billion" with a capital is both 10^9 (English) and 10^12 (German); "Billionen" and "Bio." are 10^12."""
    t = text
    for rx in DATE_RX:
        t = rx.sub(lambda m: " " * len(m.group()), t)
    out = []
    for m in NUM_RX.finditer(t):
        num, word = m.group(1), m.group(2) or m.group(3)
        unit = (word or "").lower()
        if not unit and re.fullmatch(r"(19|20)\d\d", num):
            continue
        pows = [0] if unit in PCT or not unit else [SCALE[unit]] + ([12] if word == "Billion" else [])
        out.append((m.group(0).strip(), "%" if unit in PCT else "",
                    [(v * Decimal(10) ** p, Decimal(10) ** (p - d) / 2, p) for v, d in readings(num) for p in pows]))
    return out


def held(n, quoted, swap=False):
    """Does a quoted numeral hold numeral n? With swap, a German 10^12 is read as 10^9 (the false friend)."""
    _, kind, rs = n
    for _, qkind, qrs in quoted:
        if qkind == kind and any(abs((w / 1000 if swap and p == 12 else w) - v) <= q * Decimal("1.0001")
                                 for v, q, _ in rs for w, _, p in qrs):
            return True
    return False


def receipt(texts, quotes):
    """[(numeral, "ok" | "miss" | "false_friend")] for every figure in texts against the quotes."""
    quoted = [n for q in quotes for n in numbers(q)]
    return [(n[0], "ok" if held(n, quoted) else "false_friend" if held(n, quoted, True) else "miss")
            for t in texts for n in numbers(t)]


def receipt_findings(it, edges):
    stat = it.get("stat")
    texts = [flat(stat), it.get("headline") if isinstance(it.get("headline"), str) else ""]
    if not any(numbers(t) for t in texts):
        return []
    ids = stat.get("fact") if isinstance(stat, dict) else None
    ids = [ids] if isinstance(ids, str) else [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []
    figs = ", ".join(n[0] for t in texts for n in numbers(t))
    if not ids:
        return [("receipt", "warning", "the stat has no fact id (stat.fact): %s untraced" % figs, texts[0][:120])]
    out = [("receipt", "warning", "fact %s is not in the graph" % i, texts[0][:120]) for i in ids if i not in edges]
    quotes = [q for i in ids if i in edges for q in [edges[i].get("quote")] + [a.get("quote") for a in edges[i].get("also") or []]
              if isinstance(q, str)]
    for num, got in receipt(texts, quotes):
        if got == "miss":
            out.append(("receipt", "warning", "%s is in no quote of %s" % (num, ", ".join(ids)), texts[0][:120]))
        elif got == "false_friend":
            out.append(("receipt", "error", "%s: the quote says Billion(en), the German 10^12; in English that is a trillion"
                        % num, texts[0][:120]))
    return out


EXPERIENCE = [re.compile(p, re.I) for p in (
    r"\bI(?:'ve| have| had)?\s+(?:(?:\w+ly|often|never|always|seldom|once|also|just|first)\s+)?(?:seen|met|worked|built|led|"
    r"watched|experienced|heard|talked|spoken|sat|been|noticed|saw|ran|managed|advised|lived|remember|recall)\b",
    r"\bI\s+(?:\w+ly|often|never|always|seldom|still|keep)\s+(?:see|meet|hear|notice|find)\b",
    r"\bI\s+(?:see|meet|hear|notice|find)\b[^.!?]{0,40}\b(?:most often|often|every (?:day|week|month|time)|again and again|"
    r"all the time|regularly|in (?:every|most) )",
    r"\b(?:in|at|with|from|on) my (?:team|teams|projects?|work|experience|career|clients?|company|firm|department|practice|days)\b",
    r"\bmy (?:team|teams|clients?|colleagues|customers)\b",
    r"\b(?:when|while|since|after) I (?:was (?:at|in|with|on)|worked|joined|started|led|ran)\b",
    r"\b(?:last|this) (?:week|month|year),? I\b", r"\bwe at\b", r"\bin our (?:team|projects?|company|firm|practice)\b",
    r"\bich (?:habe|hab|hatte)\b[^.!?]{0,60}\b(?:erlebt|gesehen|getroffen|gearbeitet|beobachtet|geführt|aufgebaut|begleitet|"
    r"mitbekommen|gelernt)\b",
    r"\bich (?:erlebe|treffe|beobachte|sehe (?:oft|immer wieder|häufig|selten|regelmäßig|ständig|jeden))\b",
    r"\b(?:in|aus|bei|mit) mein(?:em|en|er)? (?:Team|Projekt|Projekten|Erfahrung|Arbeit|Alltag|Kunden|Firma|Unternehmen|"
    r"Abteilung|Laufbahn)\b", r"\bmeiner Erfahrung nach\b", r"\bbei uns im (?:Team|Haus|Unternehmen)\b",
    r"\bals ich (?:noch )?(?:bei|in|im|für)\b")]
OWNERSHIP = [re.compile(p, re.I) for p in (
    r"\bmy (?:employer|shares|stake|equity|options|company|firm|own firm|investment)\b",
    r"\bour (?:shareholders?|owners?|investors?|stake|parent|exit)\b", r"\bas an? (?:employee|shareholder|investor|owner)\b",
    r"\bmein(?:e|en|em|er)? (?:Arbeitgeber|Aktien|Anteile|Anteilen|Beteiligung|Firma|Unternehmen|Investment)\b",
    r"\bunser(?:e|en|er)? (?:Eigentümer|Gesellschafter|Investoren|Aktionäre|Exit)\b")]


LABELS = ("honestly frankly my our the this that here mein meine unser unsere der die das ein eine ehrlich fazit kurz "
          "note bottom update why what lesson ps also so und and but aber in im summary takeaway").split()
ATTRIBUTED = re.compile(r"^\W*(?!(?i:%s)\b)[A-ZÄÖÜ][^\s:.!?]*(?:\s+[^\s:.!?]+){0,3}\s*:\s" % "|".join(LABELS)
                        + r"|\b(?:says|said|sagt|sagte|so)\s+(?:the\s+|der\s+|die\s+|das\s+|its\s+|ihr\s+|sein\s+)?[\w-]+"
                        + r"|\b(?:according to|laut)\b")


def voice_findings(text, private):
    """First-person experience and ownership claims in the reader's own voice, quotations and reported speech
    ("Müller: Ich habe ...", "Halcyon's chief: ...", "..., says the CEO") aside; the reader's own labels ("Honestly:",
    "My take:", "Fazit:") are no attribution. A voice_private name counts wherever it stands outside quotations,
    reported speech and labels included ("Halcyon: a strong year.")."""
    u = t = unquoted(text)
    out = []
    t = re.sub(r"[^\n.!?]+[.!?]?", lambda m: " " * len(m.group()) if ATTRIBUTED.search(m.group().strip()) else m.group(), t)
    for rx in EXPERIENCE:
        out += [("voice", "warning", "first-person experience the sources can't back: make it a slot for the reader "
                 "(\"[your example: ...]\") or cut it", t[max(0, m.start() - 40):m.end() + 40].strip()) for m in rx.finditer(t)]
    for rx in OWNERSHIP:
        out += [("voice", "warning", "a claim about the reader's employer or holdings: the reader's own post never makes "
                 "one", t[max(0, m.start() - 40):m.end() + 40].strip()) for m in rx.finditer(t)]
    for name in private:
        out += [("voice", "warning", "names %s, which reader.md's voice_private keeps out of the reader's own post" % name,
                 u[max(0, m.start() - 40):m.end() + 40].strip())
                for m in re.finditer(r"(?<!\w)%s(?!\w)" % re.escape(name), u, re.I)]     # reported speech too
    return out


def repeat_findings(mem, ref, printed):
    """printed: [(date, item, text)] of the last 7 days; one finding per earlier item that shares 12 words in a row."""
    import graph
    sh = graph.shingles(mem, 12)
    return [("memory_repeat", "warning", "From the memory repeats %s %s word for word: the reader read it this week"
             % (d, i), mem[:120]) for d, i, t in printed if sh & graph.shingles(t, 12)]


def printed_week(ref):
    """[(date, item, text)]: story bodies and In brief texts of the issues of the 7 days before ref (issues/*.json)."""
    out = []
    for k in range(1, 8):
        d = (ref - datetime.timedelta(days=k)).isoformat()
        try:
            iss = json.load(open(os.path.join(paths.HOME, "issues", d + ".json"), encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out += [(d, i, flat(it.get("body")) + "\n" + flat(it.get("text"))) for i, it in items(iss) if i[0] in "sb"]
    return out


def finding(check, item, sev, what, text):
    return {"check": check, "item": item, "severity": sev, "what": what, "text": text}


MEM_LINE = re.compile(r'class="mem"|from the memory', re.I)


def lint_text(text, date, lang):
    """A plain text (the draft, a page): weekday and number formats by line, and the memory date of each line marked
    as From the memory (the label, or class="mem")."""
    ref, out = datetime.date.fromisoformat(date), []
    for n, line in enumerate(text.splitlines(), 1):
        res = safe(weekday_findings, line, ref) + safe(format_findings, line, lang)
        if MEM_LINE.search(line):
            res += safe(memory_findings, MEM_LINE.sub("", line), ref)
        out += [finding(c, "line %d" % n, s, w, t) for c, s, w, t in res]
    return out


def safe(check, *args):
    """A check that breaks on odd text gives a finding saying so, never an exception: the run goes on."""
    try:
        return check(*args)
    except Exception as e:      # noqa: BLE001
        return [("lint", "warning", "%s failed: %s: %s" % (check.__name__, type(e).__name__, e), "")]


def lint_issue(issue, lang=None, edges=None):
    lang = lang or paths.cfg("language") or "en"
    if edges is None and any(isinstance(s, dict) and s.get("stat") for s in issue.get("stories") or []):
        import graph
        edges = graph.load()[1]
    ref = datetime.date.fromisoformat(str(issue["date"])[:10])
    out, week = [], None
    for iid, it in items(issue):
        text = "\n".join(flat(it.get(k)) for k in TEXT_KEYS if it.get(k))
        res = safe(weekday_findings, text, ref) + safe(format_findings, text, lang)
        if isinstance(it.get("from_memory"), str) and it["from_memory"].strip():
            res += safe(memory_findings, it["from_memory"], ref)
            week = printed_week(ref) if week is None else week
            res += safe(repeat_findings, it["from_memory"], ref, week)
        if "stat" in it:
            res += safe(receipt_findings, it, edges or {})
        out += [finding(c, iid, s, w, t) for c, s, w, t in res]
    listed = lambda v: [v] if isinstance(v, str) else v if isinstance(v, list) else []
    private = [n for n in listed(paths.cfg("voice_private")) if isinstance(n, str) and n.strip()]
    for key in listed(paths.cfg("voice_blocks")):
        if isinstance(key, str) and issue.get(key):
            out += [finding(c, key, s, w, t) for c, s, w, t in safe(voice_findings, flat(issue[key]), private)]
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
