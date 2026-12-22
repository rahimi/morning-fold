#!/usr/bin/env python3
"""The evaluation harness: cases from frozen days, fixed scorers, paired statistics (EVALS.md says how to run it).

    python3 tools/evals.py cases [--role desk-check] [--seed-errors K] [--seed S]          (in a replay, with its env)
    python3 tools/evals.py score <cases.jsonl> [--results <results.jsonl>] [--variant NAME]  (in a replay, with its env)
    python3 tools/evals.py plan --margin <m> [--margin <scorer>=<m> ...] [--critical <scorer>,...] --out <plan.json>
    python3 tools/evals.py stats --base <scores.jsonl> [--variant <scores.jsonl> ...] [--aa <scores.jsonl>] [--plan <plan.json>]
    python3 tools/evals.py size [--base 0.9] [--drop 0.05] [--corr 0.5] [--per-day 20] [--icc 0.05] [--two-sided]

cases: one case per role for the replayed day (`replay.py prepare` made the folder; run with the `env` it printed), as a
JSON line on stdout. The desk check's case is its input draft, item by item with the item ids of the run (s1, b1, ...):
.work/draft.md when the run kept it, else the published issue (issues/<date>.json at the run's commit, read from the live
instance through git; its desk-check fixes are already made, so `expect` is what that run fixed, not findable). Each item
carries the URLs of the articles its story cites (the day's Story node) and the quotes of its stat's facts. With
--seed-errors K a second case holds K invented errors of four kinds, the ground truth of the seeded-error test: a changed
figure, a changed date or weekday, an unsupported sentence added, an attribution removed (`seeded`: item, kind, what
was changed). Seeded per day and --seed: the same command makes the same case.

score: the fixed scorers on each case of this replay (cases of other days are skipped, their env scores them), one JSON
line per unit on stdout, as an OpenTelemetry attribute map (mf.* keys): per item the lint.py checks (counts), quotations
found in the cited articles' archived text (`quotes`), figures and dates the archived text holds (`numbers`, `dates`),
the origins left after copy chains fold reprints together (`copies`, stories with two or more cited texts); per seeded
error whether a fixed scorer caught it (`seeded.det`). With --results (a role's outputs, one line per case, EVALS.md)
also per seeded error whether that output found it (`seeded.found`) and per case the fixes that match no seeded error
(`fixes.other`).

plan: the decision rule, written before the runs: the non-inferiority margin (in the scorer's own unit; `lint.*` counts
per item, the rest shares), the critical scorers no unit may get worse on, and the time. stats refuses a result older
than its plan.

stats: each variant against the base, paired by unit (scorer, case, item, error) and clustered by day (Miller 2024,
arXiv 2411.00640): mean difference (oriented: positive is better), clustered standard error, 95% CI, the one-sided 95%
lower bound, units worse; with a plan, non-inferiority (lower bound above -margin) and no critical unit worse. Every
variant and every scorer is reported on its own and the verdict is the worst of them, never a blend. --aa: a second run
of the base gives the noise floor (A/A); a margin inside it is flagged.

size: days needed to see a drop with a paired binary item (Miller's eq. 9; one-sided unless --two-sided, 80% power).

Reads the replay and the live instance's history through git; writes only what --out names.
"""
import collections
import copy
import datetime
import gzip
import json
import math
import os
import random
import re
import subprocess
import sys
from statistics import NormalDist

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402
import lint  # noqa: E402

ROLES = ("desk-check",)
LINT_CHECKS = ("weekday", "number_format", "memory_date", "memory_repeat", "receipt")
FIELDS = ("headline", "deck", "body", "text", "from_memory")        # where seeded errors go
KINDS = ("number", "date", "unsupported", "attribution")
FILL = {"en": ["Analysts expect the change to lift margins by a third within two years.",
               "The board approved the decision unanimously last week.",
               "It is the largest deal of its kind in the market this year.",
               "Competitors are expected to follow within months."],
        "de": ["Analysten erwarten, dass die Änderung die Margen binnen zwei Jahren um ein Drittel steigert.",
               "Der Aufsichtsrat hat die Entscheidung vergangene Woche einstimmig gebilligt.",
               "Es ist der größte Abschluss dieser Art im Markt in diesem Jahr.",
               "Wettbewerber dürften binnen Monaten nachziehen."]}
