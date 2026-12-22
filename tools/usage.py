#!/usr/bin/env python3
"""Token usage of this run, read from the session's own Claude Code transcript, for the run log.

    python3 tools/usage.py [--transcript PATH] [--into runs/<file>.json]
    python3 tools/usage.py --compacted      (the paper's PreCompact hook: hook input JSON on stdin)

PATH: --transcript, else $CLAUDE_TRANSCRIPT_PATH, else the newest *.jsonl in
~/.claude/projects/<HOME with "/" and "." as "-">/. Sub-agents are read from <PATH without .jsonl>/subagents/.
Prints one JSON object; token keys follow the OpenTelemetry GenAI semantic conventions (SEMCONV). --into also
merges it into that run log as "usage" (a missing run log is not created). Compactions are counted from the
PreCompact hook's records in .work/compactions.jsonl (source "hook"), else from the transcript.
The transcript is written asynchronously and may lag the last turns; the numbers are a floor.
Reads local files only and sends nothing. Never fails a run: on any problem it prints {"ok": false, "reason": ...}, exit 0.
"""
import glob
import json
import os
import sys
import time

import paths

SEMCONV = "1.41.0"   # gen_ai.* names as in the OTel attribute registry (status Development)
IN, OUT = "gen_ai.usage.input_tokens", "gen_ai.usage.output_tokens"
READ, MADE = "gen_ai.usage.cache_read.input_tokens", "gen_ai.usage.cache_creation.input_tokens"
THINK = "gen_ai.usage.reasoning.output_tokens"


def parse_line(line):
    """One transcript line -> {"version", and "call": (id, model, usage) or "compact": (trigger, pre_tokens)} | None.

    The transcript format is internal to Claude Code and changes between versions: observed, not documented; all
    knowledge of it is here. Lines carry "version" (Claude Code's). Assistant lines carry message.id, message.model
    and message.usage (input_tokens, cache_read_input_tokens, cache_creation_input_tokens, output_tokens,
    output_tokens_details.thinking_tokens); one message can span several lines with the same id. A compaction is a
    "system" line, subtype "compact_boundary", with compactMetadata {trigger, preTokens}."""
    try:
        o = json.loads(line)
    except ValueError:
        return None
    if not isinstance(o, dict):
        return None
    out = {"version": o.get("version")}
    m, u = o.get("message"), None
    if o.get("type") == "system" and o.get("subtype") == "compact_boundary":
        c = o.get("compactMetadata") or {}
        out["compact"] = (c.get("trigger"), c.get("preTokens"))
    elif o.get("type") == "assistant" and isinstance(m, dict) and isinstance(m.get("usage"), dict):
        u = m["usage"]
        if isinstance(u.get("input_tokens"), int) and isinstance(u.get("output_tokens"), int):
            n = lambda v: v if isinstance(v, int) else 0
            out["call"] = (m.get("id") or o.get("uuid"), m.get("model") or "unknown",
                           {IN: u["input_tokens"], READ: n(u.get("cache_read_input_tokens")),
                            MADE: n(u.get("cache_creation_input_tokens")), OUT: u["output_tokens"],
                            THINK: n((u.get("output_tokens_details") or {}).get("thinking_tokens"))})
    return out


def add(into, u):
    for k, v in u.items():
        into[k] = into.get(k, 0) + v
    return into


def read(path, seen, by_model, info):
    """Sums one transcript file; a message id already in `seen` is not counted again."""
    tot, calls, peak = {}, 0, 0
    with open(path, encoding="utf-8", errors="replace") as f:
        for p in filter(None, map(parse_line, f)):
            info["version"] = p["version"] or info.get("version")
            if "compact" in p:
                info.setdefault("compacts", []).append(p["compact"])
            if "call" not in p or p["call"][0] in seen:
                continue
            cid, model, u = p["call"]
            seen.add(cid)
            add(tot, u)
            add(by_model.setdefault(model, {}), u)
            calls += 1
            peak = max(peak, u[IN] + u[READ] + u[MADE])
    return tot, calls, peak


def default_transcript():
    if os.environ.get("CLAUDE_TRANSCRIPT_PATH"):
        return os.environ["CLAUDE_TRANSCRIPT_PATH"]
    slug = os.path.abspath(paths.HOME).replace("/", "-").replace(".", "-")
    found = glob.glob(os.path.join(os.path.expanduser("~/.claude/projects"), slug, "*.jsonl"))
    if not found:
        raise FileNotFoundError(f"no transcript for {slug}")
    return max(found, key=os.path.getmtime)


def usage(path):
    seen, by_model, info = set(), {}, {}
    main, calls, peak = read(path, seen, by_model, info)
    if not calls:
        return {"ok": False, "reason": "unknown transcript format", "claude_code_version": info.get("version")}
    subs, largest = {}, {"peak_context_tokens": 0, "tokens": 0}
    files = sorted(glob.glob(os.path.join(path[:-6] if path.endswith(".jsonl") else path, "subagents", "*.jsonl")))
    for sp in files:
        t, _, pk = read(sp, seen, by_model, {})
        add(subs, t)
        size = sum(v for k, v in t.items() if k != THINK)
        if size > largest["tokens"]:
            largest = {"peak_context_tokens": pk, "tokens": size}
    session = os.path.basename(path)[:-6]
    hooked = os.path.join(paths.WORK, "compactions.jsonl")
    hooked = open(hooked, encoding="utf-8").read().splitlines() if os.path.exists(hooked) else []
    seen_by_hook = [r for r in hooked if f'"session_id": "{session}"' in r]
    compacts = info.get("compacts", [])
    return {"ok": True, "semconv": SEMCONV, "source": "claude-code transcript",
            "claude_code_version": info.get("version"),
            "total": add(add({}, main), subs), "by_model": by_model,
            "main": {**main, "messages": calls, "peak_context_tokens": peak},
            "subagents": {"count": len(files), "total": subs, "largest": largest},
            "compactions": {"count": len(seen_by_hook) if seen_by_hook else len(compacts),
                            "source": "hook" if seen_by_hook else "transcript",
                            "pre_tokens": [c[1] for c in compacts]}}


def main(args):
    if "--compacted" in args:   # the PreCompact hook: one line per compaction, never an error
        try:
            i = json.load(sys.stdin)
            with open(os.path.join(paths.work_dir(), "compactions.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                                    "trigger": i.get("trigger"), "session_id": i.get("session_id")}) + "\n")
        except Exception:
            pass
        return
    try:
        path = args[args.index("--transcript") + 1] if "--transcript" in args else default_transcript()
        out = usage(path)
    except Exception as e:   # the run log gets a reason, the run goes on
        out = {"ok": False, "reason": f"{type(e).__name__}: {e}"}
    if "--into" in args:
        log = args[args.index("--into") + 1]
        try:
            d = json.load(open(log, encoding="utf-8"))
            d["usage"] = out
            open(log, "w", encoding="utf-8").write(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
        except Exception as e:
            out = {"ok": False, "reason": f"run log {log}: {type(e).__name__}: {e}"}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    if "-h" in sys.argv or "--help" in sys.argv:
        sys.exit(__doc__)
    main(sys.argv[1:])
