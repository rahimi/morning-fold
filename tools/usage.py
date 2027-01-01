#!/usr/bin/env python3
"""The run's record: a run manifest for its run log, and a trace of its agents, read from the session's transcripts.

    python3 tools/usage.py [--transcript PATH] [--into runs/<date>-<kind>.json]
    python3 tools/usage.py --compacted      (the paper's PreCompact hook: hook input JSON on stdin)

PATH: --transcript, else ~/.claude/projects/<HOME with "/" and "." as "-">/<$CLAUDE_CODE_SESSION_ID>.jsonl, else the
newest *.jsonl there (manifest.transcript_source: arg, session_id or newest). Sub-agents are read from
<PATH without .jsonl>/subagents/. With --into, only what happened from the run's start on counts (the run log's
`start`, else the time .work/session_start.json was written): a session that ran earlier tasks too gets
"session_started_before_run": true, and work-dir files older than the start are not this run's.
Prints the run manifest (models per role, harness and engine version, tokens, tool calls, compactions, failures, prompt hashes,
and per sub-agent the ids of the learned rules its prompt carried: delivered means the rule's name, as graph.py brief
gives it, is in the prompt verbatim (case and whitespace aside); a paraphrased rule is not counted).
Its `commands` counts, per role, the engine tools run in Bash with their sub-command ("graph.py brief": 1): only names the
engine itself has, never an argument, a path or a text. A tool started inside a quoted string or through a variable is not
seen. The record is made before the run's last commit, so the steps after it (passages.py index, instance.py sync) are missing.
--into merges it into that run log as "manifest" (a missing run log is not created) and, with reader.md's
`run_telemetry: full` (default base), writes the trace to traces/<date>-<kind>.jsonl: one OpenTelemetry TracesData (OTLP/JSON) per line, one line per run (a re-run replaces
its line), one span per agent: the editor's session is the root, each sub-agent a child of whoever started it.
`otel-tui --from-json-file <file>` shows it. Sending it to an OTLP collector (protobuf) is not built.
--into also keeps the run's replay inputs, written to the work dir during this run: items.json (fetch.py sources),
brief.json (graph.py brief --out), draft.md (the draft as the desk check got it), draft-2.md (the changed one, when the desk
check ran again) and my_read_before.txt (the lead's My read before the rival read), gzipped in
runs/<date>-<kind>-inputs/. On an issue run it adds "rival": the hashes of that My read before the rival read and as
published, and whether it changed, and "items": each printed story and In brief item joined to the sub-agent and model
that produced its candidate, its desk-check fixes and rival objections, and each quote the grounding check refused joined
to its reporter batch and printed item (run/issue.md, "Ids through the run"), and "checks": lint.py's findings on
issues/<date>.json by item (a stat whose figures no fact's quote holds is logged there).
--into also raises the one alarm of the base layer: a canary of the paper's private material (data/canaries.json) in
issues/<date>.json or in this run's pages, drafts, audio script or widget data gives "alarms": [{"alarm": "canary",
"where": {file: [canary numbers]}}] (never the canary itself); an unreadable data/canaries.json gives [{"alarm":
"canaries unreadable", "reason"}]. The run's message must say so.

Tokens: `input` is Claude's input_tokens, which EXCLUDE cache reads and writes (OpenTelemetry's input_tokens include
them): never add input tokens across harnesses. A count the transcript doesn't give is null, never 0. Prompts are kept
as sha256 only, never as text. Compactions are counted from the PreCompact hook's records in .work/compactions.jsonl
(source "hook"), else from the transcript. The transcript is written asynchronously and may lag the last turns.
Reads local files only and sends nothing. Never fails a run: on any problem it prints {"ok": false, "reason": ...}, exit 0.
"""
import collections
import datetime
import functools
import glob
import gzip
import hashlib
import json
import os
import re
import subprocess
import sys
import time

import paths