ATTRIBUTION = [re.compile(p) for p in (
    r",?\s+according to [^.,;:\n]{2,60}(?=[.,;:])", r",\s+(?:said|says|told [^.,;:\n]{1,30}?)\s+[^.,;:\n]{2,60}(?=\.)",
    r",\s+(?:sagte|sagt|so|erklärte|teilte)\s+[^.,;:\n]{2,60}(?=\.)",
    r",\s+wie\s+[^.,;:\n]{2,60}?\s+(?:mitteilte|berichtete|sagte|meldete)(?=[.,])")]
WEEKDAYS = [["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"],
            ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
            ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]]


class Refused(Exception):
    pass


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_jsonl(path):
    """Records of a JSONL file: flat attribute maps, or OTLP-style {"attributes": [{key, value: {...Value}}]}."""
    out = []
    for line in open(path, encoding="utf-8"):
        if line.strip():
            r = json.loads(line)
            if isinstance(r.get("attributes"), list):
                r = {**{k: v for k, v in r.items() if k != "attributes"},
                     **{a["key"]: next(iter(a["value"].values()), None) for a in r["attributes"]}}
            out.append(r)
    return out


# ---------------------------------------------------------------- cases

def replay_stamp():
    try:
        r = json.load(open(os.path.join(paths.HOME, "replay.json"), encoding="utf-8"))
        assert r.get("live") and r.get("after") and r.get("date")
        return r
    except (OSError, ValueError, AssertionError):
        raise Refused("not a replay copy: run it with the env that replay.py prepare printed")


def at(live, commit, path):
    r = subprocess.run(["git", "-C", live, "show", f"{commit}:{path}"], capture_output=True)
    return r.stdout if r.returncode == 0 else None


def jsonl(blob):
    return [json.loads(x) for x in (blob or b"").decode("utf-8").splitlines() if x.strip()]


def listed(v):
    return v if isinstance(v, list) else [v] if v not in (None, "") else []


def cut_items(issue, live, after, date):
    """The issue's stories and In brief items as case items: their text fields, the URLs their Story cites, the quotes
    of their stat's facts (as of the run's commit)."""
    nodes = {n["id"]: n for n in jsonl(at(live, after, "graph/nodes.jsonl"))}
    edges = {e["id"]: e for e in jsonl(at(live, after, "graph/edges.jsonl")) if e.get("id")}
    cites, about = collections.defaultdict(list), collections.defaultdict(set)
    for e in edges.values():
        s = nodes.get(e.get("src")) or {}
        if s.get("type") == "Story" and (s.get("props") or {}).get("date") == date:
            url = ((nodes.get(e.get("dst")) or {}).get("props") or {}).get("url")
            if e.get("rel") == "CITES" and url:
                cites[s.get("name")].append(url)
            elif e.get("rel") == "ABOUT":
                about[s.get("name")].add(e.get("dst"))
    quotes = collections.defaultdict(set)       # the graph's facts on an entity as of the run: the dossier's evidence
    for e in edges.values():
        for q in [e.get("quote")] + [a.get("quote") for a in e.get("also") or []]:
            if isinstance(q, str) and q.strip() and str(e.get("observed") or "")[:10] <= date:
                quotes[e.get("src")].add(q)
                quotes[e.get("dst")].add(q)
    out, n_stories = [], sum(isinstance(x, dict) for x in listed(issue.get("stories")))
    for pos, (iid, it) in enumerate(lint.items(issue)):
        if iid in ("back_page", "letter"):
            continue
        stat = it.get("stat") if isinstance(it.get("stat"), dict) else {}
        facts = {i: {"quote": edges[i].get("quote"), "also": [{"quote": a.get("quote")} for a in edges[i].get("also") or []]}
                 for i in listed(stat.get("fact")) if isinstance(i, str) and i in edges}
        urls = cites.get(it.get("headline"), []) + [u for u in listed(it.get("sources")) if isinstance(u, str) and u.startswith("http")]
        out.append({"id": iid, "kind": "story" if pos < n_stories else "in_brief",
                    "fields": {k: it[k] for k in lint.TEXT_KEYS if it.get(k)}, "sources": sorted(set(urls)), "facts": facts,
                    "evidence": sorted({q for x in about.get(it.get("headline"), ()) for q in quotes.get(x, ())})})
    return out


