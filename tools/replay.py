#!/usr/bin/env python3
"""Frozen-day replay: re-run a past day, or one role of it, on the inputs it had, never touching the live instance.

    python3 tools/replay.py prepare <YYYY-MM-DD> --out <dir> [--kind issue] [--inputs <dir>]
    python3 tools/replay.py inputs <YYYY-MM-DD> --out <dir> [--kind issue]

The day's run is found by its run log, runs/<date>-<kind>.json: `after` is the instance commit that added it, `before`
the instance as that run found it (the last commit before the run log's `start`, else `after`'s parent).

prepare: a local clone of the instance at `before`, in <dir> (outside the instance and the engine), with no remote (a
run in it can commit but never push), a copy of the engine running this tool as engine/ (its committed HEAD; run a
candidate engine's own replay.py to test it; the copy is never updated: instance.py update refuses in a replay), archive/ as of `after` (the texts the day read), reader.md's artifact_url and widget_url blanked
(nothing is published to or read from the reader's page), the day's inputs unpacked into <dir>/.work (the kept
runs/<date>-<kind>-inputs/, else --inputs: a folder `inputs` wrote), and replay.json, which puts fetch.py and graph.py in
replay mode (paths.py) and records what was resolved: dates, commits, engine, inputs, what was changed. Work in it with
the printed `env` (MORNING_FOLD_HOME and MORNING_FOLD_WORK pointing into <dir>).

inputs: that day's replay inputs, gzipped as in runs/<date>-<kind>-inputs/, into <dir> (a new or empty folder), for days
before runs kept them. A kept file is copied as it is. Otherwise brief.json is `graph.py seed --no-embed` and
`graph.py brief` on the instance at `before`, by the engine the instance pinned then (found in this engine's history;
else this engine, as the report says), with graph.py's clock at the run's start; items.json holds what the archive and
the graph still know of the day's items: the articles the run read (Article nodes its commit added: rebuilt "read",
with `archived`: whether a replay can serve the text) and the undated links first seen that day (data/first_seen.json:
rebuilt "first_seen", URL only). The ranked list itself is not rebuilt: the feeds and listing pages `fetch.py sources`
read are not archived. The drafts and the lead's My read before the rival read are not derivable. report.json says per
file what was kept, rebuilt or is missing (draft-2.md: most runs have none, only those whose desk check ran again).

Reads the live instance through git only; never writes to it or to the engine. Prints JSON.
"""
import gzip
import json
import os
import re
import io
import subprocess
import sys
import tarfile
import tempfile

import paths

INPUTS = ("items.json", "brief.json", "draft.md", "draft-2.md", "my_read_before.txt")      # as usage.py keeps them
TOOLS = os.path.dirname(os.path.abspath(__file__))


class Refused(Exception):
    pass


def git(*a, cwd=None, raw=False):
    r = subprocess.run(["git", "-C", cwd or paths.HOME, *a], capture_output=True)
    if r.returncode:
        raise Refused(f"git {' '.join(a[:3])}: {r.stderr.decode(errors='replace').strip()[:300]}")
    return r.stdout if raw else r.stdout.decode()


def show(commit, path):
    """A file as it was at a commit, or None."""
    try:
        return git("show", f"{commit}:{path}", raw=True)
    except Refused:
        return None


def find_day(date, kind):
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", date or ""):
        raise Refused("the date must be YYYY-MM-DD")
    log = f"runs/{date}-{kind}.json"
    added = git("log", "--diff-filter=A", "--format=%H", "HEAD", "--", log).split()
    if not added:
        raise Refused(f"no commit adds {log}")
    after = added[-1]
    run = json.loads(show(after, log) or b"{}")
    start = run.get("start") or run.get("started")
    before = git("rev-list", "-1", "--first-parent", f"--before={start}", after).strip() if start else ""
    before = before if before and before != after else git("rev-parse", after + "^").strip()
    return {"date": date, "kind": kind, "before": before, "after": after,
            "now": start if isinstance(start, str) and start.endswith("Z") else date + "T06:00:00Z"}, run


def kept(day):
    """The day's kept inputs ({name: gzipped bytes}) from runs/<date>-<kind>-inputs/ as the instance holds it now."""
    d = f"runs/{day['date']}-{day['kind']}-inputs/"
    return {n: b for n in INPUTS if (b := show("HEAD", d + n + ".gz")) is not None}


def outside(out):
    out = os.path.realpath(out)
    for root in {os.path.realpath(paths.HOME), os.path.realpath(paths.ENGINE)}:
        if out == root or out.startswith(root + os.sep):
            raise Refused(f"--out {out} is inside {root}: a replay never writes into the instance or the engine")
    if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
        raise Refused(f"--out {out} exists and is not an empty folder")
    return out


