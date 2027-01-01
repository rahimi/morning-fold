#!/usr/bin/env python3
"""The drift tripwire and the dreaming run's weekly evaluation, from the run manifests usage.py wrote (runs/*.json).

    python3 tools/drift.py check [--since YYYY-MM-DD]
    python3 tools/drift.py week --date YYYY-MM-DD [--into runs/<date>-dreaming.json]

check: per run kind and role, one chart per feature: tokens in and out per agent (log), the share of each tool the role
mostly calls, quote refusals (reporter), fixes and objections per printed item (desk check, rival read), compactions,
tool errors and alarms (run); counts as log(1 + n). Each chart is a one-sided CUSUM in both directions on values
standardised by a baseline of 20 runs (k = 1 sd, alarm above h = 6 sd; reset after an alarm): about 4% false alarms per
100 runs at a 20-run baseline, a 2 sd shift caught in about 6 runs (EWMA or 3-sigma limits on 20 runs: 40-46%).
The baseline is the first 20 runs on the same served models (the role's; the editor's for the run's own features): a
model change starts a new baseline, and until it has 20 runs the charts go on against the old one. Engine, harness and
the editor's prompt change far too often to restart on (an engine release every few days): their changes are
reported (`changes`) and named on every alarm within the 7 runs after one (`attributed`, with `changed`); such an
alarm starts a new baseline from that run (the release's runs are the new normal once 20 are in), and an alarm
with neither is "input" (the news, or a model that changed silently). A sub-agent's prompt holds its batch, so its hash
changes every run and is no dimension. A count (refusals, fixes, objections, compactions, errors, alarms) is charted
only when its baseline holds at least 10 events: rarer ones would false-alarm far above 4%. `persisted`: the next run
still lay beyond k on the same side (the relay sends only those).

week: the dreaming run's evaluation of the 7 days up to --date (its own run log excepted), as one compact block:
the issue runs' cost per role (a price-weighted token sum: input 1, cache write 1.25, cache read 0.1, output 5) against
the issue runs of the 4 weeks before, compactions, alarms, articles that addressed the AI (the run logs' `addressed_to_ai`), failed manifests, the
drift check (only with reader.md's run_telemetry: full), the reader's labels (data/labels.jsonl, after evals.py labels)
and the calibration questions asked and answered in 28 days. `letter` lists what the reader should act on (a cost jump
with its cause, a canary, an article that addressed the AI, a tier suggestion from an evaluation in
data/tier_suggestion.json, calibration questions nobody answers); `relay` the content-free notes for the engine (a
failed transcript adapter, drift that starts with an engine release and persisted; a role the run's instructions don't name is "other"). Both empty: nothing to say. --into puts the block
into that run log as "evaluation" (a missing run log is not created).

Reads local files only and sends nothing. Prints JSON.
"""
import collections
import datetime
import glob
import json
import math
import os
import re
import statistics
import sys

import paths

K, H, BASELINE = 1.0, 6.0, 20
WINDOW = 7              # runs after an engine, harness or prompt change whose alarms are attributed to it
MIN_EVENTS = 10         # a count feature is charted only when its baseline runs hold this many events
COUNTS = ("refusals", "fixes_per_item", "objections_per_item", "compactions", "tool_errors", "alarms")
ROLES = ("editor", "reporter", "desk-check", "rival-read", "run")     # the instructions' roles; any other is "other" outside
FLOOR = {"tokens_in": 0.05, "tokens_out": 0.05, "refusals": 0.25, "compactions": 0.25, "tool_errors": 0.25,
         "alarms": 0.25}        # the smallest sd a chart assumes (a constant baseline would make any change infinite)
PRICE = {"input": 1, "cache_write": 1.25, "cache_read": 0.1, "output": 5}      # relative to an input token
JUMP = 1.5              # the week's cost per run against the four weeks before
LOG = re.compile(r"(\d{4}-\d\d-\d\d)-([a-z-]+)\.json")


def logs():
    """[(date, kind, run log)] of runs/, oldest first."""
    out = []
    for p in glob.glob(os.path.join(paths.HOME, "runs", "*.json")):
        m = LOG.fullmatch(os.path.basename(p))
        try:
            d = json.load(open(p, encoding="utf-8")) if m else None
        except (OSError, ValueError):
            d = None
        if isinstance(d, dict):
            out.append((m.group(1), m.group(2), d))
    return sorted(out, key=lambda x: (x[0], x[1]))


def ok(log):
    m = log.get("manifest")
    return m if isinstance(m, dict) and m.get("ok") else None


def dims(m, role):
    roles = m.get("roles") or {}
    return {"engine": (m.get("engine") or {}).get("version"), "harness": (m.get("harness") or {}).get("version"),
            "prompt": ((roles.get("editor") or {}).get("prompt_sha256") or [None])[0],
            "model": ",".join((roles.get("editor" if role == "run" else role) or {}).get("served") or []) or None}