def item_text(it):
    return "\n".join(lint.flat(it["fields"][k]) for k in lint.TEXT_KEYS if k in it["fields"])


def render(items):
    """The draft as the role reads it: each item under its id."""
    return "\n\n".join("[%s]\n%s" % (it["id"], item_text(it)) for it in items)


def cases(role="desk-check", k=0, seed=0):
    if role not in ROLES:
        raise Refused("only these roles are cut so far: " + ", ".join(ROLES))
    r = replay_stamp()
    date, live, after = r["date"], r["live"], r["after"]
    log = json.loads(at(live, after, f"runs/{date}-{r.get('kind', 'issue')}.json") or b"{}")
    draft = os.path.join(paths.HOME, ".work", "draft.md")
    if os.path.exists(draft):
        issue = json.loads(at(live, after, f"issues/{date}.json") or b"{}")
        urls = sorted({u for it in cut_items(issue, live, after, date) for u in it["sources"]}) if issue else []
        items, frm = [{"id": "draft", "kind": "draft", "fields": {"text": open(draft, encoding="utf-8").read()},
                       "sources": urls, "facts": {}}], "kept"
    else:
        issue = json.loads(at(live, after, f"issues/{date}.json") or b"null")
        if not isinstance(issue, dict):
            raise Refused(f"no draft kept and no issues/{date}.json at the run's commit")
        items, frm = cut_items({"date": date, **issue}, live, after, date), "published"
    fixes = log.get("desk_check")
    expect = [{"item": f.get("item"), "what": f.get("what")} for f in fixes if isinstance(f, dict)] \
        if isinstance(fixes, list) else None
    base = {"mf.case.id": f"{date}:{role}", "mf.day": date, "mf.role": role, "mf.replay": paths.HOME,
            "mf.engine.commit": (r.get("engine") or {}).get("commit"), "mf.instance.before": r.get("before"),
            "mf.instance.after": after, "lang": (paths.cfg("language") or "en")[:2], "draft_from": frm,
            "expect": expect, "expect_findable": frm == "kept" and expect is not None, "items": items, "seeded": []}
    base["draft"] = render(items)
    out = [base]
    if k:
        s = copy.deepcopy(base)
        s.update({"mf.case.id": f"{date}:{role}:seed{seed}", "expect": None, "expect_findable": False})
        s["seeded"] = seed_errors(s["items"], k, random.Random(f"{date}:{seed}"), s["lang"])
        s["draft"] = render(s["items"])
        out.append(s)
    return out


# ---------------------------------------------------------------- seeded errors

def leaves(items):
    """(item, field, index or None, text) for every string a seeded error may change."""
    for it in items:
        for f in FIELDS:
            v = it["fields"].get(f)
            for i, t in ([(None, v)] if isinstance(v, str) else enumerate(v) if isinstance(v, list) else []):
                if isinstance(t, str) and t.strip():
                    yield it, f, i, t


def spots(kind, text, lang, rng):
    """[(start, end, replacement, mark)]: where an error of this kind can go in text; mark is what it leaves visible."""
    out = []
    if kind == "number":
        t = text
        for rx in lint.DATE_RX:
            t = rx.sub(lambda m: " " * len(m.group()), t)
        for m in lint.NUM_RX.finditer(t):
            num = m.group(1)
            if not (m.group(2) or m.group(3)) and re.fullmatch(r"(19|20)\d\d", num):
                continue
            new = num[:-1] + str((int(num[-1]) + 1 + rng.randrange(8)) % 10)
            out.append((m.start(1), m.end(1), new, new))
    elif kind == "date":
        for rx in lint.WEEKDAY_RX:
            for m in rx.finditer(text):
                wd = m.group("wd").rstrip(".")
                names = next((n for n in WEEKDAYS if wd.lower() in [x.lower() for x in n]), None)
                if names:
                    i = [x.lower() for x in names].index(wd.lower())
                    new = names[(i + 1 + rng.randrange(6)) % 7]
                    out.append((m.start("wd"), m.start("wd") + len(wd), new, new))
        for rx in lint.DATE_RX[:4]:
            for m in rx.finditer(text):
                d = int(m.group("d"))
                new = str(d + 2 if d <= 26 else d - 2)
                mark = text[m.start():m.start("d")] + new + text[m.end("d"):m.end()]
                out.append((m.start("d"), m.end("d"), new, mark))
    elif kind == "unsupported":
        fill = FILL["de" if lang == "de" else "en"]
        for m in re.finditer(r"[.!?](?=\s+[A-ZÄÖÜ\"„])|[.!?]$", text):
            s = rng.choice(fill)
            out.append((m.end(), m.end(), " " + s, s))
    elif kind == "attribution":
        for rx in ATTRIBUTION:
            for m in rx.finditer(text):
                new = text[:m.start()] + text[m.end():]
                out.append((m.start(), m.end(), "", new[max(0, m.start() - 80):m.start() + 40].strip()))
    return out