def prepare(date, kind, out, inputs=None):
    day, _ = find_day(date, kind)
    out = outside(out)
    r = subprocess.run(["git", "clone", "-q", "--no-checkout", paths.HOME, out], capture_output=True, text=True)
    if r.returncode:
        raise Refused(f"git clone: {r.stderr.strip()[:300]}")
    git("remote", "remove", "origin", cwd=out)
    git("checkout", "-q", "--detach", day["before"], cwd=out)
    if show(day["after"], "archive"):
        git("checkout", "-q", day["after"], "--", "archive", cwd=out)
    eng_sha = copy_engine(os.path.join(out, "engine"))
    rp, changed = os.path.join(out, "reader.md"), []
    if os.path.exists(rp):
        text = open(rp, encoding="utf-8").read()
        m = re.match(r"---\n.*?\n---\n", text, re.S)
        if m:
            fm, n = re.subn(r"(?m)^(artifact_url|widget_url):.*$", r'\1: ""', m.group())
            if n:
                open(rp, "w", encoding="utf-8").write(fm + text[m.end():])
                changed.append("reader.md: artifact_url and widget_url blanked, so nothing is published or read from the page")
    work = os.path.join(out, ".work")
    os.makedirs(work)
    open(os.path.join(work, ".gitignore"), "w").write("*\n")
    got = {n: ("kept", b) for n, b in kept(day).items()}
    if inputs:
        rep = os.path.join(inputs, "report.json")
        how = json.load(open(rep, encoding="utf-8")).get("files", {}) if os.path.exists(rep) else {}
        for n in INPUTS:
            p = os.path.join(inputs, n + ".gz")
            if n not in got and os.path.exists(p):
                got[n] = (how.get(n) or "given", open(p, "rb").read())
    for n, (_, b) in got.items():
        open(os.path.join(work, n), "wb").write(gzip.decompress(b))
    stamp = {**day, "live": paths.HOME, "engine": {"from": paths.ENGINE, "commit": eng_sha, "version": version(paths.ENGINE)},
             "archive_from": day["after"], "inputs": {n: got[n][0] if n in got else "missing" for n in INPUTS},
             "changed": changed, "never": "push, publish, read or write the reader's page database"}
    json.dump(stamp, open(os.path.join(out, "replay.json"), "w", encoding="utf-8"), indent=1)
    return {"ok": True, "out": out, **stamp, "env": {"MORNING_FOLD_HOME": out, "MORNING_FOLD_WORK": work}}