SCHEMA = 1           # mf.schema: the version of this record
TOKENS = ("input", "output", "cache_read", "cache_write", "reasoning")
INPUTS = ("items.json", "brief.json", "draft.md", "draft-2.md", "my_read_before.txt")     # what a replay of the run needs, from the work dir


# ---- the Claude Code adapter: all knowledge of its transcript format is in these two functions ----

def parse_line(line):
    """One transcript line -> a dict of what it tells, or None.

    The transcript format is internal to Claude Code and changes between versions: observed (2.1.x), not documented.
    Lines carry "version" (Claude Code's) and "timestamp". Assistant lines carry message.id, message.model (the model
    served), requestedModel, message.usage (input_tokens, cache_read_input_tokens, cache_creation_input_tokens,
    output_tokens, output_tokens_details.thinking_tokens) and tool_use blocks (a Bash call's input.command is its shell
    text); one message can span several lines with the same id. User lines carry the prompt (string or text blocks) and
    tool_result blocks (is_error). A compaction is a "system" line, subtype "compact_boundary", with compactMetadata
    {trigger, preTokens}."""
    try:
        o = json.loads(line)
    except ValueError:
        return None
    if not isinstance(o, dict):
        return None
    out = {"version": o.get("version"), "ts": o.get("timestamp")}
    t, m = o.get("type"), o.get("message")
    blocks = m.get("content") if isinstance(m, dict) else None
    blocks = [b for b in blocks if isinstance(b, dict)] if isinstance(blocks, list) else []
    if t == "system" and o.get("subtype") == "compact_boundary":
        c = o.get("compactMetadata") or {}
        out["compact"] = (c.get("trigger"), c.get("preTokens"))
    elif t == "assistant" and isinstance(m, dict):
        u = m.get("usage")
        if isinstance(u, dict) and isinstance(u.get("input_tokens"), int) and isinstance(u.get("output_tokens"), int):
            n = lambda v: v if isinstance(v, int) else None
            out["call"] = (m.get("id") or o.get("uuid"), m.get("model"),
                           {"input": u["input_tokens"], "output": u["output_tokens"],
                            "cache_read": n(u.get("cache_read_input_tokens")),
                            "cache_write": n(u.get("cache_creation_input_tokens")),
                            "reasoning": n((u.get("output_tokens_details") or {}).get("thinking_tokens"))})
        out["requested"] = o.get("requestedModel")
        shell = lambda b: b["input"].get("command") if b.get("name") == "Bash" and isinstance(b.get("input"), dict) else None
        out["tools"] = [(b.get("id"), b.get("name"), shell(b)) for b in blocks if b.get("type") == "tool_use"]
    elif t == "user" and isinstance(m, dict):
        c = m.get("content")
        out["text"] = c if isinstance(c, str) else "\n".join(b.get("text") or "" for b in blocks if b.get("type") == "text")
        out["errors"] = [b.get("tool_use_id") for b in blocks if b.get("type") == "tool_result" and b.get("is_error")]
    return out


def session(path, since=None):
    """The session at `path` and its sub-agents, harness-neutral: {ok, harness, session_id, agents, compacts}.
    Sub-agents: <path without .jsonl>/subagents/agent-<id>.jsonl, with agent-<id>.meta.json {agentType, description,
    toolUseId, finished}; an agent's parent is the agent whose transcript holds that tool use, else the editor.
    `since` (epoch seconds, the run's start): lines stamped earlier belong to an earlier task of the same session."""
    seen = set()
    main = read_agent(path, seen, since)
    if not main["calls"]:
        reason = "no model calls since the run's start" if main["before"] else "unknown transcript format"
        return {"ok": False, "reason": reason, "claude_code_version": main["version"]}
    main.update(id="main", parent=None, name="editor", role="editor", description=None)
    agents = [main]
    for sp in sorted(glob.glob(os.path.join(path[:-6] if path.endswith(".jsonl") else path, "subagents", "*.jsonl"))):
        a = read_agent(sp, seen, since)
        if not a["calls"] and a["before"]:
            continue        # a sub-agent of an earlier task in this session
        try:
            meta = json.load(open(sp[:-6] + ".meta.json", encoding="utf-8"))
        except (OSError, ValueError):
            meta = {}
        meta = meta if isinstance(meta, dict) else {}
        desc = meta.get("description") if isinstance(meta.get("description"), str) else None
        a.update(id=os.path.basename(sp)[:-6].removeprefix("agent-"), name=str(meta.get("agentType") or "agent"),
                 description=desc, use=meta.get("toolUseId"),
                 finished=meta["finished"] if isinstance(meta.get("finished"), bool) else None)
        a["role"] = role(desc, a["name"])
        agents.append(a)
    for a in agents[1:]:
        a["parent"] = next((b["id"] for b in agents if b is not a and a["use"] in b["tool_ids"]), "main")
    return {"ok": True, "harness": {"name": "claude-code", "version": main["version"], "provider": "anthropic"},
            "session_id": os.path.basename(path)[:-6], "agents": agents, "compacts": main["compacts"],
            "started_before_run": main["before"] > 0}