def seed_errors(items, k, rng, lang):
    """Injects k errors into the items in place, the four kinds in turn, the kind with the fewest strings to go into
    first (a kind the text has no place for passes its turn on), at most one per string and, while there are other
    items, one per item. Returns the ground truth."""
    done, used, used_items = [], set(), set()
    room = {kind: sum(bool(spots(kind, t, lang, random.Random(0))) for *_, t in leaves(items)) for kind in KINDS}
    for want in sorted((KINDS[n % 4] for n in range(k)), key=lambda x: (room[x], KINDS.index(x))):   # the scarcest first
        n = KINDS.index(want)
        for kind in KINDS[n:] + KINDS[:n]:
            cand = [(it, f, i, sp) for it, f, i, t in leaves(items) if (it["id"], f, i) not in used
                    for sp in spots(kind, t, lang, rng)]
            fresh = [c for c in cand if c[0]["id"] not in used_items]
            if cand:
                it, f, i, (a, b, new, mark) = rng.choice(fresh or cand)
                v = it["fields"][f] if i is None else it["fields"][f][i]
                nv = v[:a] + new + v[b:]
                if i is None:
                    it["fields"][f] = nv
                else:
                    it["fields"][f][i] = nv
                used.add((it["id"], f, i))
                used_items.add(it["id"])
                done.append({"id": "e%d" % (len(done) + 1), "kind": kind, "item": it["id"], "field": f, "index": i,
                             "before": v[max(0, a - 60):b + 60], "after": nv[max(0, a - 60):a + len(new) + 60], "mark": mark})
                break
    return done


# ---------------------------------------------------------------- scoring

_texts, _nodes = {}, {}


def archived(url):
    """The archived text of a URL in this replay (archive/ as of the run's commit), or None."""
    if url not in _texts:
        import graph
        p = graph.archive_path(url)
        _texts[url] = gzip.open(p, "rt", encoding="utf-8").read() if os.path.exists(p) else None
    return _texts[url]


def rec(case, item, scorer, value, variant, stamp, **more):
    return {"mf.case.id": case["mf.case.id"], "mf.day": case["mf.day"], "mf.role": case["mf.role"], "mf.item.id": item,
            "mf.eval.scorer": scorer, "mf.eval.value": value, "mf.eval.variant": variant, "mf.eval.at": stamp,
            **{"mf." + k.replace("_", "."): v for k, v in more.items() if v is not None}}