def features(m):
    """{role: {feature: value}} of one manifest."""
    out, lg = collections.defaultdict(dict), lambda n: math.log1p(max(n, 0))
    for r, v in (m.get("roles") or {}).items():
        n, t = max(v.get("agents") or 1, 1), v.get("tokens") or {}
        if isinstance(t.get("input"), int):
            out[r]["tokens_in"] = lg(sum(t.get(k) or 0 for k in ("input", "cache_read", "cache_write")) / n)
        if isinstance(t.get("output"), int):
            out[r]["tokens_out"] = lg(t["output"] / n)
        tools = v.get("tools") if isinstance(v.get("tools"), dict) else {}
        total = sum(c for c in tools.values() if isinstance(c, int))
        out[r].update({"tool:" + k: c / total for k, c in tools.items() if total and isinstance(c, int)})
    items = m.get("items") if isinstance(m.get("items"), dict) else {}
    printed = [p for p in items.get("printed") or [] if isinstance(p, dict)]
    for role, key, name in (("desk-check", "desk_check", "fixes_per_item"), ("rival-read", "rival_read", "objections_per_item")):
        if printed and role in out:
            n = sum(p.get(key) or 0 for p in printed if isinstance(p.get(key), int))
            out[role].update({name: n / len(printed), "n:" + name: n})
    count = lambda role, name, n: out[role].update({name: lg(n), "n:" + name: n})
    if isinstance(items.get("refusals"), list) and "reporter" in out:
        count("reporter", "refusals", len(items["refusals"]))
    f = m.get("failures") or {}
    count("run", "compactions", (m.get("compactions") or {}).get("count") or 0)
    count("run", "tool_errors", sum(v for v in (f.get("tool_errors") or {}).values() if isinstance(v, int)))
    count("run", "alarms", len(m.get("alarms") or []))
    return out


def value(f, name):
    if name in f:
        return f[name]
    return 0.0 if name.startswith("tool:") and any(k.startswith("tool:") for k in f) else None     # that tool not called


def baseline(seg):
    """{feature: (mean, sd)} of a segment's runs: features most of them have; of the tools, those with a share of 10%+;
    of the counts, those with MIN_EVENTS events."""
    stats = {}
    for name in sorted({k for _, f in seg for k in f if not k.startswith("n:")}):
        xs = [x for _, f in seg if (x := value(f, name)) is not None]
        if len(xs) * 2 < len(seg) or len(xs) < 2 or name.startswith("tool:") and statistics.fmean(xs) < 0.1 \
                or name in COUNTS and sum(f.get("n:" + name) or 0 for _, f in seg) < MIN_EVENTS:
            continue
        mu, sd = statistics.fmean(xs), max(statistics.stdev(xs), FLOOR.get(name, 0.05))
        if name in COUNTS:        # at least the spread a Poisson count of that mean has (20 runs underestimate it)
            n = statistics.fmean(f.get("n:" + name) or 0 for _, f in seg)
            sd = max(sd, mu / math.sqrt(n) if name.endswith("_per_item") else math.sqrt(n) / (1 + n))
        stats[name] = (mu, sd)
    return stats


class Cusum:
    """One-sided CUSUM both ways on standardised values; an alarm resets its side."""

    def __init__(self, mean, sd):
        self.mean, self.sd, self.hi, self.lo, self.z = mean, sd, 0.0, 0.0, 0.0

    def step(self, x):
        z = self.z = (x - self.mean) / self.sd
        self.hi, self.lo = max(0.0, self.hi + z - K), max(0.0, self.lo - z - K)
        for side, s in (("up", self.hi), ("down", self.lo)):
            if s > H:
                setattr(self, "hi" if side == "up" else "lo", 0.0)
                return side, s
        return None


