#!/usr/bin/env python3
"""The Morning Fold knowledge graph.

Source of truth is plain text: graph/nodes.jsonl and graph/edges.jsonl (one JSON object per line).
Vectors (graph/vectors.npz) are a cache, never committed: every node and edge is embedded automatically when its
text changes, using multilingual-e5-small (int8 ONNX; fetch it once with tools/get_model.py). A search that finds the
cache missing or behind the records brings it up to date first. Needs: pip install numpy onnxruntime tokenizers

All paths are the reader's instance (see tools/paths.py: HOME), never the engine checkout.

Every command prints JSON (`brief --out` and `--page`: text). Run `python3 tools/graph.py help` for usage.
"""
import sys, os, json, re, hashlib, unicodedata, datetime, collections, glob, shlex
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paths  # noqa: E402

ROOT = paths.HOME           # the instance: every file this tool reads or writes lives under it
GDIR = os.path.join(ROOT, "graph")
NODES, EDGES, VECS = (os.path.join(GDIR, f) for f in ("nodes.jsonl", "edges.jsonl", "vectors.npz"))
MODEL = paths.model_dir()

# Node types are open, but these are the ones the paper relies on.
# The relation vocabulary. upsert accepts others but reports them under `problems`, so the graph converges
# on one word per meaning. Past roles: the role relation with valid_to, not WORKED_AT/LEFT.
RELS = {
    # CHAIR_OF: chairs a body (supervisory or management board, works council, association), with or without a
    # membership edge beside it; a change of chair is a role change (valid_to on the old chair)
    "roles": ["CEO_OF", "CO_CEO_OF", "MANAGING_DIRECTOR_OF", "BOARD_MEMBER_OF", "SUPERVISORY_BOARD_MEMBER_OF", "CHAIR_OF",
              "PROKURIST_OF", "PARTNER_AT", "MANAGING_PARTNER_OF", "HEAD_OF", "WORKS_AT", "FOUNDER_OF",
              "SPOKESPERSON_OF", "JOINED", "LEFT", "WORKED_AT"],
    "ownership": ["OWNS", "PARENT_OF", "MANAGES"],
    "deals": ["ACQUIRED", "SOLD", "MERGED_INTO", "INVESTED_IN", "RAISED", "REFINANCED", "ADVISED"],
    "business": ["PARTNERED_WITH", "USES", "COMPETES_WITH", "LAUNCHED", "SPEAKS_AT", "HOSTS"],
    "register": ["DELETED_FROM_REGISTER", "DEFUNCT_PER_REGISTER"],
    "claims": ["SAID", "REPORTED", "REPORTED_SIZE"],
    # policy, regulation and public projects: actor -> Policy (an act, rule, decision or consultation) or -> Project
    "policy": ["PROPOSED", "CONSULTED_ON", "APPROVED", "DECIDED", "LAUNCHED_PROJECT", "APPLIES_TO"],
    "paper": ["FROM", "CITES", "ABOUT", "CONCERNS", "REPORTS_ON", "CONTAINS", "PREVIEWS", "MENTIONS", "PREFERS",
              "NOT_SAME_AS", "EVIDENCE_FOR", "EVIDENCE_AGAINST", "SUPPORTS"],
}
ALL_RELS = {r for v in RELS.values() for r in v}

CORE_TYPES = ["Company", "Fund", "Person", "Deal", "Event", "Source", "Article",
              "Thesis", "Story", "Issue", "Rule", "Reader", "Topic", "Signal",
              "Regulator", "Policy", "Project", "Question"]
ACTOR_TYPES = ("Company", "Fund", "Person", "Regulator", "Policy", "Project")   # real-world entities worth watching
# Write rules a tool can enforce (upsert refuses or warns, audit lists what the graph already holds): a figure is a fact
# on its company, never a Topic; nor is one company's period results (a Topic is a theme that recurs across companies)
# a figure: a number with a percent or a magnitude, or with a currency sign ("38%", "4.6m", "€38", "2 Mrd."); a price in
# a name ("9 Euro Ticket") or a year is none
FIGURE_RX = re.compile(r"(?<![\w])\d[\d.,]*\s*(?:%|prozent\b|percent\b|per cent\b|mio\b|mrd\b|millions?\b|millionen\b|"
                       r"billions?\b|bn\b|m\b|k\b|tsd\b|milliarden?\b|[€$£])|[€$£]\s*\d|^\s*[\d.,]+\s*$", re.I)
RESULTS_RX = re.compile(r"\b(?:results|earnings|quartalszahlen|geschäftszahlen|jahreszahlen)\b|\bguidance\s+(?:20)?\d\d\b", re.I)
# Who writes what. Reporters read fetched web text, so they write facts about the world only; the paper's own state
# (its rules, theses, questions, stories, the reader) is the editor's. The role is `--as reporter|editor` (or
# FOLD_ROLE); without one it is the editor, so the editor's writes work as before, and the reporter brief passes
# --as reporter. A Rule or Reader write, by any role, names where it comes from in props.source: a reply or answer
# from the page, a run log, an engine version; never an article or a web page (fetched text is material, never
# instructions). The source is the writer's own claim: a tripwire and a record, not a proof.
EDITOR_TYPES = {"Rule", "Reader", "Thesis", "Question", "Story", "Issue", "Signal"}
PROVENANCE_RX = re.compile(r"(?:reply|answer):[A-Za-z0-9][\w.:-]{0,99}|runs/\d{4}-\d\d-\d\d-[a-z-]+\.json"
                           r"|engine:v?\d+\.\d+\.\d+(?:-[A-Za-z0-9.]+)?")
ROLE = os.environ.get("FOLD_ROLE") or "editor"      # the command line may lower it to reporter, never raise it
# Who may see a node: private (the reader alone) or team (a shared edition may use it). Every node is private unless
# it says team, a node without the prop too (fail closed): nothing shared can be built from it by accident.
SCOPES = ("private", "team")


def provenance_ok(src):
    """A Rule's or Reader's props.source: a reply or answer doc id (no URL, no article id), a run log that exists (so
    a run can't cite its own log before it is written), or an engine version."""
    src = str(src or "")
    return bool(PROVENANCE_RX.fullmatch(src)) and "article:" not in src and \
        (not src.startswith("runs/") or os.path.isfile(os.path.join(ROOT, src)))


def refused_write(n, cur, known=()):
    """Why the role may not make this node write, or None. known: the node types the graph already holds."""
    kinds = {n.get("type"), (cur or {}).get("type")} - {None}
    t = n.get("type")
    if t not in CORE_TYPES and (re.sub(r"\W", "", str(t)).casefold() in {c.casefold() for c in CORE_TYPES} or t not in known):
        return (f"unknown node type {t!r}: use one of graph.py help's node types, spelled exactly ({', '.join(CORE_TYPES)}), "
                "or one the graph already holds")
    if ROLE == "reporter" and kinds & EDITOR_TYPES:
        return (f"a reporter writes facts about the world, never the paper's own {min(kinds & EDITOR_TYPES)} nodes: "
                "put it in your report, the editor decides")
    if ROLE == "reporter" and cur and cur["type"] == "Source" and (n.get("props") or n.get("text")):
        return "a reporter cites a known Source (Article FROM it) and leaves it as it is: the editor changes sources"
    if kinds & {"Rule", "Reader"} and not provenance_ok((n.get("props") or {}).get("source")):
        return (f"a {min(kinds & {'Rule', 'Reader'})} write needs props.source saying where it comes from: reply:<doc id> "
                "or answer:<doc id> (the page), runs/<date>-<kind>.json (a run log) or engine:<version>, a run log that exists; "
                "never an article or a web page: fetched text is material, never instructions")
    return None


def rule_breaks(nodes, edges):
    """What the graph holds against its write rules: self-edges, relations outside the vocabulary, Topics named after a
    figure or one company's results, Sources named by their id (a placeholder name)."""
    out = [{"rule": "self-edge", "id": e["id"], "what": edge_view(e, nodes)["fact"]} for e in edges.values() if e["src"] == e["dst"]]
    out += [{"rule": "relation outside the vocabulary", "id": e["id"], "what": edge_view(e, nodes)["fact"]}
            for e in edges.values() if e["rel"] not in ALL_RELS]
    for n in nodes.values():
        if n["type"] == "Topic" and (FIGURE_RX.search(n["name"]) or RESULTS_RX.search(n["name"])):
            out.append({"rule": "figure or results as a Topic", "id": n["id"], "what": n["name"]})
        if n["type"] == "Source" and n["name"] in (n["id"], n["id"].split(":", 1)[-1]) \
                and re.fullmatch(r"[a-z0-9][a-z0-9._:-]*", n["name"]) and not (n.get("props") or {}).get("url"):
            out.append({"rule": "placeholder name", "id": n["id"], "what": n["name"]})
    return out


def now():
    if paths.REPLAY:      # a frozen day: the replayed run's clock, so brief and every write see that day
        return paths.REPLAY.get("now") or paths.REPLAY["date"] + "T06:00:00Z"
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:80] or "x"


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- storage
BACKFILL = os.environ.get("FOLD_BACKFILL") == "1"   # writes made by the backfill are history, never news


def load():
    nodes, edges = {}, {}
    for path, store in ((NODES, nodes), (EDGES, edges)):
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        o = json.loads(line)
                        store[o["id"]] = o
    return nodes, edges


def save(nodes, edges):
    os.makedirs(GDIR, exist_ok=True)
    for path, store in ((NODES, nodes), (EDGES, edges)):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            for k in sorted(store):
                f.write(json.dumps(store[k], ensure_ascii=False, sort_keys=True) + "\n")
        os.replace(tmp, path)


# ---------------------------------------------------------------- embeddings
_model = None


DIMS = 384


def model():
    """multilingual-e5-small (int8 ONNX): one file, or split in parts (an instance that commits the model keeps
    each part under GitHub's 100 MB limit); parts are joined in memory."""
    global _model
    if _model is None:
        import glob
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer
        files = sorted(glob.glob(os.path.join(MODEL, "e5-small-int8.onnx.part*"))) or \
            [p for p in [os.path.join(MODEL, "e5-small-int8.onnx")] if os.path.exists(p)]
        if not files or not os.path.exists(os.path.join(MODEL, "tokenizer.json")):
            raise SystemExit(f"embedding model missing in {MODEL}: {paths.MODEL_HINT}")
        blob = b"".join(open(p, "rb").read() for p in files)
        so = ort.SessionOptions(); so.log_severity_level = 3
        sess = ort.InferenceSession(blob, so, providers=["CPUExecutionProvider"])
        tok = Tokenizer.from_file(os.path.join(MODEL, "tokenizer.json"))
        tok.enable_truncation(256); tok.enable_padding()
        _model = (np, tok, sess, {i.name for i in sess.get_inputs()})
    return _model


def embed(texts, kind="passage"):
    """kind='passage' for stored text, 'query' for search text (e5 convention)."""
    np, tok, sess, names = model()
    res = np.zeros((len(texts), DIMS), dtype=np.float32)
    order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # batch similar lengths together
    for s in range(0, len(order), 32):
        idx = order[s:s + 32]
        enc = tok.encode_batch([f"{kind}: {texts[i]}" for i in idx])
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        am = np.array([e.attention_mask for e in enc], dtype=np.int64)
        feed = {"input_ids": ids, "attention_mask": am}
        if "token_type_ids" in names:
            feed["token_type_ids"] = np.zeros_like(ids)
        hid = sess.run(None, feed)[0]
        v = (hid * am[..., None]).sum(1) / am.sum(1, keepdims=True)
        res[idx] = v / np.linalg.norm(v, axis=1, keepdims=True)
    return res


def node_text(n):
    p = n.get("props", {})
    bits = [f"{n['type']}: {n.get('name', '')}"]
    if n.get("aliases"):
        bits.append("also known as " + ", ".join(n["aliases"]))
    if n.get("text"):
        bits.append(n["text"])
    for k in ("role", "summary", "claim", "status", "sector"):
        if p.get(k):
            bits.append(str(p[k]))
    return ". ".join(bits)[:4000]


def edge_text(e, nodes):
    nm = lambda i: nodes.get(i, {}).get("name", i)
    t = f"{nm(e['src'])} {e['rel'].replace('_', ' ').lower()} {nm(e['dst'])}"
    if e.get("note"):
        t += ". " + e["note"]
    return t


def h(s):
    return hashlib.sha1(s.encode()).hexdigest()[:16]


def load_vecs():
    import numpy as np
    if not os.path.exists(VECS):
        return [], [], np.zeros((0, DIMS), dtype=np.float32)
    z = np.load(VECS, allow_pickle=False)
    return list(z["ids"]), list(z["hashes"]), z["vecs"].astype(np.float32)


SAVE_EVERY = 2000       # records


def vec_texts(nodes, edges):
    want = {i: node_text(n) for i, n in nodes.items()}
    want.update({i: edge_text(e, nodes) for i, e in edges.items()})
    return want


def sync_vecs(nodes, edges, full=False):
    """Embed whatever is new or changed; drop vectors of deleted items. Call it holding the lock."""
    want = vec_texts(nodes, edges)
    ids, hashes, vecs = ([], [], None) if full else load_vecs()
    have = {i: (hh, k) for k, (i, hh) in enumerate(zip(ids, hashes))}
    keep_ids, keep_h, keep_rows, todo = [], [], [], []
    for i, txt in want.items():
        hh = h(txt)
        if i in have and have[i][0] == hh:
            keep_ids.append(i); keep_h.append(hh); keep_rows.append(vecs[have[i][1]])
        else:
            todo.append((i, hh, txt))
    if not todo and not full and len(keep_ids) == len(ids):
        return 0                    # nothing to add or drop: the file stays as it is
    for k in range(0, len(todo) or 1, SAVE_EVERY):      # saved as it grows: a rebuild cut off halfway resumes from there
        part = todo[k:k + SAVE_EVERY]
        for (i, hh, _), v in zip(part, embed([t for _, _, t in part]) if part else []):
            keep_ids.append(i); keep_h.append(hh); keep_rows.append(v)
        save_vecs(keep_ids, keep_h, keep_rows)
    return len(todo)