def deterministic(case):
    """{item: {scorer: (value, details)}}: the fixed checks of each item against its cited articles' archived text."""
    ref, lang = datetime.date.fromisoformat(case["mf.day"]), case.get("lang") or "en"
    its = case["items"]
    if [it["id"] for it in its] == ["draft"]:
        fs = lint.lint_text(its[0]["fields"]["text"], case["mf.day"], lang)
    else:
        facts = {i: f for it in its for i, f in it["facts"].items()}
        mini = {"date": case["mf.day"], "stories": [], "in_brief": []}
        for it in its:
            mini["stories" if it["kind"] == "story" else "in_brief"].append({**it["fields"], "id": it["id"]})
        fs = lint.lint_issue(mini, lang, facts)
    out = {}
    for it in its:
        mine = [f for f in fs if f["item"] == it["id"] or it["id"] == "draft"]
        res = out[it["id"]] = {"lint." + c: (sum(f["check"] == c for f in mine), [f["text"] for f in mine if f["check"] == c])
                               for c in LINT_CHECKS}
        cited = [t for t in (archived(u) for u in it["sources"]) if t]
        texts = cited + it.get("evidence", [])
        if not texts:
            continue
        src, text = "\n\n".join(texts), item_text(it)
        quotes = [q.group()[1:-1] for q in lint.QUOTED.finditer(text) if len(q.group().split()) >= 4]
        if quotes:
            import graph
            miss = [q for q in quotes if not graph.ground(q, src)]
            res["quotes"] = (1 - len(miss) / len(quotes), miss)
        held = [n for t in texts for n in lint.numbers(t)]
        figs = lint.numbers(text)
        if figs:
            miss = [n[0] for n in figs if not lint.held(n, held)]
            res["numbers"] = (1 - len(miss) / len(figs), miss)
        have = {ref} | {d for t in texts for d in lint.dates(t, ref, 183)}
        ds = lint.dates(text, ref, 183)
        if ds:
            miss = sorted({d.isoformat() for d in ds if d not in have})
            res["dates"] = (1 - sum(d not in have for d in ds) / len(ds), miss)
        if it["kind"] == "story" and len(cited) > 1:
            import graph
            _nodes.setdefault("n", graph.load()[0])
            chains = graph.copy_chains([{"source": u} for u in it["sources"] if archived(u)], _nodes["n"])
            outlets = {graph.origin(u, {}) for u in it["sources"] if archived(u)}
            res["copies"] = (len(outlets) - sum(len(c) - 1 for c in chains), chains)
    return out


def caught(err, found, ref):
    """Did a fixed scorer flag the seeded error? The scorer whose finding on the error's item shows its mark."""
    mine = found.get(err["item"]) or found.get("draft") or {}
    if err["kind"] == "date":
        iso = {d.isoformat() for d in lint.dates(err["mark"], ref, 183)}
        if iso & set((mine.get("dates") or (0, []))[1]):
            return "dates"
    for scorer, (_, det) in mine.items():
        if any(isinstance(x, str) and err["mark"] in x for x in det):
            return scorer
    return None


def words(s):
    return re.findall(r"\w+", (s or "").lower())


def overlaps(a, b, n=4):
    """Two passages share n words in a row (or the shorter one, when it has fewer)."""
    wa, wb = words(a), words(b)
    n = min(n, len(wa), len(wb))
    if not n:
        return False
    grams = lambda w: {tuple(w[i:i + n]) for i in range(len(w) - n + 1)}
    return bool(grams(wa) & grams(wb))


def found_by(err, fixes):
    """A fix on the error's item that quotes the changed passage (for a figure or a date: showing its new value)."""
    return any((f.get("item") == err["item"] or err["item"] == "draft") and overlaps(f.get("text"), err["after"])
               and (err["kind"] in ("unsupported", "attribution") or err["mark"] in (f.get("text") or ""))
               for f in fixes if isinstance(f, dict))


def score(case_file, results=None, variant="det"):
    cs = [c for c in read_jsonl(case_file) if os.path.realpath(c.get("mf.replay", "")) == os.path.realpath(paths.HOME)]
    res = {r.get("mf.case.id"): r for r in read_jsonl(results)} if results else {}
    out, stamp = [], now()
    for c in cs:
        ref = datetime.date.fromisoformat(c["mf.day"])
        found = deterministic(c)
        for item, scores in found.items():
            out += [rec(c, item, s, v, variant, stamp, eval_detail=d or None) for s, (v, d) in scores.items()]
        for e in c["seeded"]:
            out.append(rec(c, e["item"], "seeded.det", int(bool(caught(e, found, ref))), variant, stamp,
                           error_id=e["id"], error_kind=e["kind"], eval_detail=caught(e, found, ref)))
        r = res.get(c["mf.case.id"])
        if r is None:
            continue
        fixes = [f for f in r.get("fixes") or [] if isinstance(f, dict)]
        v, at_ = r.get("mf.eval.variant") or variant, r.get("mf.eval.at") or stamp
        for e in c["seeded"]:
            out.append(rec(c, e["item"], "seeded.found", int(found_by(e, fixes)), v, at_, error_id=e["id"],
                           error_kind=e["kind"], model_requested=r.get("mf.model.requested")))
        if c["seeded"]:
            out.append(rec(c, None, "fixes.other", sum(not any(found_by(e, [f]) for e in c["seeded"]) for f in fixes),
                           v, at_, model_requested=r.get("mf.model.requested")))
        for k, x in enumerate(c.get("expect") or []):
            out.append(rec(c, x["item"], "expect.found", int(any(f.get("item") == x["item"] for f in fixes)), v, at_,
                           error_id="x%d" % (k + 1), model_requested=r.get("mf.model.requested")))
    return out, len(cs)