# ---- harness-neutral from here on ----

def role(description, agent_type):
    """run/reporters.md starts each sub-agent's description with its role and a colon ("reporter: batch 2")."""
    head = (description or "").split(":", 1)[0].strip().lower()
    return head if ":" in (description or "") and re.fullmatch(r"[a-z][a-z-]*", head) else agent_type


def add(into, u):
    """Sums token counts; a count nobody gave stays None (unknown), a known one is never lost to a None."""
    for k, v in u.items():
        into[k] = (into.get(k) or 0) + v if v is not None else into.get(k)
    return into


def epoch(ts):
    try:
        return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except (AttributeError, ValueError):
        return None


def read_agent(path, seen, since=None):
    """Sums one transcript file from `since` on; a message id already in `seen` is not counted again."""
    a = {"usage": {}, "calls": 0, "peak": 0, "tools": collections.Counter(), "errors": collections.Counter(),
         "tool_ids": {}, "served": set(), "requested": None, "start": None, "end": None, "prompt": None,
         "shell": [], "compacts": [], "version": None, "before": 0}
    with open(path, encoding="utf-8", errors="replace") as f:
        for p in map(parse_line, f):
            if p is None:
                continue
            a["version"] = p["version"] or a["version"]
            t = epoch(p["ts"])
            if since is not None and t is not None and t < since:
                a["before"] += 1
                continue
            if isinstance(p["ts"], str):
                a["start"], a["end"] = min(a["start"] or p["ts"], p["ts"]), max(a["end"] or p["ts"], p["ts"])
            if "compact" in p:
                a["compacts"].append(p["compact"])
            if p.get("text") and a["prompt"] is None:
                a["prompt"] = p["text"]
            for tid in p.get("errors", []):
                a["errors"][a["tool_ids"].get(tid, "unknown")] += 1
            for tid, name, shell in p.get("tools", []):
                if tid not in a["tool_ids"]:
                    a["tool_ids"][tid] = name
                    a["tools"][name] += 1
                    a["shell"] += [shell] if isinstance(shell, str) else []
            a["requested"] = a["requested"] or p.get("requested")
            if "call" not in p or p["call"][0] and p["call"][0] in seen:      # no id: the line is its own message
                continue
            cid, model, u = p["call"]
            seen.add(cid)
            if isinstance(model, str) and model.startswith("<"):     # "<synthetic>": written by the harness itself
                continue
            add(a["usage"], u)
            a["served"].update([model] if isinstance(model, str) else [])
            a["calls"] += 1
            a["peak"] = max(a["peak"], sum(u[k] or 0 for k in ("input", "cache_read", "cache_write")))
    return a


def rules_in(prompt, rules):
    """The ids of the learned rules a prompt carries: each pasted with its name as graph.py brief gives it."""
    flat = " ".join((prompt or "").split()).lower()
    return sorted(i for i, name in rules.items() if name and " ".join(name.split()).lower() in flat)