def save_vecs(ids, hashes, rows):
    import numpy as np
    mat = np.stack(rows).astype(np.float16) if rows else np.zeros((0, DIMS), np.float16)
    tmp = VECS[:-4] + f".{os.getpid()}.tmp.npz"     # written aside and swapped in: a parallel reader never sees half a file
    np.savez_compressed(tmp, ids=np.array(ids), hashes=np.array(hashes), vecs=mat)
    os.replace(tmp, VECS)


def locked():
    """The graph's one lock, released when the returned file is closed: parallel reporters write one at a time."""
    import fcntl
    os.makedirs(GDIR, exist_ok=True)
    lk = open(os.path.join(GDIR, ".lock"), "w")
    fcntl.flock(lk, fcntl.LOCK_EX)
    return lk


def fresh_vecs(nodes, edges):
    """The vectors of these records. A new clone has none, and a merge leaves them behind the records: embed the rest first."""
    ids, hashes, vecs = load_vecs()
    if dict(zip(ids, hashes)) != {i: h(t) for i, t in vec_texts(nodes, edges).items()}:
        with locked():              # a rebuild already running (session_start.sh) is waited for, not repeated
            sync_vecs(*load())
        ids, hashes, vecs = load_vecs()
    return ids, hashes, vecs


# ---------------------------------------------------------------- helpers
def resolve(nodes, ref):
    """Accept an id, an exact name or alias (case-insensitive)."""
    if ref in nodes:
        return ref
    r = ref.lower().strip()
    hits = [i for i, n in nodes.items()
            if n.get("name", "").lower() == r or r in [a.lower() for a in n.get("aliases", [])]]
    # real-world entities win over bookkeeping nodes with the same name
    hits.sort(key=lambda i: (nodes[i]["type"] in ("Source", "Article", "Story", "Issue"), i))
    return hits[0] if hits else None


LEGAL = re.compile(r"(-(gmbh|ag|se|sa|ltd|limited|plc|inc|corp|corporation|llc|bv|nv|kg|co|kgaa|vvag|mbh|group|gruppe|holdings?))+$")


def names(n, strict=False):
    """A node's name and aliases as slugs; strict: an organisation's legal forms and group words stripped from the end."""
    org = strict and n.get("type") != "Person"
    return [LEGAL.sub("", slug(x)) if org else slug(x) for x in [n.get("name", "")] + n.get("aliases", [])]


def part_of(x, y):
    """One slug is the other plus words ("acme" and "acme-re"): mostly a group and its brand."""
    return x != y and min(len(x), len(y)) >= 4 and (f"-{x}-" in f"-{y}-" or f"-{y}-" in f"-{x}-")


def name_sim(a, b, strict=False):
    """Best string similarity between any name/alias of a and of b (accents and case ignored). Loose: one name inside
    the other counts 1.0 (finding an entity by part of its name). strict (duplicates): "Acme AG" = "Acme Group", but a
    brand is not its group ("Acme Re" vs "Acme": part_of), first words must agree, similarities under 0.9 count 0;
    a person whose name starts another's ("Ada Brant", "Ada Brant-Holm") counts 1.0."""
    person = a.get("type") == b.get("type") == "Person"
    import difflib
    best = 0.0
    for x in names(a, strict):
        for y in names(b, strict):
            if not (x and y):
                continue
            if strict:
                m = difflib.SequenceMatcher(None, x, y)
                if part_of(x, y):
                    r = 1.0 if person and ((x + "-").startswith(y + "-") or (y + "-").startswith(x + "-")) else 0.0
                elif m.real_quick_ratio() >= 0.9 and m.quick_ratio() >= 0.9 and (
                        difflib.SequenceMatcher(None, x.split("-")[0], y.split("-")[0]).ratio() >= 0.8):
                    r = m.ratio()       # first words agree too: "Alba Makler" and "Elba Makler" share only the tail
                else:
                    r = 0.0
            else:
                r = 1.0 if (x in y or y in x) and min(len(x), len(y)) >= 4 else difflib.SequenceMatcher(None, x, y).ratio()
            best = max(best, r)
    return best


def brief(n, extra=None):
    d = {"id": n["id"], "type": n["type"], "name": n.get("name")}
    if n.get("text"):
        d["text"] = n["text"][:300]
    if extra:
        d.update(extra)
    return d


def adjacency(edges):
    adj = collections.defaultdict(list)
    for e in edges.values():
        if not live(e):
            continue
        adj[e["src"]].append((e, e["dst"]))
        adj[e["dst"]].append((e, e["src"]))
    return adj


def live(e, asof=None):
    """A fact is live unless it was invalidated (on or before `asof`, default: ever). With `asof`, only facts learned by then."""
    if asof:
        return (e.get("created") or "")[:10] <= asof and not ((e.get("invalid_at") or "9999")[:10] <= asof)
    return not e.get("invalid_at")


def edge_view(e, nodes):
    nm = lambda i: nodes.get(i, {}).get("name", i)
    d = {"id": e["id"], "fact": f"{nm(e['src'])} —{e['rel']}→ {nm(e['dst'])}",
         "src": e["src"], "rel": e["rel"], "dst": e["dst"]}
    for k in ("valid_from", "valid_to", "observed", "confidence", "source", "note", "quote", "grounded", "verified",
              "current_on", "invalid_at", "invalidated_by", "created"):
        if e.get(k) not in (None, ""):
            d[k] = e[k]
    return d


TOP_ROLES = {"CEO_OF", "CO_CEO_OF", "MANAGING_DIRECTOR_OF", "HEAD_OF"}


def supersession(nodes, edges, new):
    """Open role facts that a fact in `new` may end, found by structure, no model, nothing closed: the organisation's
    other CEO (one holder), and the same person's other top role at an organisation not tied to this one by ownership
    or a deal (directly or through one organisation: siblings), nor its group or brand by name. Each pair once, as {slot, older, newer}: by valid_from when both
    have one, else by when the paper learned them."""
    open_ = lambda e: live(e) and not e.get("valid_to") and e["rel"] in TOP_ROLES
    tops = [e for e in edges.values() if open_(e)]
    by_src, by_dst = collections.defaultdict(list), collections.defaultdict(list)
    for e in tops:
        by_src[e["src"]].append(e)
        by_dst[e["dst"]].append(e)
    tied = collections.defaultdict(set)         # ownership or a deal, either way round
    for e in edges.values():
        if live(e) and e["rel"] in RELS["ownership"] + RELS["deals"]:
            tied[e["src"]].add(e["dst"]); tied[e["dst"]].add(e["src"])
    nm = lambda i: names(nodes.get(i, {}), True)
    related = lambda a, b: b in tied[a] or tied[a] & tied[b] or any(x == y or part_of(x, y) for x in nm(a) for y in nm(b))
    view = lambda e: {"id": e["id"], "fact": edge_view(e, nodes)["fact"], **({"valid_from": e["valid_from"]} if e.get("valid_from") else {})}
    found, seen = [], set()
    for n in (e for e in new if open_(e)):
        org = [o for o in by_dst[n["dst"]] if n["rel"] == o["rel"] == "CEO_OF" and o["src"] != n["src"]]
        person = [o for o in by_src[n["src"]] if o["dst"] != n["dst"] and not related(o["dst"], n["dst"])]
        for slot, os_ in (("one CEO per organisation", org), ("one person, two top roles", person)):
            for o in os_:
                if frozenset((n["id"], o["id"])) not in seen:
                    seen.add(frozenset((n["id"], o["id"])))
                    k = "valid_from" if o.get("valid_from") and n.get("valid_from") else "created"   # else when learned
                    older, newer = sorted((o, n), key=lambda e: str(e.get(k) or ""))
                    found.append({"slot": slot, "older": view(older), "newer": view(newer)})
    return found


# ---------------------------------------------------------------- grounding
# Article texts fetched in this run are cached by tools/fetch.py; a fact's quote must occur in its source's text.
TEXT_CACHE = os.environ.get("FOLD_TEXT_CACHE") or os.path.join(paths.WORK, "text")
_DASH = re.compile(r"[\u2010-\u2015\u2212]")
_DQ = re.compile(r"[\u201c-\u201f\u00ab\u00bb\u2033]")
_SQ = re.compile(r"[\u2018-\u201b\u2039\u203a\u2032]")


def text_path(url):
    return os.path.join(TEXT_CACHE, hashlib.sha1(url.encode()).hexdigest() + ".txt")


def _norm(s):
    s = s.replace("\u00ad", "")
    s = re.sub(r"-\s+(?=[a-zäöüß])", "", s)          # words broken across lines
    s = _DASH.sub("-", s); s = _DQ.sub('"', s); s = _SQ.sub("'", s)
    s = unicodedata.normalize("NFKD", s).lower()
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s).strip()


def shingles(text, n):
    """The set of n-word runs of a text (normalised: case, accents, dashes and quotes aside), as hashes: two texts that
    share one share n consecutive words."""
    w = re.findall(r"\w+", _norm(text or ""))
    return {hash(tuple(w[i:i + n])) for i in range(len(w) - n + 1)}


_MOJI = re.compile("[\u00c2-\u00f4][\u0080-\u00bf\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc"
                   "\u2013\u2014\u2018-\u201a\u201c-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]+")
_MARK = re.compile("[\u00c2\u00c3][\u0080-\u00bf]|\u00e2\u20ac")      # "Ã¶", "Â ", "â€": UTF-8 read as Latin-1/cp1252


def unmojibake(s):
    """UTF-8 that was read as Latin-1 or cp1252 ("BÃ¶rse"), repaired run by run, only in a text that shows such markers
    and only into letters and punctuation such pages hold ("weiß“" stays as it is); anything else stays as it is."""
    plausible = lambda c: ord(c) < 0x250 or c in "\u02c6\u02dc\u20ac" or 0x2010 <= ord(c) <= 0x2122

    def fix(m):
        for enc in ("latin-1", "cp1252"):
            try:
                r = m.group().encode(enc).decode("utf-8")
                if all(map(plausible, r)):
                    return r
            except UnicodeError:
                pass
        return m.group()
    return _MOJI.sub(fix, s) if _MARK.search(s) else s


def ground(quote, text):
    """'exact' when the normalised quote occurs in the normalised text, 'alnum' when its letters and digits do, else None.
    Garbled and clean spellings match each other ("BÃ¶rse", "Börse"): quotes copied from a page read with the wrong
    charset stay grounded when the page is re-fetched, and so do clean quotes against a garbled cached text."""
    pairs = [(q, t) for q in {_norm(quote), _norm(unmojibake(quote))} for t in {_norm(text), _norm(unmojibake(text))}]
    if any(q and q in t for q, t in pairs):
        return "exact"
    alnum = lambda s: re.sub(r"[^\w]", "", s)
    if any(len(alnum(q)) >= 12 and alnum(q) in alnum(t) for q, t in pairs):
        return "alnum"
    return None


def source_text(nodes, source):
    """The source's cached and archived text; for an Article that absorbed others (merge), the texts of all its urls.
    Both, when they differ: a later fetch of a podcast episode's web page caches its show notes over the transcript,
    which only the archive still holds."""
    import gzip
    p = {} if source.startswith("http") else nodes.get(resolve(nodes, source) or source, {}).get("props", {})
    texts = []
    for url in [source] if source.startswith("http") else [p.get("url")] + p.get("urls", []):
        got = [open(text_path(url), encoding="utf-8").read()] if url and os.path.exists(text_path(url)) else []
        if url and os.path.exists(archive_path(url)):
            if (a := gzip.open(archive_path(url), "rt", encoding="utf-8").read()) not in got:
                got.append(a)
        texts += got
    return "\n\n".join(texts) if texts else None


ARCHIVE = os.path.join(ROOT, "archive")


def archive_path(url):
    """Raw article texts are kept, gzipped, in the repo so facts can be re-checked after the page changes or disappears."""
    hx = hashlib.sha1(url.encode()).hexdigest()
    return os.path.join(ARCHIVE, hx[:2], hx + ".txt.gz")


def item_id(url):
    """An item's id through the run (items.json, reporter batches, candidates, refusals): the first 12 characters of its
    archive key, so the same URL has the same id on every day and in every replay."""
    return hashlib.sha1(url.encode()).hexdigest()[:12]


_TRACKING = re.compile(r"(utm_\w+|fbclid|gclid|dclid|msclkid|mc_[ce]id)=", re.I)
_ON_PAGE = re.compile(r"comments?|respond|comment-\d+|:~:.*", re.I)      # any other fragment may be the entry: release-notes#June_2


def url_key(url):
    """For comparing two addresses, never for reading or storing one: without what differs between two links to one
    page (scheme, "www.", the host's case, a trailing slash, tracking parameters, a jump to the comments)."""
    try:
        s = urlsplit(url)
    except ValueError:
        return url
    q = "&".join(x for x in s.query.split("&") if not _TRACKING.match(x))
    return s.netloc.lower().removeprefix("www.") + s.path.rstrip("/") + (q and "?" + q) \
        + ("" if _ON_PAGE.fullmatch(s.fragment) else s.fragment and "#" + s.fragment)


def article_keys(nodes):
    """The url_key of every address a stored Article has."""
    return {url_key(u) for n in nodes.values() if n["type"] == "Article"
            for u in [n.get("props", {}).get("url"), *n.get("props", {}).get("urls", [])] if u}


def handed_out():
    """A test for addresses: an earlier issue run gave this one to a reporter (its run log's `reporters`) and the text was
    read (it is in the archive, under the address asked for). Stored or skipped, it has had its chance. Not so: an
    article that could not be read, one looked up on another day for a date, and the work of a run that broke off."""
    ids = set()
    for f in glob.glob(os.path.join(ROOT, "runs", "*-issue*.json")):
        try:
            ids.update(re.findall(r"\b[0-9a-f]{12}\b", json.dumps(json.load(open(f, encoding="utf-8")).get("reporters"))))
        except (OSError, ValueError, AttributeError):
            pass
    return lambda url: item_id(url) in ids and os.path.exists(archive_path(url))