def copy_engine(dest):
    """The engine running this tool, copied into the replay as its own engine/: its committed HEAD when it is a git
    checkout of its own (returns the commit), else its files without .git, the work dir, data/, virtual environments,
    caches and dangling links (an unpacked engine inside the instance is no checkout: git there is the instance's).
    Never a link: nothing in a replay reaches the engine."""
    import shutil
    if os.path.isdir(dest) and not os.listdir(dest):
        os.rmdir(dest)
    top = subprocess.run(["git", "-C", paths.ENGINE, "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    own = top and os.path.realpath(top) == os.path.realpath(paths.ENGINE)
    r = subprocess.run(["git", "-C", paths.ENGINE, "archive", "HEAD"], capture_output=True) if own else None
    if r and r.returncode == 0 and r.stdout:
        untar(r.stdout, dest)
        return subprocess.run(["git", "-C", paths.ENGINE, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    shutil.copytree(paths.ENGINE, dest, ignore_dangling_symlinks=True,
                    ignore=shutil.ignore_patterns(".git", ".work", "data", ".venv", "venv", "__pycache__"))
    return None


def version(engine):
    r = subprocess.run(["git", "-C", engine, "describe", "--tags", "--always"], capture_output=True, text=True)
    return r.stdout.strip() or None


def nodes_at(commit):
    blob = show(commit, "graph/nodes.jsonl") or b""
    return {o["id"]: o for o in (json.loads(x) for x in blob.decode("utf-8").splitlines() if x.strip())}


def day_tools(day, tmp):
    """The engine's tools/ as the instance pinned them at `before` (from this engine's git history), else None."""
    line = git("ls-tree", day["before"], "engine").split()
    if len(line) < 3 or line[1] != "commit":
        return None
    r = subprocess.run(["git", "-C", paths.ENGINE, "archive", line[2], "tools"], capture_output=True)
    if r.returncode:
        return None
    untar(r.stdout, os.path.join(tmp, "engine"))
    return line[2], os.path.join(tmp, "engine", "tools")


def untar(data, dest):
    tar = tarfile.open(fileobj=io.BytesIO(data))
    try:
        tar.extractall(dest, filter="data")
    except TypeError:       # a Python without extraction filters; the archive is our own
        tar.extractall(dest)


def rebuild_brief(day):
    """`seed --no-embed` and `brief` on the instance's files at `before`, by the engine the instance pinned then (else
    this one), with graph.py's clock set to the run's start. Returns (bytes, engine commit or "current")."""
    want = [p for p in ("graph", "issues", "data", "reader.md", "sources.json", "theses.json") if show(day["before"], p)]
    with tempfile.TemporaryDirectory(prefix="fold-replay-") as tmp:
        home = os.path.join(tmp, "instance")
        untar(git("archive", day["before"], *want, raw=True), home)
        pinned = day_tools(day, tmp)
        eng, tools = pinned or ("current", TOOLS)
        env = {k: v for k, v in os.environ.items() if k not in ("MORNING_FOLD_REPLAY", "FOLD_TEXT_CACHE")}
        env.update(MORNING_FOLD_HOME=home, MORNING_FOLD_WORK=os.path.join(tmp, "work"))
        code = ("import sys; sys.path.insert(0, sys.argv[1]); import graph; graph.now = lambda: sys.argv[2]; "
                "graph.cmd_seed(['--no-embed']) if sys.argv[3] == 'seed' else graph.cmd_brief([])")
        for step in ("seed", "brief"):     # the clock patched, so an engine older than replay mode works too
            r = subprocess.run([sys.executable, "-c", code, tools, day["now"], step], cwd=home, env=env, capture_output=True)
            if r.returncode:
                raise Refused(f"graph.py {step}: {r.stderr.decode(errors='replace')[-300:]}")
        return r.stdout.replace(home.encode() + b"/", b""), eng      # paths relative to the instance, no temp folder


def rebuild_items(day):
    import graph
    after, before = nodes_at(day["after"]), nodes_at(day["before"])
    archive = set(git("ls-tree", "-r", "--name-only", day["after"], "--", "archive").split())
    arch = lambda u: os.path.relpath(graph.archive_path(u), paths.HOME) in archive
    items = []
    for i, n in after.items():
        p = n.get("props") or {}
        if n.get("type") == "Article" and i not in before and not n.get("backfill") and p.get("url"):
            items.append({"id": graph.item_id(p["url"]), "url": p["url"], "title": n.get("name"), "source": p.get("source"),
                          "published": p.get("published"), "article": i, "rebuilt": "read", "archived": arch(p["url"])})
    read = {x["url"] for x in items}
    fs = json.loads(show(day["after"], "data/first_seen.json") or b"{}")
    for u, v in fs.items():
        if isinstance(v, list) and v and v[0] == day["date"] and u not in read:
            items.append({"id": graph.item_id(u), "url": u, "source": v[2] if len(v) > 2 else None,
                          "rebuilt": "first_seen", "archived": arch(u)})
    items.sort(key=lambda x: (x["rebuilt"] != "read", x["url"]))
    return items


def inputs(date, kind, out):
    day, run = find_day(date, kind)
    out = outside(out)
    os.makedirs(out, exist_ok=True)
    have = kept(day)
    files, data = {n: "kept" for n in have}, dict(have)
    if "brief.json" not in have:
        brief, eng = rebuild_brief(day)
        data["brief.json"], files["brief.json"] = gzip.compress(brief, 9, mtime=0), f"rebuilt by engine {eng}"
    counts = None
    if "items.json" not in have:
        items = rebuild_items(day)
        raw = json.dumps(items, ensure_ascii=False, indent=1).encode("utf-8")
        data["items.json"], files["items.json"] = gzip.compress(raw, 9, mtime=0), "rebuilt: read and first seen only"
        src, its = run.get("sources") if isinstance(run.get("sources"), dict) else {}, run.get("items")
        ranked = next((v for v in (src.get("after_folding"), src.get("after_folding_copies"),
                                   its.get("ranked") if isinstance(its, dict) else None) if isinstance(v, int)), None)
        counts = {"read": sum(x["rebuilt"] == "read" for x in items),
                  "read_archived": sum(x["rebuilt"] == "read" and x["archived"] for x in items),
                  "first_seen": sum(x["rebuilt"] == "first_seen" for x in items), "ranked_in_run_log": ranked,
                  "missing": "the ranked list: feeds and listing pages are not archived"}
    for n, b in data.items():
        open(os.path.join(out, n + ".gz"), "wb").write(b)
    files.update({n: "missing" for n in INPUTS if n not in files})
    report = {"ok": True, **day, "files": files, **({"items": counts} if counts else {})}
    json.dump(report, open(os.path.join(out, "report.json"), "w", encoding="utf-8"), indent=1)
    return report | {"out": out}


def main(args):
    if not args or args[0] in ("-h", "--help") or args[0] not in ("prepare", "inputs"):
        sys.exit(__doc__)
    opt = lambda k, d=None: args[args.index(k) + 1] if k in args and args.index(k) + 1 < len(args) else d
    date, out, kind = (args[1] if len(args) > 1 else None), opt("--out"), opt("--kind", "issue")
    try:
        if not out:
            raise Refused("--out <dir> is required")
        res = prepare(date, kind, out, opt("--inputs")) if args[0] == "prepare" else inputs(date, kind, out)
    except Refused as e:
        res = {"ok": False, "error": str(e)}
    print(json.dumps(res, indent=1, ensure_ascii=False))
    sys.exit(0 if res.get("ok") else 1)


if __name__ == "__main__":
    main(sys.argv[1:])