WORD = r"""(?:\\.|'[^']*'|"(?:\\.|[^"\\])*"|[^\s;|&()`'"\\<>])+"""        # a shell word, quoted parts included
SHELL = re.compile(rf"""[^\S\n]+|\#[^\n]*|\d*(?:&>>?|[<>]{{1,3}}[&|]?)[^\S\n]*(?:{WORD})?        # blanks, a comment, a redirection
                        |(?P<end>[;\n|&()`]+)|(?P<word>{WORD})|.""", re.X | re.S)
HEREDOC = re.compile(r"(?<!<)<<-?[ \t]*['\"\\]?([A-Za-z_][\w.-]*)")
# what may stand before a tool's path when the tool is run: a keyword, a variable, a wrapper, python or a shell, their options
LEAD = re.compile(r"[A-Za-z_]\w*=.*|if|then|elif|else|while|until|do|!|\{|time|env|nohup|exec|nice|timeout|xargs|\{\}"
                  r"|-(?![cm]?$).*|[\d.]+[smhd]?|(?:.*/)?(?:python[\d.]*|bash|sh|zsh)", re.S)


@functools.lru_cache(None)
def engine_tools():
    """{tool: its sub-commands}, as the tools name them: the usage lines in their text and their cmd_ functions."""
    d, tools = os.path.join(paths.ENGINE, "tools"), {}
    for f in os.listdir(d):
        if f.endswith((".py", ".sh")):
            text = open(os.path.join(d, f), encoding="utf-8").read()
            found = re.findall(rf"tools/{re.escape(f)} ([a-z][a-z-]*)(?![\w/.-])|^def cmd_(\w+)", text, re.M)
            tools[f] = {(usage or cmd).replace("_", "-") for usage, cmd in found}
    return tools


def commands(text):
    """The engine tools a shell text runs, each as "<tool> <sub-command>", or "<tool>" when the word there is none of its
    sub-commands. Only what stands where a command stands: not a tool named in an argument, a quoted string or a heredoc."""
    lines, kept, until, found, words = text.split("\n"), [], [], [], []
    ends = {x.lstrip("\t") for x in lines}
    for line in lines:
        if until:                   # inside a heredoc
            until = until[line.lstrip("\t") == until[0]:]
        else:
            kept.append(line)
            until = [x for x in HEREDOC.findall(line) if x in ends]
    for m in SHELL.finditer("\n".join(kept).replace("\\\n", "") + "\n"):
        if m["word"]:
            words.append(re.sub(r"""\\(.)|['"]""", r"\1", m["word"], flags=re.S))
        elif m["end"]:
            i = next((i for i, w in enumerate(words) if not LEAD.fullmatch(w)), None)
            folder, _, tool = ("" if i is None else words[i]).rpartition("/")
            if tool in engine_tools() and os.path.basename(folder) in ("tools", ".", ""):
                subs, rest = engine_tools()[tool], words[i + 1:i + 7]
                while rest and rest[0].startswith("-"):      # an option before the sub-command, and its value (--as reporter)
                    rest = rest[1 if rest[1:] and (rest[1] in subs or rest[1].startswith("-")) else 2:]
                found.append(f"{tool} {rest[0]}" if rest and rest[0] in subs else tool)
            words = []
    return found


def ran(agents):
    """{role: {"graph.py brief": times}} over the run's agents."""
    roles = collections.defaultdict(collections.Counter)
    for a in agents:
        roles[a["role"]].update(c for text in a["shell"] for c in commands(text))
    return {r: dict(sorted(n.items())) for r, n in roles.items()}


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest() if text else None


def engine():
    if paths.REPLAY and isinstance(paths.REPLAY.get("engine"), dict):     # a replay's engine/ is a copy without .git
        e = paths.REPLAY["engine"]
        return {"version": e.get("version"), "sha": e.get("commit")}
    git = lambda *a: subprocess.run(["git", "-C", paths.ENGINE, *a], capture_output=True, text=True,
                                    timeout=10).stdout.strip() or None
    try:
        return {"version": git("describe", "--tags", "--always"), "sha": git("rev-parse", "HEAD")}
    except Exception:
        return {"version": None, "sha": None}