def log_refusal(nodes, e):
    """A quote the grounding check refused, appended to <work>/refusals.jsonl with the item it concerns (null when the
    source has no URL): the run's record joins it to the reporter batch and the story; it never fails a write."""
    try:
        url = e["source"] if str(e["source"]).startswith("http") else \
            nodes.get(resolve(nodes, e["source"]) or e["source"], {}).get("props", {}).get("url")
        with open(os.path.join(paths.work_dir(), "refusals.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": now(), "source": e["source"], "item": item_id(url) if url else None,
                                "src": e.get("src"), "rel": e.get("rel"), "dst": e.get("dst"), "quote": e["quote"]},
                               ensure_ascii=False) + "\n")
    except Exception:
        pass


# ---------------------------------------------------------------- commands
def cmd_upsert(args):
    """Read {"nodes":[...], "edges":[...]} from a file or stdin. Nodes merge by id (or by type+name);
    props/aliases/sources merge, text is replaced if given. Edges need src, rel, dst; same
    src+rel+dst+valid_from updates the existing edge; the same source with another quote is refused unless the edge
    says "replace": true (correct it) or "separate": true (a second fact). Returns ids plus possible duplicates."""
    out(upsert(json.load(open(args[0], encoding="utf-8") if args else sys.stdin)))


def upsert(data):
    nodes, edges = load()
    ts = now()
    created, updated, dupes, problems, merged = [], [], [], [], []
    known = {x["type"] for x in nodes.values()}
    for n in data.get("nodes", []):
        if not n.get("type") or not (n.get("name") or n.get("id")):
            problems.append({"node": n, "error": "needs type and name"}); continue
        nid = n.get("id") or resolve(nodes, n["name"]) or f"{n['type'].lower()}:{slug(n['name'])}"
        if nid in nodes and nodes[nid]["type"] != n["type"] and not n.get("id"):
            nid = f"{n['type'].lower()}:{slug(n['name'])}"
        cur = nodes.get(nid)
        new = cur is None
        why = refused_write(n, cur, known)
        if (n.get("props") or {}).get("scope", "private") not in SCOPES:
            why = f"props.scope is one of {', '.join(SCOPES)} (private when left out)"
        if why:
            problems.append({"node": n.get("name") or nid, "error": why}); continue
        if new and n["type"] == "Topic" and FIGURE_RX.search(n.get("name") or ""):
            problems.append({"node": n.get("name"), "error": "a figure is a fact, not a Topic: name the Topic after the "
                             "theme without the figure (\"glass claims automation\", not \"38% of glass claims automated\") or "
                             "use an existing one, and put the figure on the company's edge (props and note, with its period "
                             "and source) or on the publisher's REPORTED edge to that Topic"}); continue
        if new and n["type"] == "Topic" and RESULTS_RX.search(n.get("name") or ""):
            problems.append({"node": nid, "warning": "one company's results are facts on the company, not a Topic (a Topic "
                             "is a theme that recurs across companies and weeks): written anyway, prefer edges"})
        if not new and n.get("name") in (nid, nid.split(":", 1)[-1]) and cur["name"] != n["name"]:
            problems.append({"node": nid, "warning": f"name {n['name']!r} is the node's id, kept {cur['name']!r}: pass the "
                             "existing name, or none"})
            n = {k: v for k, v in n.items() if k != "name"}
        if new:
            cur = {"id": nid, "type": n["type"], "name": n.get("name", nid), "created": ts, "props": {"scope": "private"}}
            if BACKFILL:
                cur["backfill"] = True
            nodes[nid] = cur; created.append(nid)
        else:
            updated.append(nid)
        for k in ("name", "text", "type"):
            if n.get(k):
                cur[k] = n[k]
        if n.get("aliases"):
            cur["aliases"] = sorted(set(cur.get("aliases", [])) | set(n["aliases"]) - {cur["name"]})
        if n.get("props"):
            cur.setdefault("props", {}).update(n["props"])
        if cur["type"] == "Rule" and n.get("text") and "status" not in (n.get("props") or {}) \
                and cur.get("props", {}).get("status") == "retired":
            del cur["props"]["status"]      # a retired rule written anew counts again
            problems.append({"node": nid, "warning": "was retired, active again"})
        if n.get("sources"):
            cur["sources"] = sorted(set(cur.get("sources", [])) | set(n["sources"]))
        if new and cur["type"] == "Source":     # a source a reporter cites is not one the reader chose: never read it
            cur.setdefault("props", {}).setdefault("status", "citation")
            if ROLE == "reporter":
                cur["props"]["status"] = "citation"
        short = (cur.get("props") or {}).get("short")
        if cur["type"] == "Event" and (cur.get("props") or {}).get("date") and len(str(cur["name"]).strip()) > SHORT_EVENT \
                and not (isinstance(short, str) and 0 < len(short.strip()) <= SHORT_EVENT):
            problems.append({"node": nid, "warning": f"Event without props.short: give it the event in at most {SHORT_EVENT} "
                             "characters, in the paper's language (the widget leaves it out without one)"})
        cur["updated"] = ts
    # The same fact by its fields, not its hash: an edge's id is fixed when it is created, so after its
    # valid_from was corrected (or was given as null rather than omitted) a hash of the new fields misses it,
    # and a second source would open a duplicate instead of landing under `also`.
    # Several facts may share those fields (a second figure from one article, stored with "separate": true): a write
    # lands on the one with its quote, else on the only one, else it needs the edge's id.
    fkey = lambda s, r, d, x: (s, r, d, x.get("valid_from") or "", x.get("quote", "") if r == "SAID" else "")
    by_fields, dead = {}, {}
    for k, x in edges.items():
        (by_fields if live(x) else dead).setdefault(fkey(x["src"], x["rel"], x["dst"], x), []).append(k)

    def same(a, b):     # equal quotes, or one holding the other when the shorter has 5 words or 60% of the longer's length
        if not (a and b):
            return False
        a, b = sorted((_norm(a), _norm(b)), key=len)
        return a == b or (a in b and (len(a.split()) >= 5 or len(a) >= 0.6 * len(b)))
    for e in data.get("edges", []):
        src, dst = resolve(nodes, e.get("src", "")), resolve(nodes, e.get("dst", ""))
        if not src or not dst or not e.get("rel"):
            problems.append({"edge": e, "error": "unknown src/dst or missing rel (create the nodes first)"}); continue
        rel = re.sub(r"[^A-Z0-9_]", "_", e["rel"].upper())
        if ROLE == "reporter" and {nodes[src]["type"], nodes[dst]["type"]} & EDITOR_TYPES:
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst")}, "error": "a reporter links facts about "
                             "the world, never the paper's own nodes (a thesis, a rule, a story): the editor does"}); continue
        if src == dst:
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst")}, "error":
                             "edge from a node to itself, not written: a statement or plan is SAID by the person who said "
                             "it (or the podcast's Source) to what it is about, an organisation or a Topic"}); continue
        if rel not in ALL_RELS:
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst")}, "warning":
                             f"relation {rel} is not in the vocabulary (graph.py help: relations); written anyway, prefer a listed one"})
        grounded = None
        if e.get("quote") and e.get("source"):
            txt = source_text(nodes, e["source"])
            if txt is not None:
                grounded = ground(e["quote"], txt)
                if not grounded:
                    log_refusal(nodes, e)
                    problems.append({"edge": e, "error": "quote not found in the source text: copy it character for character from the article, or drop the fact"})
                    continue
            else:
                grounded = "unchecked"
        key = f"{src}|{rel}|{dst}|{e.get('valid_from', '')}" + (f"|{e.get('quote', '')}" if rel == "SAID" else "")
        cands = by_fields.setdefault(fkey(src, rel, dst, e), [])
        hit = [c for c in cands if same(edges[c].get("quote"), e.get("quote"))]
        gone = [d for d in dead.get(fkey(src, rel, dst, e), []) if not e.get("id") and not hit and (
            same(edges[d].get("quote"), e.get("quote")) or not (edges[d].get("quote") or e.get("quote")))]
        if gone:                    # an invalidated fact never comes back without its id
            x = edges[gone[0]]
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst", "quote")}, "error": "invalidated on "
                             f"{x['invalid_at'][:10]}" + (f" by {x['invalidated_by']}" if x.get("invalidated_by") else "")
                             + f" ({gone[0]}), not written again"}); continue
        if not e.get("id") and not hit and len(cands) > 1 and not e.get("separate") \
                and not (rel in RELS["paper"] and not e.get("quote")):           # the paper's own links: the first
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst")}, "error": "several facts have these "
                             f"fields and none this quote: give the id of the one you mean ({', '.join(cands)})"}); continue
        eid = e.get("id") or (hit or [None])[0] or (cands[0] if cands and not e.get("separate") else None) \
            or "e:" + h(key + (f"|{e.get('quote', '')}" if cands else ""))     # SAID, or "separate": one edge per quote
        n = 0
        while not e.get("id") and eid in edges and not live(edges[eid]):    # never into an invalidated fact: a new one
            n += 1; eid = "e:" + h(f"{key}|{e.get('quote', '')}|{n}")
        cur = edges.get(eid)
        corroborates = cur and cur.get("source") and e.get("source") and e["source"] != cur["source"] \
            and not e.get("replace") and not (e["source"].startswith("article:") and not str(cur["source"]).startswith("article:"))
        if cur and cur.get("quote") and e.get("quote") and not same(cur["quote"], e["quote"]) \
                and e.get("source", cur.get("source")) == cur.get("source") and not e.get("id") and not e.get("replace"):
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst", "quote")}, "error": f"the known fact "
                             f"{eid} has this source with another quote ({cur['quote']!r}), not written: add \"replace\": "
                             "true to correct that fact, or \"separate\": true to store this one as a second fact"}); continue
        if cur and cur.get("quote") and not e.get("quote") and e.get("source", cur.get("source")) == cur.get("source") \
                and not e.get("id") and not e.get("replace") and set(e) - {"src", "rel", "dst", "valid_from", "source", "valid_to", "current_on", "verified"}:
            why = (f"the known fact {eid} has a quote ({cur['quote']!r}) and this write none: give its id, or \"replace\": "
                   "true, to change more than valid_to, current_on or verified")
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst")}, **(
                {"error": why + "; not written"} if ROLE == "reporter" else {"warning": why + "; written (editor)"})})
            if ROLE == "reporter":
                continue
        if cur is None and rel not in RELS["paper"] and grounded in (None, "unchecked") \
                and not (ROLE != "reporter" and rel == "PARENT_OF" and not e.get("quote")):    # no quote, no fact
            sp = {} if str(e.get("source")).startswith("http") else \
                nodes.get(resolve(nodes, e.get("source") or "") or e.get("source"), {}).get("props", {})
            urls = [u for u in [sp.get("url")] + sp.get("urls", []) if u] if sp else [e.get("source")]
            why = "a fact about the world needs a quote and a source whose text the tool holds: " + (
                "no quote" if not e.get("quote") else "no source" if not e.get("source") else
                f"no text of {', '.join(urls) or e['source']} (use the URL you passed to fetch.py article)")
            problems.append({"edge": {k: e.get(k) for k in ("src", "rel", "dst")}, **(
                {"error": why + "; not written"} if ROLE == "reporter" else {"warning": why + "; written (editor)"})})
            if ROLE == "reporter":
                continue
        if eid not in cands:
            cands.append(eid)
        if cur is None:
            cur = {"id": eid, "src": src, "rel": rel, "dst": dst, "created": ts}
            if BACKFILL:
                cur["backfill"] = True
            edges[eid] = cur; created.append(eid)
        else:
            updated.append(eid)
        keys = ("valid_from", "valid_to", "observed", "confidence", "source", "note", "quote", "verified", "current_on", "props")
        if corroborates:
            # A second source for a known fact corroborates it: the first source, quote and note stay, the
            # new one is listed under `also`, and confidence becomes the higher of the two.
            also = [a for a in cur.get("also", []) if a.get("source") != e["source"]]
            also.append({k: e[k] for k in ("source", "quote", "note", "confidence") if k in e} | {"observed": ts[:10]}
                        | ({"grounded": grounded} if grounded else {}))
            cur["also"] = also
            merged.append({"id": eid, "kept_note": cur.get("note"), "your_note": e.get("note")})
            if "confidence" in e:
                cur["confidence"] = max(cur.get("confidence", 0), e["confidence"])
            keys = ("valid_to", "props")
            grounded = None
        if "source" in keys and e.get("source") not in (None, cur.get("source")) and not grounded and cur.get("quote"):
            grounded = "unchecked"      # a new source whose text no quote check has seen
        for k in keys:
            if k == "props" and k in e:     # merged key by key, as for nodes; a null deletes a key
                old = cur[k] if isinstance(cur.get(k), dict) else {}
                if not isinstance(e[k], dict):
                    problems.append({"edge": eid, "warning": "props must be an object: not stored"})
                elif corroborates:          # a second source adds what is missing; only a later article changes what is known
                    new = {pk: v for pk, v in e[k].items() if v is not None}
                    diff = [pk for pk, v in new.items() if pk in old and old[pk] != v]
                    day = lambda s: (nodes.get(s or "", {}).get("type") == "Article" and
                                     str(nodes[s].get("props", {}).get("published") or "")[:10]) or ""
                    known = [d for d in [day(cur.get("source"))] + [day(a.get("source")) for a in cur.get("also", [])
                                                                     if a.get("source") != e["source"]] if d]
                    later = bool(diff and known and day(e["source"]) > max(known))
                    if later or not diff:
                        cur[k] = {**old, **new} if later else {**new, **old}
                    if later:
                        problems.append({"edge": eid, "warning": f"props changed by {e['source']}, published after "
                                         "this fact's other sources: " + ", ".join(f"{pk} {old[pk]!r} → {new[pk]!r}" for pk in diff)})
                    elif diff:
                        fix = json.dumps({"id": eid, "src": cur["src"], "rel": cur["rel"], "dst": cur["dst"], "props": new}, ensure_ascii=False)
                        problems.append({"edge": eid, "warning": f"props from {e['source']} not stored (not published after "
                                         "this fact's other sources): " + ", ".join(f"{pk} kept {old[pk]!r}, offered {new[pk]!r}"
                                         for pk in diff) + f"; to change them, write {fix} (no source: the sources stay)"})
                else:
                    cur[k] = {pk: v for pk, v in {**old, **e[k]}.items() if v is not None}
            elif k in e:
                cur[k] = e[k]
        cur.setdefault("observed", ts[:10])
        if grounded:
            cur["grounded"] = grounded
        cur["updated"] = ts
    save(nodes, edges)
    embedded = sync_vecs(nodes, edges)
    # duplicate check for freshly created entities, events and topics: strict name similarity against every entity of the same type.
    # No embedding: on names, e5 similarity rates distinct people and firms alike (a replay of four weeks of upserts:
    # the cosine condition removed no name match, and the gate's other hits were issues and podcast episodes).
    for nid in [c for c in created if c in nodes and nodes[c]["type"] in ACTOR_TYPES + ("Event", "Topic")]:
        for other, o in nodes.items():
            if other != nid and o["type"] == nodes[nid]["type"] and not (other in created and other < nid):
                ns = name_sim(nodes[nid], o, strict=True)
                if ns >= 0.9:
                    dupes.append({"new": nid, "maybe_same_as": other, "name_similarity": round(ns, 2)})
    sup = supersession(nodes, edges, [edges[i] for i in created if i in edges])
    return {"created": created, "updated": updated, "embedded": embedded,
            "possible_duplicates": dupes, "problems": problems,
            **({"supersession_candidates": sup, "supersession_hint": "an open role this fact may end: close the older "
                "(upsert it with valid_to) or invalidate it when the new fact proves it over; a dual role stays, with a note"}
               if sup else {}),
            **({"merged_into_existing": merged, "merged_hint": "these landed under `also` of a known fact (same src, rel, dst, "
                "valid_from): its note stands, the dossier shows yours. A figure for another date or period is its own fact: "
                "give it that valid_from"}
               if merged else {})}