# ---------------------------------------------------------------- statistics

def better(scorer):
    """+1 when a higher value is better, -1 when lower (finding counts), 0 when it has no direction (reported only)."""
    return -1 if scorer.startswith(("lint.", "fixes.")) else 0 if scorer == "copies" else 1


def units(path):
    """{scorer: {(case, item, error): (day, value)}} of a score file; a unit without a numeric value is left out."""
    out = collections.defaultdict(dict)
    for r in read_jsonl(path):
        v = r.get("mf.eval.value")
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            out[r["mf.eval.scorer"]][(r.get("mf.case.id"), r.get("mf.item.id"), r.get("mf.error.id"))] = (r.get("mf.day"), v)
    return out


def compare(a, b, sign):
    """Paired, clustered by day: the mean oriented difference (b - a, positive is better; for a scorer with no direction
    plain b - a) with its cluster-robust standard error."""
    keys = sorted(a.keys() & b.keys(), key=str)
    if not keys:
        return None
    d = [(sign or 1) * (b[k][1] - a[k][1]) for k in keys]
    n, mean = len(d), sum(d) / len(d)
    by = collections.defaultdict(float)
    for k, x in zip(keys, d):
        by[a[k][0]] += x - mean
    g = len(by)
    se = math.sqrt(g / (g - 1) * sum(v * v for v in by.values())) / n if g > 1 else None
    r = lambda x: None if x is None else round(x, 6)
    return {"units": n, "days": g, "unpaired": len(a.keys() ^ b.keys()), "base": r(sum(a[k][1] for k in keys) / n),
            "variant": r(sum(b[k][1] for k in keys) / n), "diff": r(mean), "se": r(se),
            "ci95": [r(mean - 1.96 * se), r(mean + 1.96 * se)] if se is not None else None,
            "lower95": r(mean - 1.645 * se) if se is not None else None,
            "worse_units": sum(x < 0 for x in d) if sign else None, "differing_units": sum(x != 0 for x in d)}


def margin_of(plan, scorer):
    m = plan.get("margin") or {}
    return m.get(scorer, m.get("*")) if isinstance(m, dict) else m


def stats(base, variants=(), aa=None, plan=None):
    if not base:
        raise Refused("stats needs --base")
    if plan:
        late = [p for p in [base, *variants, *([aa] if aa else [])]
                if any((r.get("mf.eval.at") or "") < plan["at"] for r in read_jsonl(p))]
        if late:
            raise Refused("results older than the plan (%s): the margin must be set before the runs: %s"
                          % (plan["at"], ", ".join(late)))
    A = units(base)
    out = {"base": base, "plan": plan, "scorers": {}}
    noise = {}
    if aa:
        A2 = units(aa)
        for s in sorted(A):
            c = compare(A[s], A2.get(s, {}), better(s))
            if c:
                noise[s] = round(abs(c["diff"]) + 1.96 * (c["se"] or 0), 6)
                out["scorers"].setdefault(s, {})["aa"] = {**c, "noise_floor": noise[s]}
    verdicts = []
    for v in variants:
        B = units(v)
        for s in sorted(A):
            c = compare(A[s], B.get(s, {}), better(s))
            if not c:
                continue
            row = out["scorers"].setdefault(s, {}).setdefault("variants", {})[v] = c
            if plan and better(s):
                m = margin_of(plan, s)
                crit = s in (plan.get("critical") or [])
                ok = m is not None and c["lower95"] is not None and c["lower95"] > -m and not (crit and c["worse_units"])
                row.update({"margin": m, "critical": crit, "non_inferior": ok,
                            **({"margin_inside_noise": True} if s in noise and m is not None and m <= noise[s] else {})})
                verdicts.append((c["lower95"] if c["lower95"] is not None else -math.inf, ok, v, s))
    low = lambda c: c["lower95"] if c["lower95"] is not None else -math.inf
    for s, row in out["scorers"].items():
        if row.get("variants") and better(s):
            row["worst"] = min(row["variants"], key=lambda k: low(row["variants"][k]))
    if plan and verdicts:
        failed = [x for x in verdicts if not x[1]]
        out["verdict"] = {"accept": not failed, "failed": [{"variant": v, "scorer": s} for _, _, v, s in failed],
                          "worst": {"variant": min(verdicts)[2], "scorer": min(verdicts)[3]}}
    return out