def compactions(s, since=None):
    hooked = os.path.join(paths.WORK, "compactions.jsonl")
    hooked = open(hooked, encoding="utf-8").read().splitlines() if os.path.exists(hooked) else []
    def ours(r):      # a broken line is skipped
        try:
            o = json.loads(r)
            return o.get("session_id") == s["session_id"] and (since is None or (epoch(o.get("at")) or 0) >= since)
        except (ValueError, AttributeError):
            return False
    by_hook = [r for r in hooked if ours(r)]
    return {"count": len(by_hook) if by_hook else len(s["compacts"]), "source": "hook" if by_hook else "transcript",
            "pre_tokens": [c[1] for c in s["compacts"]]}


def manifest(s, eng, since=None):
    try:
        import graph
        rules = {i: n.get("name") for i, n in graph.load()[0].items() if n.get("type") == "Rule"}
    except Exception:      # no readable graph: which rules went out is unknown, not none
        rules = None
    roles, total, tool_errors = {}, {}, collections.Counter()
    for a in s["agents"][1:]:
        a["rules"] = rules_in(a["prompt"], rules) if rules is not None else None
    for a in s["agents"]:
        r = roles.setdefault(a["role"], {"agents": 0, "requested": set(), "served": set(), "tokens": {},
                                         "peak_context_tokens": 0, "prompt_sha256": [], "tools": collections.Counter()})
        r["agents"] += 1
        r["requested"].update([a["requested"]] if a["requested"] else [])
        r["served"] |= a["served"]
        add(r["tokens"], a["usage"])
        add(total, a["usage"])
        r["peak_context_tokens"] = max(r["peak_context_tokens"], a["peak"])
        r["prompt_sha256"] += [sha(a["prompt"])] if a["prompt"] else []
        r["tools"].update(a["tools"])
        tool_errors.update(a["errors"])
    for r in roles.values():
        r["requested"], r["served"], r["tools"] = sorted(r["requested"]), sorted(r["served"]), dict(sorted(r["tools"].items()))
    main = s["agents"][0]
    return {"ok": True, "schema": SCHEMA, "harness": {k: s["harness"][k] for k in ("name", "version")}, "engine": eng,
            "start": main["start"], "end": main["end"],
            "tokens": {**{k: total.get(k) for k in TOKENS}, "input_excludes_cache": True,
                       "messages": sum(a["calls"] for a in s["agents"])},
            "roles": roles, "commands": soft(ran, s["agents"]), "subagents": len(s["agents"]) - 1, "compactions": compactions(s, since),
            "rules": {a["id"]: {"description": a["description"], "rules": a["rules"]} for a in s["agents"][1:]},
            "failures": {"tool_errors": dict(tool_errors),
                         "unfinished_agents": [a["description"] or a["id"] for a in s["agents"][1:] if a["finished"] is False],
                         "finish_unknown": [a["description"] or a["id"] for a in s["agents"][1:] if a["finished"] is None]},
            **({"session_started_before_run": True} if s["started_before_run"] else {})}


def nanos(ts):
    try:
        d = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return str(round(d.timestamp() * 1000) * 1_000_000)
    except (AttributeError, ValueError):
        return "0"


def otlp(attrs):
    """{key: value} -> OTLP/JSON attributes; None (unknown) is left out."""
    kind = lambda v: {"boolValue": v} if isinstance(v, bool) else {"intValue": str(v)} if isinstance(v, int) \
        else {"stringValue": str(v)}
    return [{"key": k, "value": kind(v)} for k, v in attrs.items() if v is not None]