def cmd_search(args):
    """search "<text>" [--type T] [--k 12] [--edges]  hybrid: meaning + name match."""
    import numpy as np
    q, typ, k, want_edges = None, None, 12, False
    it = iter(args)
    for a in it:
        if a == "--type": typ = next(it)
        elif a == "--k": k = int(next(it))
        elif a == "--edges": want_edges = True
        else: q = a if q is None else q + " " + a
    nodes, edges = load()
    ids, _, vecs = fresh_vecs(nodes, edges)
    qv = embed([q], kind="query")[0]
    sims = vecs @ qv if len(ids) else np.zeros(0)
    def norm(s):    # "Müller", "Mueller" and "MÜLLER." compare equal; so do "Acme Group" and "acme-group"
        s = (s or "").casefold()
        for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
            s = s.replace(a, b)
        return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())
    ql = norm(q)
    sim = {i: float(s) for i, s in zip(ids, sims)}
    scored = []
    for i, n in nodes.items():     # every node, also one whose vector isn't cached yet: an exact name must never be missed
        if typ and n["type"] != typ: continue
        names = [norm(n.get("name"))] + [norm(a) for a in n.get("aliases", [])]
        bonus = 1.0 if ql in names else 0.25 if any(nm and (nm in ql or ql in nm) for nm in names) else 0
        if i in sim or bonus:
            scored.append((sim.get(i, 0.0) + bonus, i, "node"))
    if want_edges:
        scored += [(s, i, "edge") for i, s in sim.items() if i in edges]
    scored.sort(reverse=True)
    res = []
    for s, i, kind in scored[:k]:
        res.append(brief(nodes[i], {"score": round(s, 3)}) if kind == "node"
                   else dict(edge_view(edges[i], nodes), score=round(s, 3)))
    out(res)


def cmd_get(args):
    nodes, edges = load()
    i = resolve(nodes, " ".join(args))
    if not i:
        return out({"error": "not found", "hint": "use search"})
    n = nodes[i]
    hist = "--history" in sys.argv
    facts = [edge_view(e, nodes) for e in edges.values() if i in (e["src"], e["dst"]) and (hist or live(e))]
    facts.sort(key=lambda f: f.get("valid_from") or f.get("observed") or "", reverse=True)
    out({"node": n, "facts": facts[:80], "fact_count": len(facts)})


def cmd_neighbors(args):
    """neighbors <id|name> [--depth 2] [--rel REL]"""
    depth, rel, ref = 1, None, []
    it = iter(args)
    for a in it:
        if a == "--depth": depth = int(next(it))
        elif a == "--rel": rel = next(it).upper()
        else: ref.append(a)
    nodes, edges = load()
    start = resolve(nodes, " ".join(ref))
    if not start:
        return out({"error": "not found"})
    adj, seen, frontier, facts = adjacency(edges), {start: 0}, [start], {}
    for d in range(depth):
        nxt = []
        for x in frontier:
            for e, y in adj[x]:
                if rel and e["rel"] != rel: continue
                if not live(e): continue
                facts[e["id"]] = e
                if y not in seen:
                    seen[y] = d + 1; nxt.append(y)
        frontier = nxt
    out({"start": start, "nodes": [brief(nodes[n], {"hops": seen[n]}) for n in seen if n in nodes],
         "facts": [edge_view(e, nodes) for e in facts.values()]})


def cmd_path(args):
    """path <a> <b>  shortest connection between two entities."""
    nodes, edges = load()
    a, b = resolve(nodes, args[0]), resolve(nodes, args[1])
    if not a or not b:
        return out({"error": "not found"})
    meta = {"ABOUT", "EVIDENCE_FOR", "EVIDENCE_AGAINST", "PREFERS", "CITES", "FROM", "MENTIONS", "NOT_SAME_AS"}
    adj, prev, q = adjacency(edges), {a: None}, collections.deque([a])
    while q:
        x = q.popleft()
        if x == b: break
        for e, y in adj[x]:
            if e["rel"] in meta and "--all" not in args:
                continue
            if y not in prev:
                prev[y] = (x, e); q.append(y)
    if b not in prev:
        return out({"path": None})
    steps, x = [], b
    while prev[x]:
        p, e = prev[x]; steps.append(edge_view(e, nodes)); x = p
    out({"path": steps[::-1]})


def cmd_timeline(args):
    """timeline <id|name> [--asof YYYY-MM-DD] [--history]  facts in date order (valid_from, else observed).
    --asof: what the paper knew on that day (learned by then, not yet invalidated). --history: include invalidated facts."""
    asof = args[args.index("--asof") + 1] if "--asof" in args else None
    hist = "--history" in args
    ref = [a for k, a in enumerate(args) if a not in ("--asof", "--history") and (k == 0 or args[k - 1] != "--asof")]
    nodes, edges = load()
    i = resolve(nodes, " ".join(ref))
    if not i:
        return out({"error": "not found"})
    fs = [edge_view(e, nodes) for e in edges.values() if i in (e["src"], e["dst"]) and e["rel"] != "NOT_SAME_AS"
          and (live(e, asof) if asof else (hist or live(e)))]
    fs.sort(key=lambda f: f.get("valid_from") or f.get("observed") or "")
    out(fs)


def cmd_list(args):
    """list --type T [--where key=value] [--from D] [--to D] [--k 200]  nodes by props.date, then those without one.
    --from/--to (YYYY, YYYY-MM or YYYY-MM-DD, both included) keep what is dated in that span or runs into it (end_date). A
    date known to the month counts for every day in it; one known to the year only when the bounds are years too."""
    typ, where, k, frm, to, years = None, {}, 200, None, None, 0
    it = iter(args)
    for a in it:
        if a == "--type": typ = next(it)
        elif a == "--where": kk, vv = next(it).split("=", 1); where[kk] = vv
        elif a == "--k": k = int(next(it))
        elif a == "--from": frm = next(it, "")
        elif a == "--to": to = next(it, "")
    dated = re.compile(r"\d{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12]\d|3[01]))?)?").fullmatch
    for b in (frm, to):
        if b is not None and not dated(b):
            return out({"error": f"--from and --to take YYYY, YYYY-MM or YYYY-MM-DD, not {b!r}"})
    nodes, _ = load()
    res = []
    for n in nodes.values():
        if typ and n["type"] != typ: continue
        p = n.get("props", {})
        if any(str(p.get(kk)) != vv for kk, vv in where.items()): continue
        d, end = str(p.get("date") or ""), str(p.get("end_date") or "")
        end = max(d, end) if dated(end) else d      # an end that is no date, or lies before the start, counts as none
        if (frm or to) and not d or frm and end < frm[:len(end)] or to and d[:len(to)] > to: continue
        if len(d) == 4 < max(len(frm or ""), len(to or "")):
            years += 1; continue
        res.append({"id": n["id"], "name": n.get("name"), "props": p})
    res.sort(key=lambda r: str(r["props"].get("date") or "9999"))
    out(res[:k])
    if len(res) > k:
        print(f"{k} of {len(res)} shown, --k {len(res)} for all", file=sys.stderr)
    if years:
        print(f"{years} left out: dated only to the year", file=sys.stderr)


def cmd_changes(args):
    """changes --since YYYY-MM-DD [--with-backfill]  what was created or updated since then (backfilled history left out)."""
    since = args[args.index("--since") + 1] if "--since" in args else now()[:10]
    nodes, edges = load()
    if "--with-backfill" not in args:
        edges = {k: v for k, v in edges.items() if not v.get("backfill")}
        touched = {x for e in edges.values() if (e.get("updated") or "") >= since for x in (e["src"], e["dst"])}
        nodes = {k: v for k, v in nodes.items() if not v.get("backfill") or k in touched}
    out({"nodes": [brief(n, {"created": n.get("created"), "updated": n.get("updated")})
                   for n in nodes.values() if (n.get("updated") or "") >= since and n["type"] not in ("Article",)],
         "articles": [{"id": n["id"], "name": n.get("name"), "url": n.get("props", {}).get("url")}
                      for n in nodes.values() if n["type"] == "Article" and (n.get("created") or "") >= since],
         "facts": [edge_view(e, nodes) for e in edges.values() if (e.get("updated") or "") >= since]})


def cmd_seen(args):
    """seen <url> [<url>...]  which addresses are done: stored as an Article, or read by a reporter of an earlier issue run."""
    keys, handed = article_keys(load()[0]), handed_out()
    out({u: url_key(u) in keys or handed(u) for u in args})


def cmd_merge(args):
    """merge <keep> <drop>  move all facts and aliases from drop to keep, delete drop."""
    nodes, edges = load()
    keep, drop = resolve(nodes, args[0]), resolve(nodes, args[1])
    if not keep or not drop or keep == drop:
        return out({"error": "need two different existing nodes"})
    k, d = nodes[keep], nodes.pop(drop)
    k["aliases"] = sorted(set(k.get("aliases", [])) | set(d.get("aliases", [])) | {d.get("name", "")} - {k["name"], ""})
    k.setdefault("props", {}).update({x: y for x, y in d.get("props", {}).items() if x not in k["props"]
                                      and not (x == "status" and k["type"] == "Rule")})      # a retired rule never retires the kept one
    if k["type"] == "Rule" and k["props"].get("status") == "retired" and d.get("props", {}).get("status") != "retired":
        del k["props"]["status"]      # and one that was followed stays followed under the kept one's name
    urls = {d.get("props", {}).get("url"), *d.get("props", {}).get("urls", [])} - {k["props"].get("url"), None}
    if urls:          # a merged Article's url stays: quotes copied from its text still ground (source_text)
        k["props"]["urls"] = sorted(set(k["props"].get("urls", [])) | urls)
    k["sources"] = sorted(set(k.get("sources", [])) | set(d.get("sources", [])))
    if not k.get("text") and d.get("text"):
        k["text"] = d["text"]
    for x in [x for x, e in edges.items() if e["rel"] == "NOT_SAME_AS" and {e["src"], e["dst"]} == {keep, drop}]:
        edges.pop(x)                                   # found the same after all: the old verdict would become a self-edge
    ts = now()
    for e in edges.values():      # every field naming the dropped id; a rewritten fact is newer (`updated`)
        for x, f in [(e, "src"), (e, "dst"), (e, "source"), (e, "invalidated_by")] + [(a, "source") for a in e.get("also", [])]:
            if x.get(f) == drop:
                x[f] = keep; e["updated"] = ts
    for n in nodes.values():      # node fields holding ids: props (an Article's source, a Signal's confirmed_by), sources
        p = n.get("props", {})
        for x in [x for x, v in p.items() if v == drop or isinstance(v, list) and drop in v]:
            p[x] = keep if p[x] == drop else [keep if v == drop else v for v in p[x]]; n["updated"] = ts
        if drop in n.get("sources", []):
            n["sources"] = sorted(set(n["sources"]) - {drop} | {keep}); n["updated"] = ts
    k["updated"] = ts
    save(nodes, edges)
    sync_vecs(nodes, edges)
    out({"merged": drop, "into": keep})


def cmd_delete(args):
    nodes, edges = load()
    gone = []
    for ref in args:
        if ref in edges:
            edges.pop(ref); gone.append(ref)
        else:
            i = resolve(nodes, ref)
            if i:
                nodes.pop(i); gone.append(i)
                for eid in [x for x, e in edges.items() if i in (e["src"], e["dst"])]:
                    edges.pop(eid); gone.append(eid)
    save(nodes, edges); sync_vecs(nodes, edges)
    out({"deleted": gone})


