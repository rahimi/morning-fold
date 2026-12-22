#!/usr/bin/env python3
"""The Home Screen widget's data (site/widget/; RUN.md, "The widget").

  python3 engine/tools/widget.py data --date YYYY-MM-DD [--week | --empty] [--audio] --out PATH
      Writes the widget's data.json: the masthead, the paper's language and labels, the colours of site/theme.css
      when it sets any, the issue's stories and In brief items (issues/<date>.json, each with its `short`) linked to
      their pages, the dated Event nodes of the next 21 days, and the open theses (with --week, or when a thesis
      moved in the issue). --week: the week-ahead edition, no stories, links without page anchors.
      --audio: today's audio doc was written (step 7a), so the widget shows a Listen row.
      --empty: only the paper (masthead, language, labels, colours, link): the widget shows that the next issue is coming.
      Refuses (exit 1, writes nothing) a story or In brief item without a `short` of at most 40 characters.
      Events without a name or props.short of at most 28 characters, and theses without props.short of at most
      30, are left out and listed under `warnings`. Prints {"out", "stories", "brief", "dates", "theses", "warnings"}.

Page anchors follow the template's order: the cover p0, stories p1..pN, In brief p(N+1) when there is any, then
the back page. `back_page` in the issue record, and a story or In brief item with its own `page` (3 or "p3", written when extra pages shift the ids) keeps
it; the back page is then the page after the highest one.
"""
import argparse
import datetime
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402
import graph  # noqa: E402

LIMITS = {"story": 40, "date": 28, "thesis": 30}
LABELS = {
    "en": {"listen": "Listen", "brief": "In brief", "story": "Story", "forecast": "Forecast",
           "today": "Today", "from": "From", "week": "Week ahead", "empty": "Next issue in the morning"},
    "de": {"listen": "Anhören", "brief": "Kurz notiert", "story": "Seite", "forecast": "Prognose",
           "today": "Heute", "from": "Vom", "week": "Wochenvorschau", "empty": "Nächste Ausgabe am Morgen"},
}
TOKENS = ("paper", "page", "ink", "muted", "accent", "sun")


def colors():
    """{token: {light?, dark?}} for the tokens site/theme.css sets as #RRGGBB; {} when it sets none."""
    p, out = os.path.join(paths.HOME, "site", "theme.css"), {}
    css = open(p, encoding="utf-8").read() if os.path.exists(p) else ""   # site.py's theme_css (its name shadows stdlib site)
    for mode, rx in (("light", r":root\s*\{([^}]*)\}"), ("dark", r':root\[data-theme="dark"\]\s*\{([^}]*)\}')):
        for block in re.findall(rx, css):
            for tok, val in re.findall(r"--(%s)\s*:\s*(#[0-9a-fA-F]{6})\b" % "|".join(TOKENS), block):
                out.setdefault(tok, {})[mode] = val
    return out