def check(runs, since=None):
    """runs: [(date, kind, run log)], oldest first."""
    streams = collections.defaultdict(list)
    for date, kind, log in runs:
        if (m := ok(log)):
            for role, f in features(m).items():
                streams[(kind, role)].append((date, dims(m, role), f))
    alarms, changes, warming, charts = [], [], [], 0
    for (kind, role), rows in sorted(streams.items()):
        ref, model, prev, seg, cs, recent, waiting = None, None, None, [], {}, {}, {}
        for i, (date, d, f) in enumerate(rows):
            if prev is not None and prev != d:
                diff = {k: [prev[k], d[k]] for k in d if prev[k] != d[k]}
                changes.append({"date": date, "kind": kind, "role": role, "dims": diff})
                recent.update({k: (v, i) for k, v in diff.items() if k != "model"})
            prev = d
            if d["model"] != model or not seg:
                model, seg, cs = d["model"], [], {}       # a new baseline; the old one charts until it is complete
            seg.append((date, f))
            if ref:
                why = {k: v for k, (v, at) in recent.items() if i - at < WINDOW}
                if ref["model"] != d["model"]:
                    why["model"] = [ref["model"], d["model"]]
                restart = False
                for name, (mu, sd) in ref["stats"].items():
                    x = value(f, name)
                    if x is None:
                        continue
                    c = cs.setdefault(name, Cusum(mu, sd))
                    hit = c.step(x)
                    if name in waiting:          # the alarm of the run before: did this run stay out on its side?
                        a = waiting.pop(name)
                        a["persisted"] = c.z > K if a["direction"] == "up" else c.z < -K
                    if hit:
                        a = {"date": date, "kind": kind, "role": role, "feature": name, "direction": hit[0],
                             "cusum": round(hit[1], 2), "attributed": sorted(why) or "input",
                             **({"changed": why} if why else {}), "persisted": None,
                             "baseline": {"from": ref["from"], "to": ref["to"], "runs": BASELINE}}
                        alarms.append(a)
                        waiting[name] = a
                        restart = restart or bool(set(why) - {"model"})
                if restart:          # a release that moved a chart: its runs are the new normal, counted from here
                    seg = [(date, f)]
            if len(seg) == BASELINE:
                ref, cs = {"model": model, "stats": baseline(seg), "from": seg[0][0], "to": seg[-1][0]}, {}
        if len(seg) < BASELINE:
            warming.append({"kind": kind, "role": role, "runs": len(seg), "of": BASELINE, "charting": bool(ref)})
        charts += len(ref["stats"]) if ref else 0
    keep = lambda xs: [x for x in xs if not since or x["date"] >= since]
    return {"ok": True, "runs": len(runs), "manifests": sum(bool(ok(x[2])) for x in runs), "charts": charts,
            "alarms": keep(alarms), "changes": keep(changes), "warming": warming}


# ---------------------------------------------------------------- the week

def cost(tokens):
    return sum(PRICE[k] * (tokens.get(k) or 0) for k in PRICE)


def day(s, delta=0):
    return (datetime.date.fromisoformat(s) + datetime.timedelta(days=delta)).isoformat()


def per_run(ms):
    """{role: mean price-weighted tokens per run} and the runs' mean, over manifests."""
    roles = collections.defaultdict(float)
    for m in ms:
        for r, v in (m.get("roles") or {}).items():
            roles[r] += cost(v.get("tokens") or {}) / len(ms)
    return dict(roles), statistics.fmean(cost(m.get("tokens") or {}) for m in ms) if ms else None


def adapter(reason):
    """A failed manifest's reason as a category: its text can hold a path, so it never leaves as written."""
    r = str(reason or "")
    return next((c for c in ("unknown transcript format", "no model calls", "no transcript") if c in r), "other")


def calibration(date):
    """Calibration questions the issues of the last 28 days asked, and the labels that answered them."""
    since = day(date, -28)
    asked = 0
    for p in glob.glob(os.path.join(paths.HOME, "issues", "*.json")):
        if since < os.path.basename(p)[:10] <= date:
            try:
                qs = (json.load(open(p, encoding="utf-8")).get("letter") or {}).get("questions") or []
            except (OSError, ValueError, AttributeError):
                continue
            asked += sum(isinstance(q, dict) and str(q.get("qid", "")).startswith("calib-") for q in qs)
    lab = os.path.join(paths.HOME, "data", "labels.jsonl")
    rows = [json.loads(x) for x in open(lab, encoding="utf-8") if x.strip()] if os.path.exists(lab) else []
    answered = sum(r.get("kind") == "calibration" and since < str(r.get("mf.day")) <= date for r in rows)
    verdicts = collections.Counter(r["correct"] for r in rows if r.get("correct") in ("ok", "wrong") and r.get("mf.item.id"))
    return {"asked": asked, "answered": answered}, {"labels": len(rows), "verdicts": dict(verdicts)}