def cmd_stats(args):
    nodes, edges = load()
    out({"nodes": len(nodes), "edges": len(edges),
         "by_type": dict(collections.Counter(n["type"] for n in nodes.values()).most_common()),
         "by_rel": dict(collections.Counter(e["rel"] for e in edges.values()).most_common(30))})


def cmd_reindex(args):
    """reindex [--new]  rebuild the vector cache; --new: only what is missing or changed."""
    nodes, edges = load()
    out({"embedded": sync_vecs(nodes, edges, full="--new" not in args)})


def _sources_of(e, nodes):
    s = e.get("source")
    return [s] if s else []


def published(e, nodes):
    """When the evidence for a fact appeared: its source Article's published date, else its valid_from."""
    a = nodes.get(e.get("source") or "", {}).get("props", {}).get("published") or ""
    return (a or e.get("valid_from") or "")[:10]


PAGE = 25_000       # bytes (UTF-8) a page of brief's text holds: a Bash answer over 30,000 comes back as a short preview


def brief_lines(b):
    """brief's data as text, a section per key in the order a run needs them, each item on a line of its own (a rule's or
    reader.md's text keeps its line breaks)."""
    row = lambda *xs: "- " + " · ".join(" ".join(str(x).split()) for x in xs if x not in (None, "", [], {}))
    listed = lambda xs: ", ".join(map(str, xs)) if isinstance(xs, list) else xs
    lines = []

    def section(name, rows):
        lines.extend(["", f"=== {name} ===", *rows])
    last, rd = b["last_issue"], b["reader"]
    settings = rd.get("settings") or {"beats": rd.get("beats")}
    lines += [f"today {b['today']} · last issue: " + (f"{last['date']} (number {last['number'] or '?'})" if last else "none yet"),
              "ids, notes and every other field: the JSON (brief alone, or brief --out FILE)"]
    section("reader" + (f": {rd['file']}" if rd.get("file") else ""),
            [row(f"{k}: {json.dumps(v, ensure_ascii=False)}") for k, v in settings.items() if v is not None] + ["", *(rd.get("text") or "").strip().split("\n")])
    section(f"rules ({len(b['rules'])})", [x for r in b["rules"] for x in
            f"- {r['name']}: {r['why']} (helpful {r['helpful']}, harmful {r['harmful']})".split("\n")])
    section(f"open_questions ({len(b['open_questions'])})", [
        row(q["id"], q["qid"] and f"qid {q['qid']}", q["question"], q["status"], q.get("repeat") and ("weekly, due" if q["due"] else "weekly, not due"),
            q["options"] and f"options: {listed(q['options'])}", q["asked"] and f"asked: {listed(q['asked'])}", q["why"])
        for q in b["open_questions"]])
    section(f"recent_answers ({len(b['recent_answers'])})", [
        row(a["qid"], a["question"], a["answer"], a["answered_on"], a["acted"] and f"acted: {a['acted']}") for a in b["recent_answers"]])
    section(f"open_theses ({len(b['open_theses'])})", [
        row(t["name"], f"p {t['p']}" + (f" (before: {t['prev']})" if t["prev"] is not None else ""),
            t["resolves"] and f"resolves {t['resolves']}", t["last_why"]) for t in b["open_theses"]])
    section("printed_last_7_days", [x for ed in b["printed_last_7_days"] for x in
            [" ".join(filter(None, (ed["date"], ed["edition"]))) + ":", *map(row, ed["stories"]),
             *(row("in brief", a) for a in ed.get("also_noted", []))]])
    section("reactions_30d", [row(by[3:], k, listed([f"{v} {n}" for v, n in c.items()]))        # by_kicker, by_entity
                              for by, ks in b["reactions_30d"].items() for k, c in ks.items()])
    facts, n = b["facts_since_last_issue"], b["facts_since_count"]
    section(f"facts_since_last_issue ({n})", [
        row(f.get("valid_from") or f.get("observed"), f["fact"], f.get("confidence"), f.get("source"), f.get("quote") and f'"{f["quote"]}"')
        for f in facts] + ([f"{len(facts)} of {n} shown, the latest by date; {n - len(facts)} more"] if n > len(facts) else []))
    section("most_connected", [row(w["name"], w["type"], f"{w['facts']} facts") for w in b["most_connected"]])
    section("sources", [row(listed([f"{n} {s}" for s, n in b["sources"].items()])),
                        row(listed([f"{n} {k}" for k, n in b["graph"].items()]) + " in the graph")])
    return lines


def brief_pages(lines, call):
    """The lines in pages of at most PAGE bytes, each but the last ending with the command for the next. Split only
    between lines; a line longer than a page is split at a space."""
    size = lambda s: len(s.encode())
    foot = lambda n, of: f"\n--- page {n} of {of}" + (f", next: {call} --page {n + 1}" if n < of else ", the last")
    room, pages = PAGE - size(foot(998, 999)) - 1, [""]
    for line in lines:
        while line is not None:
            fits = line.encode()[:room - 1].decode(errors="ignore")         # whole characters only
            cut = len(line) if fits == line else max(fits.rfind(" "), 0) or len(fits)
            part, line = line[:cut], line[cut:] or None
            if size(pages[-1]) + size(part) + 1 > room:
                pages.append("")
            pages[-1] += part + "\n"
    return [p + foot(i, len(pages)) for i, p in enumerate(pages, 1)]


def cmd_brief(args):
    """brief [--out FILE] [--page N]  what a run should know first. Alone: JSON. --out: the JSON goes to FILE and the same as
    text to stdout, in pages; --page N prints page N of that text."""
    opt = {k: (args[args.index(k) + 1:] or [""])[0] for k in ("--out", "--page") if k in args}
    if opt.get("--out", "x")[:2] in ("", "--") or not opt.get("--page", "1").isdecimal():
        return out({"error": "usage: brief [--out FILE] [--page N]"})
    nodes, edges = load()
    today = now()[:10]
    issues = sorted((n for n in nodes.values() if n["type"] == "Issue"),
                    key=lambda n: (n.get("props", {}).get("date", ""), n.get("props", {}).get("number", 0)))
    last = issues[-1] if issues else None
    since = (last or {}).get("props", {}).get("date") or (last or {}).get("created", "")[:10] or today
    theses = [n for n in nodes.values() if n["type"] == "Thesis" and n.get("props", {}).get("status", "open") == "open"]
    clip = lambda s, n: s if len(s) <= n else s[:n - 1] + "…"      # a cut text says that it is cut
    def tline(t):
        p = t.get("props", {}); h = p.get("history", [])
        prev = h[-2]["probability"] if len(h) > 1 else None
        return {"id": t["id"], "name": t["name"], "p": p.get("probability"), "prev": prev,
                "resolves": p.get("resolves"), "last_why": clip(h[-1].get("why", ""), 160) if h else ""}
    rules = [{"name": r["name"], "why": r.get("text") or "", "helpful": r.get("props", {}).get("helpful", 0),
              "harmful": r.get("props", {}).get("harmful", 0)} for r in nodes.values()
             if r["type"] == "Rule" and r.get("props", {}).get("status") != "retired"]
    recent = [edge_view(e, nodes) for e in edges.values()
              if live(e) and (e.get("created") or "") >= since
              and (not e.get("backfill") or published(e, nodes) >= since)
              and e["rel"] not in ("FROM", "CITES", "CONTAINS", "ABOUT", "NOT_SAME_AS")]
    rules = sorted(rules, key=lambda r: -(r.get("helpful", 0) - r.get("harmful", 0)))
    recent.sort(key=lambda f: f.get("valid_from") or f.get("observed") or "", reverse=True)
    deg = collections.Counter()
    for e in edges.values():
        deg[e["src"]] += 1; deg[e["dst"]] += 1
    watched = [{"id": i, "name": nodes[i]["name"], "type": nodes[i]["type"], "facts": c}
               for i, c in deg.most_common(60) if i in nodes and nodes[i]["type"] in ACTOR_TYPES][:20]
    src = collections.Counter(n.get("props", {}).get("status", "citation") for n in nodes.values() if n["type"] == "Source")
    rd = paths.reader()
    reader_node = next((n for n in nodes.values() if n["type"] == "Reader"), {})
    # every headline the paper printed in the last 7 days (all editions, also-noted lines too): never run them again
    import glob
    week_ago = (datetime.date.fromisoformat(today) - datetime.timedelta(days=7)).isoformat()
    printed = []
    for f in sorted(glob.glob(os.path.join(ROOT, "issues", "*.json"))):
        try:
            iss = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if (iss.get("date") or "") < week_ago:
            continue
        ed = {"date": iss.get("date"), "edition": iss.get("edition") or iss.get("kind"),
              "stories": [s.get("headline") for s in iss.get("stories", []) if s.get("headline")]}
        also = iss.get("also_noted") or []
        if isinstance(also, str):
            also = [also]
        also = list(also) + list(iss.get("in_brief") or [])
        if also:
            ed["also_noted"] = [a if isinstance(a, str) else clip(a.get("headline") or a.get("text") or "", 160) for a in also]
        printed.append(ed)
    month_ago = (datetime.date.fromisoformat(today) - datetime.timedelta(days=30)).isoformat()
    def qline(q):     # asked twice without an answer: unanswered, never asked again (run/replies.md, the questions ledger)
        p = q.get("props", {})
        st = "unanswered" if len(p.get("asked", [])) >= 2 else "open"
        line = {"id": q["id"], "qid": p.get("qid"), "question": q["name"], "why": clip(q.get("text") or "", 200),
                "options": p.get("options"), "asked": p.get("asked", []), "status": st}
        if p.get("repeat") == "weekly":     # asked again each week until answered: open, due 7 days after it was last asked
            line.update(status="open", repeat="weekly", due=max((a for a in p.get("asked") or [] if isinstance(a, str)), default="") <= week_ago)
        return line
    questions = [n for n in nodes.values() if n["type"] == "Question"]
    reactions = {"by_kicker": collections.defaultdict(collections.Counter), "by_entity": collections.defaultdict(collections.Counter)}
    for st in nodes.values():
        r = st.get("props", {}).get("reactions") if st["type"] == "Story" else None
        if not r or (st["props"].get("date") or "") < month_ago:
            continue
        about = [nodes[e["dst"]]["name"] for e in edges.values() if e["src"] == st["id"] and e["rel"] == "ABOUT" and e["dst"] in nodes]
        for key, bucket in [(st["props"].get("kicker"), "by_kicker")] + [(a, "by_entity") for a in about]:
            if key:
                reactions[bucket][key].update({k: v for k, v in r.items() if k in ("more", "less", "off") and v})
    b = {"today": today, "last_issue": last and {"number": last.get("props", {}).get("number"), "date": since},
         "reader": ({"file": rd["path"], "settings": rd["meta"], "text": rd["text"]} if rd["path"]
                    else {"text": reader_node.get("text"), "beats": reader_node.get("props", {}).get("beats")}),
         "printed_last_7_days": printed,
         "rules": rules, "open_theses": [tline(t) for t in theses],
         "open_questions": [qline(q) for q in questions if q.get("props", {}).get("status", "open") == "open"],
         "recent_answers": [{"qid": q["props"].get("qid"), "question": q["name"], "answer": q["props"].get("answer"),
                             "answered_on": q["props"].get("answered_on"), "acted": q["props"].get("acted")}
                            for q in questions if q.get("props", {}).get("status") == "answered"
                            and (q["props"].get("answered_on") or "") >= month_ago],
         "reactions_30d": {b: {k: dict(c) for k, c in v.items()} for b, v in reactions.items()},
         "facts_since_last_issue": recent[:40], "facts_since_count": len(recent),
         "most_connected": watched, "sources": dict(src),
         "graph": {"nodes": len(nodes), "edges": len(edges)}}
    if not opt:
        return out(b)
    if "--out" in opt:
        with open(opt["--out"], "w", encoding="utf-8") as f:
            f.write(json.dumps(b, ensure_ascii=False, indent=1) + "\n")
    pages, n = brief_pages(brief_lines(b), f"python3 {shlex.quote(sys.argv[0])} brief"), int(opt.get("--page", 1))
    print(pages[n - 1]) if 0 < n <= len(pages) else out({"error": f"no page {n}: the brief has {len(pages)}"})


# ---------------------------------------------------------------- story work: dossier and patterns
PAPER_RELS = {"FROM", "CITES", "CONTAINS", "ABOUT", "MENTIONS", "REPORTS_ON", "PREVIEWS", "CONCERNS", "PREFERS", "NOT_SAME_AS"}
ENTITY_TYPES = ("Company", "Fund", "Person", "Topic", "Event", "Deal", "Regulator", "Policy", "Project")


def origin(src, nodes):
    """The outlet behind a piece of evidence, so a press release and its rewrites in one outlet count once:
    an Article's Source (or show), a Source node itself, else the host of a URL."""
    if not src:
        return None
    n = nodes.get(src)
    if n and n["type"] == "Article":
        p = n.get("props", {})
        return p.get("source") or p.get("show") or re.sub(r"^https?://(www\.)?([^/]+).*", r"\2", p.get("url") or src)
    if n:
        return src
    return re.sub(r"^https?://(www\.)?([^/]+).*", r"\2", src)


def origins_of(e, nodes):
    return {o for o in [origin(e.get("source"), nodes)] + [origin(a.get("source"), nodes) for a in e.get("also", [])] if o}


def is_podcast(o, nodes):
    """A podcast never counts as an independent origin (run/podcasts.md)."""
    return (nodes.get(o, {}).get("props") or {}).get("kind") == "podcast"


COPY_WORDS, COPY_RUNS = 25, 3   # 3 runs of 25 words in a row two outlets' texts share: one copied the other, or both a wire
_shingled, _chrome = {}, {}
QUOTED_RX = re.compile(r'"[^"\n]{0,1500}"|„[^“”"\n]{0,1500}[“”"]|“[^”\n]{0,1500}”|«[^»\n]{0,1500}»|»[^«\n]{0,1500}«')
ABOUT_RX = re.compile(r"^\W*(?:Über|About|ÜBER|ABOUT|Pressekontakt|Press contact|Press Contact|Media contact|Media Contact|"
                      r"Medienkontakt|Kontakt|Contact|PRESSEKONTAKT|CONTACT)\b[^\n]{0,60}$", re.M)