def trace(s, eng, run):
    """One TracesData: the run's agents as spans, W3C-length ids derived from the session (stable on a re-run)."""
    tid = hashlib.sha256(s["session_id"].encode()).hexdigest()[:32]
    sid = lambda a: hashlib.sha256(f"{tid}:{a}".encode()).hexdigest()[:16]
    common = {"mf.schema": SCHEMA, "mf.engine.version": eng["version"], "mf.harness.name": s["harness"]["name"],
              "mf.harness.version": s["harness"]["version"]}
    spans = []
    for a in s["agents"]:
        u = a["usage"]
        attrs = {"gen_ai.operation.name": "invoke_agent", "gen_ai.provider.name": s["harness"]["provider"],
                 "gen_ai.request.model": a["requested"], "gen_ai.agent.name": a["role"], "mf.agent.type": a["name"],
                 "gen_ai.usage.input_tokens": u.get("input"), "gen_ai.usage.output_tokens": u.get("output"),
                 **common, "mf.role": a["role"], "mf.agent.description": a["description"], "mf.model.served": ",".join(sorted(a["served"])) or None,
                 "mf.usage.input_includes_cache": False,
                 "mf.usage.cache_read_tokens": u.get("cache_read"), "mf.usage.cache_write_tokens": u.get("cache_write"),
                 "mf.usage.reasoning_tokens": u.get("reasoning"),
                 "mf.tools": json.dumps(dict(sorted(a["tools"].items()))), "mf.prompt.sha256": sha(a["prompt"]),
                 "mf.rules": ",".join(a["rules"]) if a.get("rules") is not None else None}
        span = {"traceId": tid, "spanId": sid(a["id"]),
                "name": f"mf.run {run}" if a["parent"] is None else f"invoke_agent {a['role']}", "kind": 1,
                "startTimeUnixNano": nanos(a["start"]), "endTimeUnixNano": nanos(a["end"]), "attributes": otlp(attrs)}
        if a["parent"] is not None:
            span["parentSpanId"] = sid(a["parent"])
        spans.append(span)
    resource = otlp({"service.name": "morning-fold", "service.version": eng["version"], "mf.engine.sha": eng["sha"],
                     "mf.run": run, **common})
    return {"resourceSpans": [{"resource": {"attributes": resource},
                               "scopeSpans": [{"scope": {"name": "mf.usage", "version": str(SCHEMA)}, "spans": spans}]}]}