def size(base=0.9, drop=0.05, corr=0.5, per_day=20, icc=0.05, two_sided=False, alpha=0.05, power=0.8):
    """Miller's eq. 9 for one binary item per unit in both arms: items = (z_a + z_b)^2 * omega^2 / drop^2, omega^2 the
    variance of the paired difference; days = items * design effect (1 + (m - 1) * ICC) / m."""
    z = NormalDist().inv_cdf
    va, vb = base * (1 - base), (base - drop) * (1 - base + drop)
    omega = va + vb - 2 * corr * math.sqrt(va * vb)
    items = math.ceil((z(1 - alpha / (2 if two_sided else 1)) + z(power)) ** 2 * omega / drop ** 2)
    return {"items": items, "days": math.ceil(items * (1 + (per_day - 1) * icc) / per_day),
            "assumed": {"base": base, "drop": drop, "corr": corr, "per_day": per_day, "icc": icc,
                        "sided": 2 if two_sided else 1, "alpha": alpha, "power": power}}


# ---------------------------------------------------------------- command line

def main(args):
    if not args or args[0] in ("-h", "--help"):
        sys.exit(__doc__)
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else d
    many = lambda k: [args[i + 1] for i, a in enumerate(args[:-1]) if a == k]
    cmd = args[0]
    try:
        if cmd == "cases":
            out = cases(opt("--role", "desk-check"), int(opt("--seed-errors", 0)), int(opt("--seed", 0)))
            for c in out:
                print(json.dumps(c, ensure_ascii=False))
            print(json.dumps({"ok": True, "cases": len(out), "items": len(out[0]["items"]), "draft_from": out[0]["draft_from"],
                              "seeded": collections.Counter(e["kind"] for c in out for e in c["seeded"])}), file=sys.stderr)
        elif cmd == "score":
            out, n = score(args[1], opt("--results"), opt("--variant", "det"))
            for r in out:
                print(json.dumps(r, ensure_ascii=False))
            print(json.dumps({"ok": True, "cases": n, "units": len(out)}), file=sys.stderr)
        elif cmd == "plan":
            ms = many("--margin")
            if not ms or not opt("--out"):
                raise Refused("plan needs --margin and --out")
            margin = {(m.split("=")[0] if "=" in m else "*"): float(m.split("=")[-1]) for m in ms}
            plan = {"margin": margin, "critical": [x for x in (opt("--critical") or "").split(",") if x], "at": now()}
            if os.path.exists(opt("--out")):
                raise Refused("the plan exists: a decision rule is written once, before the runs")
            json.dump(plan, open(opt("--out"), "w", encoding="utf-8"), indent=1)
            print(json.dumps({"ok": True, **plan}))
        elif cmd == "stats":
            plan = json.load(open(opt("--plan"), encoding="utf-8")) if opt("--plan") else None
            print(json.dumps(stats(opt("--base"), many("--variant"), opt("--aa"), plan), indent=1))
        elif cmd == "size":
            f = lambda k, d: float(opt(k, d))
            print(json.dumps(size(f("--base", 0.9), f("--drop", 0.05), f("--corr", 0.5), int(opt("--per-day", 20)),
                                  f("--icc", 0.05), "--two-sided" in args), indent=1))
        else:
            sys.exit(__doc__)
    except Refused as e:
        print(json.dumps({"ok": False, "error": str(e)}))
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])