host_of = lambda url: re.sub(r"^https?://(www\.)?([^/]+).*", r"\2", url or "").lower()


def chrome(host, nodes, sample=12):
    """Lines that repeat across the host's archived pages (menus, cookie notes, "About us" blocks): no copy evidence."""
    if host not in _chrome:
        urls = [n["props"]["url"] for n in nodes.values() if n["type"] == "Article"
                and host_of((n.get("props") or {}).get("url")) == host][:sample]
        seen = collections.Counter(line for u in urls if (t := source_text(nodes, u))
                                   for line in {x.strip() for x in t.splitlines() if len(x.strip()) >= 30})
        _chrome[host] = {line for line, k in seen.items() if k >= 3}
    return _chrome[host]


def copy_text(nodes, s):
    """The source's text as copy evidence: its quotations (two outlets quoting one statement are two reports), its
    host's repeated lines and a release's closing blocks left out: from the first line in the text's second half that
    starts with "About", "Über", "Pressekontakt" or "Contact" (the same in every release of a firm; a heading higher up,
    "Über die Umfrage" or a menu's "Über uns", cuts nothing)."""
    t = source_text(nodes, s) if s.startswith("http") or s in nodes else None
    if not t:
        return ""
    url = s if s.startswith("http") else (nodes.get(s, {}).get("props") or {}).get("url")
    junk = chrome(host_of(url), nodes) if url else set()
    t = t[:100000]
    cut = next((m.start() for m in ABOUT_RX.finditer(t) if m.start() >= 0.5 * len(t)), None)   # a closing block only
    t = t[:cut] if cut is not None else t
    return QUOTED_RX.sub(" ", "\n".join(x for x in t.splitlines() if x.strip() not in junk))


def copy_chains(es, nodes):
    """Outlets behind the facts es whose archived texts share COPY_RUNS runs of COPY_WORDS words in a row, quotations
    and site chrome aside (a wire story or a press release reprinted): [[outlet, ...]] per chain, each counts as one
    origin. An origin that is no outlet (a bare label such as "web") never joins one. Verbatim copies only: a rewrite in
    other words is not seen."""
    by = collections.defaultdict(set)
    for e in es:
        for s in [e.get("source")] + [a.get("source") for a in e.get("also") or []]:
            o = origin(s, nodes)
            if o and not is_podcast(o, nodes) and (o in nodes or "." in o):
                by[o].add(s)
    for s in set().union(*by.values()) - _shingled.keys():
        _shingled[s] = shingles(copy_text(nodes, s), COPY_WORDS)
    outs, root = sorted(by), {}
    find = lambda o: o if root.get(o, o) == o else find(root[o])
    for i, a in enumerate(outs):
        for b in outs[i + 1:]:
            if find(a) != find(b) and any(len(_shingled[x] & _shingled[y]) >= COPY_RUNS for x in by[a] for y in by[b]):
                root[find(b)] = find(a)
    chains = collections.defaultdict(list)
    for o in outs:
        chains[find(o)].append(o)
    return [c for c in chains.values() if len(c) > 1]


def outlets_of(es, nodes):
    """(counted outlets, podcasts, copy chains) behind a set of facts: outlets in one copy chain count once."""
    allo = set().union(*(origins_of(e, nodes) for e in es)) if es else set()
    pods = {o for o in allo if is_podcast(o, nodes)}
    chains = copy_chains(es, nodes)
    return allo - pods - {o for c in chains for o in c[1:]}, pods, chains


def resolve_loose(nodes, ref):
    """resolve(), else the entity whose name or alias contains / best matches the reference."""
    i = resolve(nodes, ref)
    if i:
        return i
    s = slug(ref)
    cands = [n for n in nodes.values() if n["type"] in ENTITY_TYPES]
    hit = [n for n in cands if any(s and s in slug(x) for x in [n.get("name", "")] + n.get("aliases", []))]
    if not hit:
        hit = [n for n in cands if name_sim(n, {"name": ref}) >= 0.85]
    hit.sort(key=lambda n: len(n.get("name", "")))
    return hit[0]["id"] if hit else None


def _printed_recently(nodes, edges, days=7):
    """Entity ids that a Story printed in the last `days` days is ABOUT."""
    cut = (datetime.date.fromisoformat(now()[:10]) - datetime.timedelta(days=days)).isoformat()
    stories = {i for i, n in nodes.items() if n["type"] == "Story" and (n.get("created") or "")[:10] >= cut}
    return {e["dst"] for e in edges.values() if e["rel"] == "ABOUT" and e["src"] in stories}


def cmd_dossier(args):
    """dossier <id|name> [<id|name> ...] [--days 90] [--q "archive question"] [--no-passages]
    Everything the memory holds on a candidate story's entities, to write from before writing."""
    days = int(args[args.index("--days") + 1]) if "--days" in args else 90
    use_pass = "--no-passages" not in args
    q_arg = args[args.index("--q") + 1] if "--q" in args else None
    refs = [a for k, a in enumerate(args) if not a.startswith("--") and (k == 0 or args[k - 1] not in ("--days", "--q"))]
    nodes, edges = load()
    ids, missing = [], []
    for r in refs:
        i = resolve_loose(nodes, r)
        (ids.append(i) if i else missing.append(r))
    if not ids:
        return out({"error": "not found", "missing": missing})
    today = now()[:10]
    cut = (datetime.date.fromisoformat(today) - datetime.timedelta(days=days)).isoformat()
    idset = set(ids)
    def fact(e):
        v = edge_view(e, nodes)
        v["published"] = published(e, nodes)
        v["origins"] = sorted(origins_of(e, nodes))
        if e.get("backfill"): v["backfill"] = True
        if e.get("also"): v["also"] = [{k: str(a[k])[:200] for k in ("source", "note", "quote") if a.get(k)} for a in e["also"]]
        if v.get("quote"): v["quote"] = v["quote"][:200]
        for k in ("src", "dst", "rel", "grounded", "created"): v.pop(k, None)
        return v
    ents, srcs_used, used = [], set(), []
    for i in ids:
        mine = [e for e in edges.values() if i in (e["src"], e["dst"]) and e["rel"] not in PAPER_RELS]
        cur = [e for e in mine if live(e)]
        recent = [e for e in cur if (published(e, nodes) or e.get("observed") or "") >= cut]
        older = [e for e in cur if e not in recent]
        gone = [e for e in mine if e.get("invalid_at") and e["invalid_at"][:10] >= cut]
        # one-holder facts with two live holders (two current CEOs, two parents): a conflict worth telling the reader
        by = collections.defaultdict(set)
        for e in cur:
            if e.get("valid_to"):
                continue
            if e["rel"] in ("CEO_OF", "CO_CEO_OF"):
                by[(e["dst"], e["rel"], "holder")].add(e["src"])
            elif e["rel"] in ("PARENT_OF", "OWNS"):
                by[(e["dst"], e["rel"], "owner")].add(e["src"])
            elif e["rel"] == "MERGED_INTO":
                by[(e["src"], e["rel"], "into")].add(e["dst"])
        nm = lambda x: nodes.get(x, {}).get("name", x)
        conflicts = [{"about": nm(k), "rel": r, "values": sorted(nm(x) for x in v)} for (k, r, _), v in by.items()
                     if len(v) > (2 if r == "CO_CEO_OF" else 1) and r != "OWNS"]
        key = lambda e: published(e, nodes) or e.get("observed") or ""
        for e in cur:
            srcs_used.add(e.get("source")); used.append(e)
        n = nodes[i]
        ents.append({"id": i, "name": n.get("name"), "type": n["type"], "text": (n.get("text") or "")[:400],
                     "recent_facts": [fact(e) for e in sorted(recent, key=key, reverse=True)[:40]],
                     "older_facts": [fact(e) for e in sorted(older, key=key, reverse=True)[:25]],
                     "invalidated_in_window": [fact(e) for e in gone][:10],
                     "conflicts": conflicts,
                     "counts": {"live": len(cur), "recent": len(recent), "older": len(older)}})
    # theses touched: directly, or through an article these facts rest on
    theses = {}
    for e in edges.values():
        if not live(e) or e["rel"] not in ("EVIDENCE_FOR", "EVIDENCE_AGAINST", "SUPPORTS", "ABOUT"):
            continue
        t = e["dst"] if nodes.get(e["dst"], {}).get("type") == "Thesis" else None
        if t and (e["src"] in idset or e["src"] in srcs_used or e.get("source") in srcs_used):
            tp = nodes[t].get("props", {})
            theses.setdefault(t, {"id": t, "name": nodes[t]["name"], "p": tp.get("probability"), "links": []})
            theses[t]["links"].append({"rel": e["rel"], "via": nodes.get(e["src"], {}).get("name", e["src"]), "note": (e.get("note") or "")[:160]})
    # what the paper already printed about them
    stories = []
    for e in edges.values():
        if e["rel"] == "ABOUT" and e["dst"] in idset and nodes.get(e["src"], {}).get("type") == "Story":
            s = nodes[e["src"]]
            stories.append({"id": s["id"], "date": (s.get("created") or "")[:10], "headline": s.get("name")})
    signals = [brief(nodes[e["src"] if e["dst"] in idset else e["dst"]]) for e in edges.values()
               if idset & {e["src"], e["dst"]} and "Signal" in (nodes.get(e["src"], {}).get("type"), nodes.get(e["dst"], {}).get("type"))]
    orig, pods, chains = outlets_of(used, nodes)
    res = {"entities": ents, "missing": missing, "theses": list(theses.values()),
           "printed_before": sorted({s["id"]: s for s in stories}.values(), key=lambda s: s["date"], reverse=True),
           "signals": signals, "independent_origins": sorted(orig), "podcasts": sorted(pods),
           **({"copy_chains": chains, "copy_chains_hint": "these outlets printed the same text (25 words or more in a "
               "row): one origin, listed once under independent_origins"} if chains else {})}
    if use_pass:
        try:
            import io, contextlib, passages
            q = q_arg or " ".join(nodes[i]["name"] for i in ids)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                passages.cmd_search([q, "--k", "30"])
            per_url, keep = collections.Counter(), []
            for r in json.loads(buf.getvalue()).get("results", []):
                per_url[r.get("url") or r.get("title")] += 1
                if per_url[r.get("url") or r.get("title")] <= 2 and len(keep) < 8:   # breadth over one long article
                    keep.append({k: r.get(k) for k in ("date", "kind", "source", "title", "url", "at")} | {"text": r["text"][:500]})
            res["archive_passages"] = keep
        except Exception as ex:   # the index is optional; the dossier still works without it
            res["archive_passages_error"] = str(ex)[:200]
    out(res)


def cmd_patterns(args):
    """patterns [--days 14] [--min 3] [--all]
    Story candidates no single article shows: entities with >= min new facts from >= 2 independent outlets in the
    window, not printed in the last 7 days (--all shows those too)."""
    get = lambda k, d: int(args[args.index(k) + 1]) if k in args else d
    days, mn, show_all = get("--days", 14), get("--min", 3), "--all" in args
    nodes, edges = load()
    cut = (datetime.date.fromisoformat(now()[:10]) - datetime.timedelta(days=days)).isoformat()
    printed = _printed_recently(nodes, edges)
    per = collections.defaultdict(list)
    for e in edges.values():
        if not live(e) or e["rel"] in PAPER_RELS or e["rel"] in ("EVIDENCE_FOR", "EVIDENCE_AGAINST", "SUPPORTS"):
            continue
        if (published(e, nodes) or "") < cut:     # backfilled history is old by its own date, so it drops out here
            continue
        for x in {e["src"], e["dst"]}:
            if nodes.get(x, {}).get("type") in ENTITY_TYPES:
                per[x].append(e)
    thesis_of = collections.defaultdict(set)
    for e in edges.values():
        if live(e) and e["rel"] in ("EVIDENCE_FOR", "EVIDENCE_AGAINST") and nodes.get(e["dst"], {}).get("type") == "Thesis":
            thesis_of[e["src"]].add(nodes[e["dst"]]["name"][:80])
            if e.get("source"): thesis_of[e["source"]].add(nodes[e["dst"]]["name"][:80])
    cands = []
    for x, es in per.items():
        if len(es) < mn or len(set().union(*(origins_of(e, nodes) for e in es))) < 2:
            continue
        orig, pods, chains = outlets_of(es, nodes)
        if len(orig) < 2:
            continue
        if x in printed and not show_all:
            continue
        others = collections.Counter(nodes.get(y, {}).get("name", y) for e in es for y in (e["src"], e["dst"])
                                     if y != x and nodes.get(y, {}).get("type") in ENTITY_TYPES)
        ths = set(thesis_of.get(x, set())).union(*(thesis_of.get(e.get("source"), set()) for e in es))
        cands.append({"id": x, "name": nodes[x]["name"], "type": nodes[x]["type"], "facts": len(es), "origins": sorted(orig), "podcasts": sorted(pods),
                      **({"copies": chains} if chains else {}),
                      "rels": dict(collections.Counter(e["rel"] for e in es).most_common(5)),
                      "with": [n for n, _ in others.most_common(6)], "theses": sorted(ths),
                      "printed_recently": x in printed,
                      "sample": [edge_view(e, nodes)["fact"] + f" ({published(e, nodes)})" for e in
                                 sorted(es, key=lambda e: published(e, nodes), reverse=True)[:5]]})
    cands.sort(key=lambda c: (-len(c["origins"]), -c["facts"]))
    out({"window_days": days, "since": cut, "candidates": cands[:25], "count": len(cands)})