def write_trace(td, run):
    """traces/<run>.jsonl: this run's line replaces an earlier line of the same trace."""
    p = os.path.join(paths.HOME, "traces", run + ".jsonl")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tid = td["resourceSpans"][0]["scopeSpans"][0]["spans"][0]["traceId"]
    old = open(p, encoding="utf-8").read().splitlines() if os.path.exists(p) else []
    lines = [x for x in old if f'"traceId": "{tid}"' not in x] + [json.dumps(td, ensure_ascii=False)]
    open(p, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return os.path.relpath(p, paths.HOME)


def soft(f, *args):
    try:
        return f(*args)
    except Exception as e:      # this part of the record says why it is missing; the rest is kept
        return {"ok": False, "reason": f"{type(e).__name__}: {e}"}


def fresh(path, since):
    """A work-dir file written during this run (an older one is yesterday's)."""
    return os.path.isfile(path) and (since is None or os.path.getmtime(path) >= since)


PUBLISHED = ("issue.html", "week.html", "week.json", "pages.html", "draft.md", "draft-2.md", "audio-script.md",
             os.path.join("widget", "data.json"))


def canary_alarm(date, since):
    """The one alarm the base layer always raises: a canary of the paper's private material (data/canaries.json) in
    what the run wrote to publish (issues/<date>.json and this run's pages, drafts, audio script and widget data in the
    work dir).
    {file: [canary numbers]}, never a canary itself; empty when none."""
    paths.canaries()          # an unreadable file raises even when the run wrote nothing to check
    files = [os.path.join(paths.HOME, "issues", date + ".json")] + \
        [f for f in (os.path.join(paths.WORK, x) for x in PUBLISHED) if fresh(f, since)]
    hits = {os.path.relpath(f, paths.HOME): paths.canary_hits(open(f, encoding="utf-8", errors="replace").read())
            for f in files if os.path.isfile(f)}
    return {f: k for f, k in hits.items() if k}


def rival(date, since):
    """The lead story's My read before the rival read (.work/my_read_before.txt) and as published
    (issues/<date>.json, the first story): hashes, and whether it changed (null when either is missing)."""
    norm = lambda t: " ".join(t.split()) or None if isinstance(t, str) else None
    b = os.path.join(paths.WORK, "my_read_before.txt")
    before = norm(open(b, encoding="utf-8").read()) if fresh(b, since) else None
    try:
        after = norm(json.load(open(os.path.join(paths.HOME, "issues", date + ".json"), encoding="utf-8"))["stories"][0]["my_read"])
    except (OSError, ValueError, LookupError, TypeError):
        after = None
    return {"before_sha256": sha(before), "after_sha256": sha(after),
            "changed": before != after if before and after else None}


def joined(log, date, s, since):
    """Each printed story and In brief item (issues/<date>.json, `id` and `from`) with the sub-agent and model behind it
    and the desk-check fixes and rival objections the run log records for it; each refused quote (<work>/refusals.jsonl)
    with the reporter batch that read its item and the printed item built on it. A link the records don't give is null."""
    lst = lambda v: v if isinstance(v, list) else [v] if isinstance(v, dict) else []
    agents = s["agents"] if s and s.get("ok") else []
    def who(desc):
        hit = [a for a in agents if (a["description"] or a["role"]) == desc] if desc else []
        if len(hit) != 1:       # nobody or several by that description: unknown, never a guess
            return None, None
        return hit[0]["id"], ",".join(sorted(hit[0]["served"])) or hit[0]["requested"]
    iss = json.load(open(os.path.join(paths.HOME, "issues", date + ".json"), encoding="utf-8"))
    cands = {c.get("id"): c for c in lst(log.get("candidates")) if isinstance(c, dict) and c.get("id")}
    printed = []
    for it in [x for x in lst(iss.get("stories")) + lst(iss.get("in_brief")) if isinstance(x, dict)]:
        f = it.get("from") if isinstance(it.get("from"), dict) else {}
        aid, model = who(f.get("agent"))
        printed.append({"id": it.get("id"), "candidate": f.get("candidate"), "agent": f.get("agent"), "agent_id": aid,
                        "model": model, **{k: sum(1 for r in lst(log.get(k)) if isinstance(r, dict) and r.get("item") == it.get("id"))
                                           if it.get("id") else None for k in ("desk_check", "rival_read")}})
    batch = {i: b.get("agent") for b in lst(log.get("reporters")) if isinstance(b, dict)
             for i in lst(b.get("items")) if isinstance(i, str)}
    built = {i: p["id"] for p in printed for i in lst((cands.get(p["candidate"]) or {}).get("items")) if isinstance(i, str)}
    rp, refusals = os.path.join(paths.WORK, "refusals.jsonl"), []
    for line in open(rp, encoding="utf-8").read().splitlines() if fresh(rp, since) else []:
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if isinstance(r, dict) and (since is None or (epoch(r.get("at")) or 0) >= since):
            refusals.append({"item": r.get("item"), "source": r.get("source"), "agent": batch.get(r.get("item")),
                             "printed": built.get(r.get("item"))})
    return {"printed": printed, "refusals": refusals}


def checks(date):
    """lint.py's fixed checks of the issue as published (issues/<date>.json): findings by item, counts, errors."""
    import lint
    iss = json.load(open(os.path.join(paths.HOME, "issues", date + ".json"), encoding="utf-8"))
    return lint.report(lint.lint_issue({"date": date, **iss} if isinstance(iss, dict) else {"date": date}))


def keep_inputs(run, since):
    """Gzips this run's replay inputs from the work dir into runs/<run>-inputs/ (a file older than the run is
    yesterday's and stays behind). Returns {file: bytes kept}."""
    kept, d = {}, os.path.join(paths.HOME, "runs", run + "-inputs")
    for name in INPUTS:
        src = os.path.join(paths.WORK, name)
        if fresh(src, since):
            os.makedirs(d, exist_ok=True)
            data = gzip.compress(open(src, "rb").read(), 9, mtime=0)
            open(os.path.join(d, name + ".gz"), "wb").write(data)
            kept[os.path.relpath(os.path.join(d, name + ".gz"), paths.HOME)] = len(data)
    return kept


def default_transcript():
    """(path, source): this session's own transcript by $CLAUDE_CODE_SESSION_ID, else the project's newest."""
    d = os.path.join(os.path.expanduser("~/.claude/projects"), os.path.abspath(paths.HOME).replace("/", "-").replace(".", "-"))
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID")
    if sid:      # the project folder's name may be spelled otherwise (a path with "_" or spaces): any project's
        own = [os.path.join(d, sid + ".jsonl")] + glob.glob(os.path.join(os.path.dirname(d), "*", glob.escape(sid) + ".jsonl"))
        own = [p for p in own if os.path.isfile(p)]
        if own:
            return own[0], "session_id"
    found = glob.glob(os.path.join(d, "*.jsonl"))
    if not found:
        raise FileNotFoundError(f"no transcript in {d}")
    return max(found, key=os.path.getmtime), "newest"


def opt(args, name):
    if name not in args:
        return None
    i = args.index(name) + 1
    if i >= len(args) or args[i].startswith("--"):
        raise ValueError(f"{name} needs a value")
    return args[i]


def run_start(log):
    """The run's start: the run log's `start`, else when the session-start hook wrote .work/session_start.json."""
    try:
        t = epoch(json.load(open(log, encoding="utf-8")).get("start"))
        if t is not None:
            return t
    except Exception:
        pass
    p = os.path.join(paths.WORK, "session_start.json")
    return os.path.getmtime(p) if os.path.exists(p) else None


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
        log, path = opt(args, "--into"), opt(args, "--transcript")
    except ValueError as e:
        return print(json.dumps({"ok": False, "reason": str(e)}))
    run = os.path.basename(log)[:-5] if log and log.endswith(".json") else None
    # a replay's writes carry its frozen clock (graph.now): count from the replayed run's start, not the real one
    since = (epoch(paths.REPLAY.get("now")) if paths.REPLAY else run_start(log)) if log else None
    s = None
    try:
        path, source = (path, "arg") if path else default_transcript()
        s = session(path, since)
        out = {**manifest(s, engine(), since), "transcript_source": source} if s["ok"] else s
    except Exception as e:   # the run log gets a reason, the run goes on
        out = {"ok": False, "reason": f"{type(e).__name__}: {e}"}
    if log:
        try:
            d = json.load(open(log, encoding="utf-8"))
            if out["ok"] and run and paths.cfg("run_telemetry") == "full":
                out["trace"] = soft(lambda: write_trace(trace(s, out["engine"], run), run))
            if run:
                out["inputs"] = soft(keep_inputs, run, since)
            try:
                leak = run and canary_alarm(run[:10], since)
                out.update({"alarms": [{"alarm": "canary", "where": leak}]} if leak else {})
            except Exception as e:       # a check that could not run checked nothing: that is an alarm too
                out["alarms"] = [{"alarm": "canaries unreadable" if isinstance(e, ValueError) else "canary check failed",
                                  "reason": str(e)}]
            if run and run.endswith("-issue"):
                out["rival"] = soft(rival, run[:10], since)
                out["items"] = soft(joined, d, run[:10], s, since)
                out["checks"] = soft(checks, run[:10])
            d["manifest"] = out
            open(log, "w", encoding="utf-8").write(json.dumps(d, indent=1, ensure_ascii=False) + "\n")
        except Exception as e:
            out = {"ok": False, "reason": f"run log {log}: {type(e).__name__}: {e}"}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    if "-h" in sys.argv or "--help" in sys.argv:
        sys.exit(__doc__)
    main(sys.argv[1:])