def build(date, week=False, audio=False, empty=False):
    url = paths.cfg("artifact_url")
    if not url:
        raise SystemExit("reader.md has no artifact_url: the widget links to the edition")
    lang = (paths.cfg("language") or "en").split("-")[0].lower()
    data = {"at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "date": date,
            "kind": "week" if week else "issue", "title": paths.cfg("masthead"), "lang": lang,
            "labels": LABELS.get(lang, LABELS["en"]), "url": url}
    cols = colors()
    if cols:
        data["colors"] = cols
    if audio:
        data["audio"] = url + "#listen"
    warnings, moved, back = [], False, None
    if empty:
        return data, warnings
    if not week:
        p = os.path.join(paths.HOME, "issues", date + ".json")
        if not os.path.exists(p):
            raise SystemExit(f"no issues/{date}.json")
        iss = json.load(open(p, encoding="utf-8"))
        bad = []
        for what, items in (("story", iss.get("stories") or []), ("in brief item", iss.get("in_brief") or [])):
            for k, it in enumerate(items):
                s = (it.get("short") or "").strip()
                if not s or len(s) > LIMITS["story"]:
                    bad.append(f"{what} {k + 1} ({(it.get('headline') or '')[:50]!r}): short {s!r} must be 1 to 40 characters")
        if bad:
            raise SystemExit("; ".join(bad))
        n = len(iss.get("stories") or [])
        page = lambda it, k: int(str(it["page"]).lstrip("p")) if str(it.get("page", "")).lstrip("p").isdigit() else k
        data["stories"] = [{"page": page(s, k + 1), "kicker": s.get("kicker", ""), "short": s["short"].strip(),
                            "headline": s.get("headline", ""), "url": f"{url}#p{page(s, k + 1)}"}
                           for k, s in enumerate(iss.get("stories") or [])]
        briefs = [(b["short"].strip(), page(b, n + 1)) for b in iss.get("in_brief") or []]
        data["brief"] = [{"short": t, "url": f"{url}#p{pg}"} for t, pg in briefs]
        last = max([n + bool(briefs)] + [x["page"] for x in data["stories"]] + [pg for _, pg in briefs])
        back = f"{url}#p{page({'page': iss.get('back_page')}, last + 1)}"
        moved = any(t.get("moved") for t in iss.get("theses") or [])
    nodes, _ = graph.load()
    end = (datetime.date.fromisoformat(date) + datetime.timedelta(days=20)).isoformat()    # 21 days, today included
    day = lambda v: str(v or "")[:10] if re.match(r"\d{4}-\d{2}-\d{2}(T|$)", str(v or "")) else ""
    dates = []
    for e in (e for e in nodes.values() if e["type"] == "Event"):
        p = e.get("props", {})
        d, until = day(p.get("date")), day(p.get("end_date"))
        try:
            d and datetime.date.fromisoformat(d) and (not until or datetime.date.fromisoformat(until))
            if not d and not re.fullmatch(r"\d{4}(-\d{2})?", str(p.get("date") or "0000")):
                raise ValueError
        except ValueError:
            warnings.append(f"event {e['id']}: date {p.get('date')!r} / end_date {p.get('end_date')!r} is no day; left out")
            continue
        if not d or not (date <= d <= end or d < date <= until):       # month-only dates are no day to show
            continue
        title = next((t.strip() for t in (p.get("short"), e["name"]) if t and len(t.strip()) <= LIMITS["date"]), None)
        if not title:
            warnings.append(f"event {e['id']} ({d}): no name or props.short of at most {LIMITS['date']} characters; left out")
            continue
        dates.append({"date": max(d, date), "title": title, "url": url if week else url + "#p0", **({"end": until} if until else {})})
    data["dates"] = sorted(dates, key=lambda x: (x["date"], x["title"]))[:12]
    if week or moved:
        theses = []
        for t in sorted((t for t in nodes.values() if t["type"] == "Thesis" and t.get("props", {}).get("status", "open") == "open"),
                        key=lambda t: t["name"]):
            p = t["props"]
            short = (p.get("short") or "").strip()
            if not short or len(short) > LIMITS["thesis"]:
                warnings.append(f"thesis {t['id']}: no props.short of at most {LIMITS['thesis']} characters; left out")
                continue
            hist = [h["probability"] for h in p.get("history", []) if isinstance(h.get("probability"), (int, float))][-12:]
            prob = p.get("probability", hist[-1] if hist else None)
            if not isinstance(prob, (int, float)):
                continue
            theses.append({"short": short, "p": prob, "move": round(prob - hist[-2], 2) if len(hist) > 1 else 0,
                           "history": hist, "resolves": p.get("resolves", ""), "url": url if week else back})
        data["theses"] = theses
    return data, warnings


def main(argv):
    ap = argparse.ArgumentParser(prog="widget.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("data")
    d.add_argument("--date", required=True)
    d.add_argument("--week", action="store_true")
    d.add_argument("--empty", action="store_true")
    d.add_argument("--audio", action="store_true")
    d.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        datetime.date.fromisoformat(a.date)
        data, warnings = build(a.date, a.week, a.audio, a.empty)
        leak = paths.canary_hits(json.dumps(data, ensure_ascii=False))
        if leak:
            raise ValueError("canary %s of data/canaries.json is in the widget's data: private material leaked; find "
                             "where (issues/<date>.json) and cut it" % ", ".join(map(str, leak)))
    except (SystemExit, ValueError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False, indent=1))
        sys.exit(1)
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(json.dumps({"out": a.out, **{k: len(data.get(k) or []) for k in ("stories", "brief", "dates", "theses")},
                      "warnings": warnings}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