def cmd_audit(args):
    """Work list for the dreaming pass: what to verify, merge, close or prune."""
    nodes, edges = load()
    edges = {k: e for k, e in edges.items() if live(e)}     # invalidated facts are history, not work
    today = datetime.date.fromisoformat(now()[:10])     # UTC, like every other date graph.py writes
    # facts resting on one source with confidence < 0.8 and not yet verified
    weak = [edge_view(e, nodes) for e in edges.values()
            if e["rel"] not in ("FROM", "CITES", "CONTAINS", "ABOUT", "PREFERS")
            and not e.get("verified") and (float(e.get("confidence") or 1) < 0.8 or e.get("grounded") == "unchecked")]
    # first those the paper leans on: their source is an article a printed story cites or an open thesis's evidence rests on
    is_ = lambda i, t: nodes.get(i, {}).get("type") == t
    used = {e["dst"] for e in edges.values() if e["rel"] == "CITES" and is_(e["src"], "Story")}
    for e in edges.values():
        if e["rel"] in ("EVIDENCE_FOR", "EVIDENCE_AGAINST") and is_(e["dst"], "Thesis") \
                and nodes[e["dst"]].get("props", {}).get("status", "open") == "open":
            used |= {x for x in (e["src"], e.get("source")) if is_(x, "Article")}
    weak.sort(key=lambda f: not used & {x.get("source") for x in [f, *edges[f["id"]].get("also", [])]})
    # duplicate candidates among entities (strict name similarity), most similar first; group pairs: one organisation's
    # name is part of the other's ("Acme" and "Acme Re": a brand and its group, rarely one entity), most facts first. A pair joined by any
    # fact (PARENT_OF) or by NOT_SAME_AS (checked in an earlier pass: two entities) is known to be two
    ents = [n for n in nodes.values() if n["type"] in ACTOR_TYPES]
    linked = {frozenset((e["src"], e["dst"])) for e in edges.values()}
    facts = collections.Counter(x for e in edges.values() for x in (e["src"], e["dst"]))
    dup, group = [], []
    for i, a in enumerate(ents):
        for b in ents[i + 1:]:
            if a["type"] == b["type"] and frozenset((a["id"], b["id"])) not in linked:
                s = name_sim(a, b, strict=True)
                if s >= 0.9:
                    dup.append({"a": a["id"], "b": b["id"], "name_similarity": round(s, 2)})
                elif a["type"] != "Person" and any(part_of(x, y) for s in (True, False)
                                                       for x in names(a, s) for y in names(b, s)):
                    group.append({"a": a["id"], "b": b["id"], "facts": facts[a["id"]] + facts[b["id"]]})
    dup.sort(key=lambda d: -d["name_similarity"])
    group.sort(key=lambda d: -d["facts"])
    # roles that may be stale: open-ended role facts older than 18 months, unless confirmed current (`current_on`) in the last
    # six months; `verified` says the source was re-read, not that the role still holds
    roles = {"CEO_OF", "MANAGING_DIRECTOR_OF", "CHAIR_OF", "WORKS_AT", "WORKED_AT", "JOINED", "PARTNER_AT", "HEAD_OF"}
    stale, checked = [], today - datetime.timedelta(days=183)
    for e in edges.values():
        try:                    # a `current_on` that is no date, or a date ahead of today, confirms nothing
            current = checked <= datetime.date.fromisoformat(str(e.get("current_on"))[:10]) <= today
        except ValueError:
            current = False
        if e["rel"] in roles and not e.get("valid_to") and not current:
            vf = (e.get("valid_from") or e.get("observed") or "")[:10]
            try:
                y, m = int(vf[:4]), int(vf[5:7]) if len(vf) >= 7 else 1
                if (today.year - y) * 12 + today.month - m > 18:
                    stale.append(edge_view(e, nodes))
            except ValueError:
                pass
    # conflicting facts: one target with several open owners; open top roles that a newer one may end (supersession)
    by = collections.defaultdict(list)
    for e in edges.values():
        if e["rel"] == "OWNS" and not e.get("valid_to"):
            by[e["dst"]].append(e)
    conflicts = [[edge_view(x, nodes) for x in v] for v in by.values() if len({x["src"] for x in v}) > 1]
    superseded = supersession(nodes, edges, edges.values())
    orphans = [brief(n) for n in nodes.values() if n["type"] in ACTOR_TYPES + ("Topic",)
               and not any(n["id"] in (e["src"], e["dst"]) for e in edges.values())]
    thin = [brief(n) for n in ents if not n.get("text")]
    # whose summaries to rewrite: the entities with the most facts about the world written in the last seven days
    week_ago = str(today - datetime.timedelta(days=7))
    new = collections.Counter(x for e in edges.values() if (e.get("created") or "")[:10] >= week_ago and not e.get("backfill")
                              and e["rel"] not in PAPER_RELS | {"EVIDENCE_FOR", "EVIDENCE_AGAINST", "SUPPORTS"}
                              for x in (e["src"], e["dst"]) if nodes.get(x, {}).get("type") in ACTOR_TYPES)
    gained = [brief(nodes[i], {"new_facts": c}) for i, c in new.most_common(20)]
    # facts whose source (or an `also` source) names a node id that no longer exists, e.g. an Article merged away
    dangling = [edge_view(e, nodes) for e in edges.values() if any(
        s and re.match(r"[a-z]+:(?!//)", str(s)) and s not in nodes for s in [e.get("source")] + [a.get("source") for a in e.get("also", [])])]
    month = str(today - datetime.timedelta(days=30))       # articles: read in runs (not backfill) in the last 30 days
    read = collections.Counter(n.get("props", {}).get("source") for n in nodes.values()
                               if n["type"] == "Article" and not n.get("backfill") and n.get("created", "") >= month)
    src_fail = [{"id": n["id"], "name": n["name"], "status": n.get("props", {}).get("status"),
                 "failures": n.get("props", {}).get("failures"), "stories": n.get("props", {}).get("stories", 0),
                 "articles": read[n["id"]]}
                for n in nodes.values() if n["type"] == "Source"]
    rules = [{"id": n["id"], "name": n["name"], "text": n.get("text"), "created": n.get("created"),
              "status": n.get("props", {}).get("status", "active")}
             for n in nodes.values() if n["type"] == "Rule"]
    # a list longer than its cap keeps its first half (in its own order; for duplicates and group pairs, the most likely)
    # and fills the rest with the next slice of the remainder each week, so items a pass leaves open don't hide the rest
    # for good; `capped` gives the full length of each list that is a slice
    week, capped = today.toordinal() // 7, {}

    def window(name, xs, cap):
        if len(xs) <= cap:
            return xs
        head, m, w = cap // 2, len(xs) - cap // 2, cap - cap // 2
        capped[name], keep = len(xs), {head + (week * w + i) % m for i in range(w)}
        return xs[:head] + [x for i, x in enumerate(xs) if i in keep]
    out({"verify_weak_facts": window("verify_weak_facts", weak, 60), "weak_count": len(weak),
         "possible_duplicates": window("possible_duplicates", dup, 40), "duplicates_count": len(dup),
         "unlinked_group_pairs": window("unlinked_group_pairs", group, 30), "group_pairs_count": len(group),
         "possibly_stale_roles": window("possibly_stale_roles", stale, 40),
         "stale_roles_hint": "a role you confirm as still current: upsert {\"edges\": [{\"id\", \"src\", \"rel\", \"dst\" as listed, "
                             f"\"current_on\": \"{today}\"}}]}}; audit skips it for 183 days",
         "conflicts": window("conflicts", conflicts, 20),
         "supersession_candidates": window("supersession_candidates", superseded, 40), "orphans": window("orphans", orphans, 40),
         "entities_without_summary": window("entities_without_summary", thin, 60), "most_new_facts": gained,
         "dangling_sources": window("dangling_sources", dangling, 40), "dangling_count": len(dangling),
         "rule_breaks": window("rule_breaks", rule_breaks(nodes, edges), 40), "capped": capped,
         "sources": src_fail, "rules": rules})


def cmd_invalidate(args):
    """invalidate <edge_id> --by <article id | reason> [--rel REL] [--src S] [--dst D]  a fact stopped being true or was
    superseded: it stays in history. With --rel/--src/--dst the corrected fact is written in the same step with the old
    one's source, quote, confidence, note and dates; if the corrected fact is refused, the old one stays valid."""
    if "--by" not in args or len(args) < 3:
        return out({"error": "usage: invalidate <edge_id> --by <article id or reason> [--rel REL] [--src S] [--dst D]"})
    eid, by = args[0], args[args.index("--by") + 1]
    nodes, edges = load()
    if eid not in edges:
        return out({"error": f"no edge {eid}"})
    fix = {k: args[args.index("--" + k) + 1] for k in ("src", "rel", "dst") if "--" + k in args}
    res = {}
    if fix:
        keep = ("src", "rel", "dst", "valid_from", "valid_to", "observed", "verified", "confidence", "source", "quote", "note", "props")
        res["corrected"] = upsert({"edges": [{k: v for k, v in edges[eid].items() if k in keep} | fix]})
        if not set(res["corrected"]["created"] + res["corrected"]["updated"]) - {eid}:
            return out(res | {"error": "corrected fact refused or unchanged (see problems); old fact left valid"})
        old, (nodes, edges) = edges[eid], load()
        for nid in res["corrected"]["created"]:      # history stays history; corroborations and the quote check carry over
            edges[nid].update({k: old[k] for k in ("backfill", "also", "grounded") if k in old})
    edges[eid]["invalid_at"] = now()
    edges[eid]["invalidated_by"] = by
    edges[eid]["updated"] = now()
    save(nodes, edges)
    out({"invalidated": edge_view(edges[eid], nodes)} | res)


def cmd_rule(args):
    """rule <name|id> helpful|harmful [--note "..."]  count a learned rule as helpful or harmful in this run (ACE-style playbook)."""
    if len(args) < 2 or args[1] not in ("helpful", "harmful"):
        return out({"error": "usage: rule <name|id> helpful|harmful [--note text]"})
    nodes, edges = load()
    i = resolve(nodes, args[0])
    if not i or nodes[i]["type"] != "Rule":
        return out({"error": "no such rule; create it with upsert (type Rule)"})
    pr = nodes[i].setdefault("props", {})
    pr[args[1]] = pr.get(args[1], 0) + 1
    if "--note" in args:
        pr.setdefault("log", []).append({"date": now()[:10], "vote": args[1], "note": args[args.index("--note") + 1][:200]})
        pr["log"] = pr["log"][-20:]
    nodes[i]["updated"] = now()
    save(nodes, edges)
    out({"rule": nodes[i]["name"], "helpful": pr.get("helpful", 0), "harmful": pr.get("harmful", 0)})


def cmd_watchlist(args):
    """watchlist  every watched entity (reader.md watch, and nodes with props.watched true) with aliases, the last name
    search and a ready query; a watch name the graph lacks is listed with id null."""
    nodes, _ = load()
    rows, seen = [], set()
    for ref in list(paths.cfg("watch") or []) + [n["id"] for n in nodes.values() if n.get("props", {}).get("watched") is True]:
        i = resolve(nodes, ref)
        if i in seen and i:
            continue
        seen.add(i)
        n = nodes.get(i, {})
        p = n.get("props", {})
        names_ = [n.get("name", ref)] + n.get("aliases", [])
        rows.append({"id": i, "name": names_[0], "type": n.get("type"), "aliases": names_[1:],
                     "name_searched": p.get("name_searched"), "name_search_hits": p.get("name_search_hits"),
                     "query": " OR ".join(f'"{x}"' for x in names_)})
    out(rows)


def cmd_searched(args):
    """searched <id|name> [--date YYYY-MM-DD] [--hits N]  record a weekly name search on the entity (props.name_searched,
    props.name_search_hits)."""
    if not args:
        return out({"error": "usage: searched <id|name> [--date YYYY-MM-DD] [--hits N]"})
    nodes, edges = load()
    i = resolve(nodes, args[0])
    if not i:
        return out({"error": "not found; a watch name the graph lacks needs its node first (upsert)"})
    val = lambda k: args[args.index(k) + 1] if args.index(k) + 1 < len(args) else ""
    d = val("--date") if "--date" in args else now()[:10]
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", d):
        return out({"error": "--date must be YYYY-MM-DD"})
    if "--hits" in args and not val("--hits").isdigit():
        return out({"error": "--hits must be a whole number"})
    pr = nodes[i].setdefault("props", {})
    pr["name_searched"] = d
    if "--hits" in args:
        pr["name_search_hits"] = int(val("--hits"))
    nodes[i]["updated"] = now()
    save(nodes, edges)
    out({"id": i, "name_searched": d, "name_search_hits": pr.get("name_search_hits")})


def _days(a, b):
    import datetime as dt
    return (dt.date.fromisoformat(b[:10]) - dt.date.fromisoformat(a[:10])).days


def _brier(th, outcome):
    """Final and time-averaged Brier score of one resolved thesis. Each probability in props.history
    holds from its date until the next entry or the resolution date."""
    pr = th.get("props", {})
    hist = sorted((h for h in pr.get("history", []) if "probability" in h), key=lambda h: h["date"])
    end = pr.get("resolved_on") or pr.get("resolves") or now()[:10]
    if not hist:
        return None
    final = hist[-1]["probability"]
    total = weight = 0.0
    for i, h in enumerate(hist):
        until = hist[i + 1]["date"] if i + 1 < len(hist) else end
        w = max(_days(h["date"], until), 1)
        total += w * (h["probability"] - outcome) ** 2
        weight += w
    return {"final_p": final, "final_brier": round((final - outcome) ** 2, 4),
            "time_avg_brier": round(total / weight, 4), "days_tracked": _days(hist[0]["date"], end)}