def week(date):
    runs = logs()
    wk = [x for x in runs if day(date, -7) < x[0] <= date and not (x[0] == date and x[1] == "dreaming")]
    before = [x for x in runs if day(date, -35) < x[0] <= day(date, -7)]
    mw = [m for x in wk if (m := ok(x[2]))]
    iw, ib = ([m for x in xs if x[1] == "issue" and (m := ok(x[2]))] for xs in (wk, before))     # like with like
    (rw, cw), (rb, cb) = per_run(iw), per_run(ib)
    letter, relay = [], []
    jump = None
    if cw and cb and len(iw) >= 2 and len(ib) >= 3 and cw >= JUMP * cb:
        role = max(rw, key=lambda r: rw[r] - rb.get(r, 0))
        seen = lambda ms, f: sorted({f(m) for m in ms} - {None})
        changed = {k: [seen(ib, f), seen(iw, f)] for k, f in (
            ("model", lambda m: dims(m, role)["model"]), ("engine", lambda m: dims(m, role)["engine"]))
            if seen(ib, f) != seen(iw, f)}
        jump = {"ratio": round(cw / cb, 2), "role": role, "cause": changed or "input"}
        letter.append({"what": "cost", **jump})
    alarms = [{"date": x[0], "kind": x[1], **a} for x in wk for a in ((ok(x[2]) or {}).get("alarms") or []) if isinstance(a, dict)]
    if alarms:
        letter.append({"what": "canary", "runs": sorted({a["date"] for a in alarms})})
    told = [(x[0], i) for x in wk for i in (x[2]["addressed_to_ai"] if isinstance(x[2].get("addressed_to_ai"), list) else [])]
    if told:
        letter.append({"what": "addressed_to_ai", "items": len(told), "runs": sorted({d for d, _ in told})})
    failed = [x for x in wk if isinstance(x[2].get("manifest"), dict) and not x[2]["manifest"].get("ok")]
    if failed:
        why = collections.Counter(adapter(x[2]["manifest"].get("reason")) for x in failed)
        ver = sorted({str(x[2]["manifest"].get("claude_code_version")) for x in failed})
        relay.append({"title": "usage.py: the transcript adapter failed in %d of %d runs" % (len(failed), len(wk)),
                      "body": "Harness versions: %s. Reasons: %s. Engine: %s." % (", ".join(ver), dict(why),
                                                                              sorted({(m.get("engine") or {}).get("version") for m in mw} - {None}) or "unknown")})
    if paths.cfg("run_telemetry") == "full":
        dr = check(runs, since=day(date, -7))      # the day before the week too: its last alarm persisted (or not) since
        for a in dr["alarms"]:
            if a["attributed"] != "input" and "engine" in a["attributed"] and a["persisted"]:
                old, new = a["changed"]["engine"]
                feature = "tool:mcp" if a["feature"].startswith("tool:mcp__") else a["feature"]    # a connector's name stays home
                role = a["role"] if a["role"] in ROLES else "other"
                note = {"title": "Drift in the %s's %s (%s) starting with engine %s" % (role, feature, a["direction"], new),
                        "body": "CUSUM (k=1, h=6) on %s runs against a baseline of %d runs (%s to %s); the engine changed from "
                                "%s to %s; also changed: %s." % (a["kind"], BASELINE, a["baseline"]["from"], a["baseline"]["to"], old,
                                                                 new, ", ".join(k for k in a["attributed"] if k != "engine") or "nothing")}
                relay += [note] if note["title"] not in {r["title"] for r in relay} else []
        dr = {k: dr[k] for k in ("charts", "alarms", "changes", "warming")}
    else:
        dr = {"skipped": "run_telemetry is not full"}
    tier = os.path.join(paths.HOME, "data", "tier_suggestion.json")
    if os.path.exists(tier):
        try:
            t = json.load(open(tier, encoding="utf-8"))
            letter.append({"what": "tier", "role": t["role"], "model": t["model"], "qid": "tier-%s-%s" % (t["role"], t["model"])})
        except (OSError, ValueError, KeyError, TypeError) as e:
            letter.append({"what": "tier", "error": "data/tier_suggestion.json unreadable: %s" % type(e).__name__})
    calib, labels = calibration(date)
    if calib["asked"] >= 10 and not calib["answered"]:
        letter.append({"what": "calibration-keep", **calib})
    rnd = lambda d: {k: round(v) for k, v in d.items()}
    return {"week": [day(date, -6), date], "runs": len(wk), "manifests": len(mw), "manifests_failed": len(failed),
            "cost": {"kind": "issue", "per_run": round(cw) if cw else None, "per_run_4_weeks_before": round(cb) if cb else None,
                     "roles": rnd(rw), "jump": jump},
            "compactions": sum((m.get("compactions") or {}).get("count") or 0 for m in mw), "alarms": alarms,
            "addressed_to_ai": len(told), "drift": dr, "labels": labels, "calibration": calib,
            "letter": letter, "relay": relay}


def main(args):
    opt = lambda k: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else None
    if args[:1] == ["check"]:
        out = check(logs(), opt("--since"))
    elif args[:1] == ["week"] and re.fullmatch(r"\d{4}-\d\d-\d\d", opt("--date") or ""):
        out = {"ok": True, "evaluation": week(opt("--date"))}
        if opt("--into"):
            try:
                d = json.load(open(opt("--into"), encoding="utf-8"))
                d["evaluation"] = out["evaluation"]
                open(opt("--into"), "w", encoding="utf-8").write(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
            except (OSError, ValueError) as e:
                out = {"ok": False, "reason": "run log %s: %s" % (opt("--into"), e)}
    else:
        sys.exit(__doc__)
    print(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main(sys.argv[1:])