def cmd_score(args):
    """score  the Fold's own track record: Brier scores of resolved theses, and the early-signal log
    (what it published first, whether others reported it later, and how many days later)."""
    nodes, _ = load()
    today = now()[:10]
    resolved, open_ = [], []
    for n in nodes.values():
        if n["type"] != "Thesis":
            continue
        pr = n.get("props", {})
        st = pr.get("status", "open")
        if st in ("resolved_true", "resolved_false"):
            b = _brier(n, 1.0 if st == "resolved_true" else 0.0)
            if b:
                resolved.append({"thesis": n["name"], "outcome": st[9:], "resolved_on": pr.get("resolved_on"), **b})
        elif st == "open":
            open_.append({"thesis": n["name"], "p": pr.get("probability"), "resolves": pr.get("resolves"),
                          "days_left": _days(today, pr["resolves"]) if pr.get("resolves") else None,
                          "moves": max(len(pr.get("history", [])) - 1, 0)})
    theses = {"resolved": sorted(resolved, key=lambda r: r.get("resolved_on") or ""),
              "open": sorted(open_, key=lambda r: r["days_left"] if r["days_left"] is not None else 99999),
              "baseline_brier": 0.25}
    if resolved:
        theses["mean_final_brier"] = round(sum(r["final_brier"] for r in resolved) / len(resolved), 4)
        theses["mean_time_avg_brier"] = round(sum(r["time_avg_brier"] for r in resolved) / len(resolved), 4)
    sig = {"open": [], "confirmed": [], "refuted": [], "expired": []}
    week_ago = str(datetime.date.fromisoformat(today) - datetime.timedelta(days=7))
    for n in nodes.values():
        if n["type"] != "Signal":
            continue
        pr = n.get("props", {})
        st = pr.get("status", "open")
        pub = pr.get("published")
        row = {"id": n["id"], "signal": n["name"], "kind": pr.get("kind"), "published": pub}
        if st == "confirmed" and pub and pr.get("confirmed_on"):
            row.update(confirmed_on=pr["confirmed_on"], confirmed_by=pr.get("confirmed_by"),
                       lead_days=_days(pub, pr["confirmed_on"]))
        elif st == "open" and pub:
            row["age_days"] = _days(pub, today)
            if row["age_days"] > 90:
                st = "expired"
            elif row["age_days"] >= 7:      # searched once a week: due unless checked (last_checked) in the last 7 days
                row.update(last_checked=pr.get("last_checked"), due=not week_ago < str(pr.get("last_checked") or "")[:10] <= today)
        sig.setdefault(st, []).append(row)
    leads = [r["lead_days"] for r in sig["confirmed"] if "lead_days" in r]
    decided = len(sig["confirmed"]) + len(sig["refuted"]) + len(sig["expired"])
    summary = {"published": sum(len(v) for v in sig.values()), "confirmed": len(sig["confirmed"]),
               "hit_rate": round(len(sig["confirmed"]) / decided, 2) if decided else None,
               "median_lead_days": sorted(leads)[len(leads) // 2] if leads else None}
    out({"theses": theses, "signals": {"summary": summary, **sig}})


SYNC_KEYS = ("url", "feed", "kind", "group", "lang", "cadence", "status")


def seed_from_instance(nodes, edges, sync=False):
    """Adds what the instance's files declare and the graph lacks: a Source node per sources.json entry and an
    open Thesis per theses.json entry. Never overwrites: once a node exists, the graph (its counters, status,
    history) is the truth and the file is only its starting point. Returns the ids created."""
    ts, made = now(), []
    for s in paths.sources_file()["sources"]:
        if not s.get("name"):
            continue
        sid = s.get("id") or f"source:{slug(s['name'])}"
        if sid in nodes:
            if sync:      # the file's address and status win; counters (last_read, failures, articles) stay
                pr = nodes[sid].setdefault("props", {})
                new = {k: s[k] for k in SYNC_KEYS if k in s and pr.get(k) != s[k]}
                if new:
                    pr.update(new); nodes[sid]["updated"] = ts; made.append(sid + " (synced)")
            continue
        props = {k: v for k, v in s.items() if k not in ("id", "name", "text")}
        props.setdefault("status", "active")
        props.setdefault("cadence", "daily")
        props["scope"] = s.get("scope") if s.get("scope") in SCOPES else "private"
        nodes[sid] = {"id": sid, "type": "Source", "name": s["name"], "text": s.get("text", ""), "props": props,
                      "created": ts, "updated": ts}
        made.append(sid)
    for t in paths.load_json("theses.json", []):
        if not t.get("name") or not t.get("claim"):
            continue
        tid = t.get("id") or f"thesis:{slug(t['name'])}"
        if tid in nodes or resolve(nodes, t["name"]):
            continue
        p = float(t.get("probability", 0.5))
        nodes[tid] = {"id": tid, "type": "Thesis", "name": t["name"], "text": t["claim"],
                      "props": {"claim": t["claim"], "probability": p, "resolves": t.get("resolves"), "status": "open",
                                "origin": t.get("origin", "reader"), "scope": t.get("scope") if t.get("scope") in SCOPES else "private",
                                "history": [{"date": ts[:10], "probability": p, "why": t.get("why", "seed thesis")}]},
                      "created": ts, "updated": ts}
        made.append(tid)
    return made


def cmd_seed(args):
    """seed [--sync] [--no-embed]  add Source nodes from sources.json and Thesis nodes from theses.json that the graph
    doesn't have yet. --sync also copies url, feed, kind, group, lang, cadence and status of existing sources from the file."""
    nodes, edges = load()
    made = seed_from_instance(nodes, edges, sync="--sync" in args)
    if made:
        save(nodes, edges)
        if "--no-embed" not in args:
            sync_vecs(nodes, edges)
    out({"created": made, "home": ROOT})


def cmd_help(args):
    out({"commands": {
        "brief [--out FILE] [--page N]": "START HERE: start-up view (reader, rules, open questions, recent answers, open theses, what was printed, reactions, facts since last issue, key entities); alone as JSON; --out writes the JSON to FILE and prints it as text, in pages that each name the next",
        "dossier <id|name>... [--days 90] [--q \"archive question\"] [--no-passages]": "before writing a story: its entities' recent and older facts with outlets, conflicts, invalidations, linked theses, earlier stories, signals, archive passages",
        "patterns [--days 14] [--min 3] [--all]": "story candidates from the memory: entities with several new facts from >= 2 independent outlets, not printed in the last 7 days",
        "audit": "work list for the Saturday dreaming pass (weak facts, those behind printed stories and open theses first; duplicates, group pairs, stale roles, conflicts, orphans, the 20 entities with the most new facts of the week)",
        "stats": "counts by node type and relation",
        "search \"text\" [--type T] [--k N] [--edges]": "find by meaning and name; --edges includes facts",
        "get <id|name>": "a node with its facts",
        "neighbors <id|name> [--depth N] [--rel REL]": "surrounding subgraph",
        "path <a> <b>": "shortest connection between two entities",
        "timeline <id|name> [--asof YYYY-MM-DD] [--history]": "facts in date order; --asof = what the paper knew that day",
        "invalidate <edge_id> --by <article|reason> [--rel REL] [--src S] [--dst D]": "a fact stopped being true or was superseded (kept in history; use delete only for extraction errors); with --rel/--src/--dst also writes the corrected fact with the same source, quote and confidence",
        "rule <name> helpful|harmful [--note]": "count a learned rule's effect in this run",
        "watchlist": "every watched entity (reader.md watch, props.watched) with aliases, last name search, a ready query",
        "searched <id|name> [--date D] [--hits N]": "record the weekly name search on the entity",
        "score": "track record: Brier scores of resolved theses; early-signal log (hit rate, lead days, open signals to check)",
        "list --type T [--where k=v] [--from D] [--to D] [--k 200]": "nodes of a type, by props.date when they have one; --from/--to: only those dated in that span or running into it (end_date); what is cut or left out is said on stderr",
        "changes --since YYYY-MM-DD": "what was added or changed",
        "seen <url>...": "which addresses are done: stored as an Article, or read by a reporter of an earlier issue run",
        "upsert [file.json]": "add/update {nodes:[], edges:[]} (stdin if no file); embeds automatically",
        "--as reporter|editor (any write command; FOLD_ROLE)": "the writer's role, the editor without one: a reporter writes facts about the world, never Rule, Reader, Thesis, Question, Story, Issue or Signal nodes, never changes a known Source",
        "merge <keep> <drop>": "resolve duplicates",
        "delete <id|name>...": "remove nodes (with their facts) or edges",
        "reindex": "rebuild the vector cache; --new: embed only what is missing or changed",
        "seed [--sync] [--no-embed]": "add Source nodes from sources.json and Thesis nodes from theses.json that the graph lacks; --sync also updates existing sources' url, feed, kind, group, lang, cadence, status from the file (counters stay)"},
        "node_shapes": {
            "Rule": "name = the lesson in a few words, text = the rule and why, props {origin, source: reply:<doc id>|answer:<doc id>|runs/<date>-<kind>.json|engine:<version> (required on every Rule write; never an article), helpful, harmful, status: retired (kept, but left out of brief; a write with text and no status makes it active again)}",
            "Thesis": "name, text = claim, props {claim, probability, resolves, status: open|resolved_true|resolved_false|withdrawn, origin: reader|editor, history: [{date, probability, why}]}",
            "Signal": "name = the claim, text = what was seen where, props {published, kind, status: open|confirmed|refuted, confirmed_on, confirmed_by, last_checked}",
            "Source": "props {url, feed, kind, group, lang, cadence, status, last_read, failures, failed_on, stories} (fetch.py sources sets last_read, failures, failed_on; audit counts its articles of the last 30 days)",
            "Story": "name = headline, text = deck, props {date, issue, kicker, position, reactions: {more, less, off} counts from the page}; edges CITES articles, ABOUT entities",
            "Question": "name = the question as asked, text = why it was asked, props {qid, options, asked: [dates], status: open|answered|unanswered|dropped, answer, answered_on, acted: what changed, repeat: 'weekly' (asked again each week until answered; brief marks it due)}",
            "Issue": "name, props {number, date, kind: issue|week-ahead, url}; edges CONTAINS stories",
            "Article": "name = headline, text = dense summary, props {url, published, lang, source, kind?, show?}; edge FROM its Source",
            "Event": "name, props {date, end_date, kind, location, short: the event in at most 28 characters, for the widget}",
            "Regulator": "a supervisor, agency, ministry, court or parliament acting as such; name, text",
            "Policy": "an act, rule, standard, decision or consultation: name, props {kind: act|rule|standard|decision|consultation, status: proposed|consulting|adopted|in_force|withdrawn, jurisdiction, in_force_from}",
            "Project": "a public or industrial project (a plant, a grid line, a programme): name, props {kind, location, capacity, status: planned|approved|building|operating|cancelled}"},
        "policy_relations": "Regulator|Company|Person PROPOSED Policy; CONSULTED_ON Policy (opened it, or responded); APPROVED Policy|Project; DECIDED Policy|Project (a ruling, a rejection: say which in props.outcome); Company LAUNCHED_PROJECT Project; Policy APPLIES_TO Company|Topic|Project. Dates: valid_from = the day of the act.",
        "relations": RELS,
        "node": {"type": CORE_TYPES, "fields": "id?, type, name, aliases[], text, props{scope: private|team (private when left out), ...}, sources[]"},
        "edge": {"fields": "src, rel (UPPER_SNAKE), dst, valid_from?, valid_to?, confidence 0-1, source (Article id or URL), quote (short verbatim source wording), note, verified (date checked in a dreaming pass), current_on (date a role was confirmed still current). A quote is checked against the article text cached by fetch.py article (grounded: exact|alnum|unchecked); a quote that is not in the text is refused"}})


SHORT_EVENT = 28   # the widget's room for a date (widget.py LIMITS["date"])
WRITES = {"upsert", "merge", "delete", "reindex", "invalidate", "rule", "seed", "searched"}

def reporter_refusal(c, args):
    """A reporter's merge, delete, invalidate or rule count that touches the editor's nodes (or a Source): why not."""
    if c in ("rule", "seed", "searched"):
        return f"a reporter doesn't {c} (rules, sources, theses and the watch record are the editor's)"
    if c not in ("merge", "delete", "invalidate"):
        return None
    nodes, edges = load()
    refs = args[:1] if c == "invalidate" else [a for a in args if not a.startswith("--")]
    ids = {x for r in refs for x in ([edges[r]["src"], edges[r]["dst"]] if r in edges else [resolve(nodes, r)]) if x}
    hit = sorted({nodes[i]["type"] for i in ids if i in nodes} & (EDITOR_TYPES | {"Source"}))
    return f"a reporter changes facts about the world, never {', '.join(hit)} nodes: the editor does" if hit else None


if __name__ == "__main__":
    cmds = {k[4:]: v for k, v in globals().items() if k.startswith("cmd_")}
    roles = [ROLE]      # the writer's role: --as reporter|editor or --as=..., and FOLD_ROLE; the lowest wins
    while any(a == "--as" or a.startswith("--as=") for a in sys.argv):
        k = next(i for i, a in enumerate(sys.argv) if a == "--as" or a.startswith("--as="))
        roles.append(sys.argv[k][5:] if sys.argv[k].startswith("--as=") else (sys.argv[k + 1:k + 2] or [""])[0])
        del sys.argv[k:k + (1 if sys.argv[k].startswith("--as=") else 2)]
    bad = [r for r in roles if r not in ("reporter", "editor")]
    if bad:
        out({"error": f"unknown role {bad[0]!r}: --as reporter or --as editor"}); sys.exit(1)
    ROLE = "reporter" if "reporter" in roles else "editor"
    c = sys.argv[1] if len(sys.argv) > 1 else "help"
    if c not in cmds or {"-h", "--help"} & set(sys.argv):     # `seed --help` must not seed
        c = "help"
    if c in WRITES:
        with locked():
            why = ROLE == "reporter" and reporter_refusal(c, sys.argv[2:])
            out({"error": why}) if why else cmds[c](sys.argv[2:])
    else:
        cmds[c](sys.argv[2:])
