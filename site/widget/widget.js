// The Morning Fold: today's edition on the Home Screen. Each run publishes data.json (engine/tools/widget.py); the widget only draws it.
// Everything about the paper comes from the data: masthead, language and labels, colours, page links.
const FULL = { maxWidth: "infinity", maxHeight: "infinity" };
const DEFAULT = { paper: { light: "#F6F1E8", dark: "#0F1527" }, page: { light: "#FCFAF5", dark: "#151C31" }, ink: { light: "#1A2130", dark: "#E4E8EF" },
  muted: { light: "#5D6678", dark: "#9AA4B8" }, accent: { light: "#2B4C8C", dark: "#8FB0EC" }, sun: { light: "#D8662F", dark: "#F0A86A" } };   // the engine's issue colours
// The mark: the f with the sun rising off it, on a 16-unit square (x, y from 0 to 1 in its frame).
const F16 = (...steps) => steps.map(([k, ...n]) => [k, ...n.map(v => v / 16)]);
const MARK_F = F16(["M", 4, 14], ["L", 4, 5.6], ["C", 4, 2.7, 5.8, 1, 8.6, 1], ["L", 10, 1], ["L", 10, 2.2], ["L", 8.8, 2.2], ["C", 7.7, 2.2, 7, 3.2, 7, 5.6], ["L", 7, 14], ["Z"],
  ["M", 2, 6], ["L", 9, 6], ["L", 9, 7], ["L", 2, 7], ["Z"], ["M", 2, 13], ["L", 9, 13], ["L", 9, 14], ["L", 2, 14], ["Z"]);
const MARK_SUN = [["M", 13.4 / 16, 3.6 / 16], ["A", 11 / 16, 3.6 / 16, 2.4 / 16, 0, 360], ["Z"]];
// The mf mark (docs/brand/icon.svg), 1.80 wide to 1 high, for wherever the widget has room; the f above is for small spaces.
const MF_RATIO = 1.8151, MARK_MF = [["M",0.1869,0.4092],["L",0.1869,0.975],["L",0.2116,0.975],["L",0.2116,1.0],["L",0.0025,1.0],["L",0.0025,0.975],["L",0.0524,0.975],["L",0.0524,0.4342],["L",0.0025,0.4342],["L",0.0025,0.4092],["L",0.1869,0.4092],["Z"],["M",0.3885,0.5896],["L",0.3885,0.975],["L",0.4129,0.975],["L",0.4129,1.0],["L",0.2293,1.0],["L",0.2293,0.975],["L",0.2541,0.975],["L",0.2541,0.6025],["Q",0.2541,0.5485,0.252,0.5209],["Q",0.2498,0.4933,0.2456,0.4837],["Q",0.2414,0.474,0.2346,0.474],["Q",0.2254,0.474,0.2169,0.4923],["Q",0.2084,0.5106,0.2015,0.5437],["Q",0.1946,0.5768,0.1908,0.6205],["Q",0.1869,0.6641,0.1869,0.7142],["L",0.1773,0.7142],["Q",0.1773,0.6648,0.1816,0.6095],["Q",0.1858,0.5543,0.1978,0.5058],["Q",0.2099,0.4573,0.2332,0.4268],["Q",0.2566,0.3963,0.2944,0.3963],["Q",0.3287,0.3963,0.3493,0.4214],["Q",0.3698,0.4464,0.3792,0.4901],["Q",0.3885,0.5338,0.3885,0.5896],["Z"],["M",0.5899,0.5896],["L",0.5899,0.975],["L",0.6397,0.975],["L",0.6397,1.0],["L",0.431,1.0],["L",0.431,0.975],["L",0.4561,0.975],["L",0.4561,0.6025],["Q",0.4561,0.5485,0.4542,0.5209],["Q",0.4522,0.4933,0.4478,0.4837],["Q",0.4434,0.474,0.4363,0.474],["Q",0.4271,0.474,0.4186,0.4923],["Q",0.4101,0.5106,0.4032,0.5437],["Q",0.3963,0.5768,0.3924,0.6205],["Q",0.3885,0.6641,0.3885,0.7142],["L",0.3797,0.7142],["Q",0.3797,0.6648,0.3836,0.6095],["Q",0.3875,0.5543,0.399,0.5058],["Q",0.4105,0.4573,0.4338,0.4268],["Q",0.4572,0.3963,0.4957,0.3963],["Q",0.5301,0.3963,0.5506,0.4214],["Q",0.5711,0.4464,0.5805,0.4901],["Q",0.5899,0.5338,0.5899,0.5896],["Z"],["M",0.6755,1.0],["L",0.6755,0.343],["Q",0.6755,0.2461,0.702,0.1744],["Q",0.7286,0.1028,0.7744,0.0633],["Q",0.8202,0.0239,0.8786,0.0239],["Q",0.9125,0.0239,0.9368,0.0502],["Q",0.961,0.0765,0.9739,0.1147],["Q",0.9868,0.1529,0.9868,0.1895],["Q",0.9868,0.2531,0.964,0.2868],["Q",0.9412,0.3206,0.9143,0.3206],["Q",0.8984,0.3206,0.8819,0.3077],["Q",0.8655,0.2949,0.8543,0.2679],["Q",0.8432,0.2409,0.8432,0.1992],["Q",0.8432,0.1414,0.8637,0.1089],["Q",0.8842,0.0765,0.9108,0.0765],["Q",0.9292,0.0765,0.9465,0.09],["Q",0.9638,0.1035,0.975,0.1289],["Q",0.9861,0.1542,0.9861,0.1895],["L",0.9727,0.1895],["Q",0.9727,0.1504,0.9608,0.1189],["Q",0.949,0.0874,0.9299,0.0688],["Q",0.9108,0.0502,0.8892,0.0502],["Q",0.8591,0.0502,0.84,0.0804],["Q",0.8209,0.1106,0.8119,0.1677],["Q",0.8029,0.2249,0.8029,0.3064],["L",0.8029,1.0],["L",0.6755,1.0],["Z"],["M",0.6118,1.0],["L",0.6118,0.975],["L",0.8878,0.975],["L",0.8878,1.0],["L",0.6118,1.0],["Z"],["M",0.6118,0.4342],["L",0.6118,0.4092],["L",0.9019,0.4092],["L",0.9019,0.4342],["L",0.6118,0.4342],["Z"]];   // its box ends on the glyphs' baseline
const MARK_MF_SUN = [["M", 0.9126, 0.1587], ["A", 0.9126, 0.1587, 0.1541, 0, 360], ["Z"]];
const markMF = (height, label = TITLE) => ZStack({ width: Math.round(height * MF_RATIO), height, label }, Path({ d: MARK_MF, fill: C.ink }), Path({ d: MARK_MF_SUN, fill: C.sun }));
const mark = size => ZStack({ width: size, height: size, label: "The Morning Fold" }, Path({ d: MARK_F, fill: C.ink }), Path({ d: MARK_SUN, fill: C.sun }));
const LABELS = { listen: "Listen", brief: "In brief", story: "Story", forecast: "Forecast", today: "Today",
  from: "From", week: "Week ahead", empty: "Next issue in the morning" };
const TITLE = "The Morning Fold";
const hex = c => typeof c === "string" && /^#[0-9a-fA-F]{6}$/.test(c);
const mix = (a, b, t) => "#" + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, "0")).join("");
let C = DEFAULT, well = { light: mix(DEFAULT.paper.light, DEFAULT.ink.light, 0.1), dark: mix(DEFAULT.paper.dark, DEFAULT.ink.dark, 0.1) };
const t = (s, font, weight, o = {}) => Text(String(s), { font, weight, color: C.ink, lineLimit: 1, ...o });
const serif = (s, font, weight, o = {}) => t(s, font, weight, { design: "serif", ...o });
const mono = (s, font, o = {}) => t(s, font, "medium", { design: "monospaced", color: C.muted, ...o });
const LEFT = { textAlign: "leading", maxWidth: "infinity", frameAlign: "leading" };
const DAY = 86400000;
const dayAt = (year, month, day) => Date.UTC(year, month - 1, day) / DAY;
const FORMATS = new Map(), formatOf = (locale, options) => { const key = locale + JSON.stringify(options); if (!FORMATS.has(key)) { let f; try { f = new Intl.DateTimeFormat(locale, options); } catch (e) { f = new Intl.DateTimeFormat("en", options); } FORMATS.set(key, f); } return FORMATS.get(key); };
const dayOf = (when, zone) => {
  if (typeof when === "string" && /^\d{4}-\d{2}-\d{2}$/.test(when)) return dayAt(+when.slice(0, 4), +when.slice(5, 7), +when.slice(8, 10));
  const date = new Date(when ?? NaN), p = {};
  if (isNaN(date)) return NaN;
  for (const { type, value } of formatOf("en-US", { timeZone: zone, year: "numeric", month: "numeric", day: "numeric" }).formatToParts(date)) p[type] = +value;
  return dayAt(p.year, p.month, p.day);
};
const sayDay = (day, locale, options = { weekday: "short", month: "short", day: "numeric" }) => formatOf(locale, { ...options, timeZone: "UTC" }).format(new Date(day * DAY));
const midnights = (now, n = 3) => Array.from({ length: n }, (_, i) => { const d = new Date(now); return { at: new Date(d.getFullYear(), d.getMonth(), d.getDate() + i + 1).getTime() + 1000, state: {} }; });
const safe = u => (typeof u === "string" && /^https:\/\/claude\.ai\//.test(u) ? u : "");
const link = (u, node) => (u ? Link(u, node) : node);   // no Link without an address
const str = (v, n) => (typeof v === "string" ? v.trim().slice(0, n) : "");

// The Lock Screen and the large sizes turn through the edition by themselves: one page every ROT minutes, the lead
// first, from the moment the edition arrived (timeline entries iOS plays with no code running; a widget can't scroll).
const ROT = 15, ROTS = 48, TURNS = ["large", "extraLarge", "extraWide"], LOCKS = ["rectangular", "inline"];
const turn = (now, since, n) => Math.max(0, Math.floor((now - (since || now)) / (ROT * 60000))) % n;
const lockPick = ctx => { const m = model(ctx); if (m.empty) return null;
  const items = m.is.week ? m.dates : [...m.stories, ...m.brief];
  if (!items.length) return { meta: m.title, text: m.is.week ? m.L.week : m.title };   // an edition with nothing to turn
  const x = items[turn(ctx.now, m.is.since, items.length)];
  const meta = m.old ? m.L.from + " " + m.short(m.is.date) : x.kind === "date" ? m.wday(x.date) : x.meta.split(" · ")[0];
  return { meta, text: x.text }; };
const smallF = () => Text("mf", { font: 15, weight: "bold", design: "serif", label: TITLE });

// ---- shared by the layout variants: the edition as rows, the empty state, the tabs ----
const PCT = p => Math.round(p * 100);
// The edition, read once per render: colours set, labels, dates, and every page as a row with a tab, a meta line and a title.
const model = ctx => {
  const is = ctx.state.issue;
  C = is ? is.colors : DEFAULT;
  well = { light: mix(C.paper.light, C.ink.light, 0.1), dark: mix(C.paper.dark, C.ink.dark, 0.1) };
  const L = is ? is.labels : LABELS, title = is ? is.title : TITLE, locale = (is && is.lang) || ctx.locale;
  const base = { containerBackground: { linear: [C.paper, C.paper] }, tint: C.accent, color: C.ink, lineGap: 2, padding: 4, ...FULL, spacing: 0, align: "leading" };
  const m = { is, L, title, locale, base, f: ctx.family, H: ctx.height, W: ctx.width };
  m.empty = !is || (!is.week && !is.stories.length) || (is.week && !is.dates.length && !is.theses.length && !is.audio);
  if (m.empty) return m;
  const today = dayOf(ctx.now, ctx.timeZone), day = dayOf(is.date, "UTC");
  const short = d => sayDay(dayOf(d, "UTC"), locale, { month: "short", day: "numeric" });
  const wday = d => sayDay(dayOf(d, "UTC"), locale, { weekday: "short", month: "short", day: "numeric" });
  Object.assign(m, { today, day, short, wday, old: today - day > (is.week ? 6 : 0), when: sayDay(day, locale),
    home: is.week ? is.url : is.url && is.url.replace(/#.*$/, "") + "#p0" });
  m.stamp = (m.old ? L.from + " " + short(is.date) : m.when);
  const due = is.dates.map(x => ({ ...x, n: dayOf(x.date, "UTC") - today })).filter(x => (x.n >= 0 || dayOf(x.end, "UTC") >= today) && x.n <= 20);
  m.due = due;
  // large and up turn their lead through the stories, a page every ROT minutes, as the Lock Screen does
  const cur = TURNS.includes(ctx.family) && !is.week && is.stories.length > 1 ? turn(ctx.now, is.since, is.stories.length) : 0;
  m.stories = is.stories.map((s, i) => ({ kind: "story", tab: String(s.page), meta: s.kicker || L.story + " " + s.page, text: s.short, headline: s.headline, url: s.url, lead: i === cur, page: s.page }));
  m.listen = is.audio ? { kind: "listen", tab: "▶", meta: L.listen, text: L.listen, url: is.audio } : null;
  m.dates = due.map(x => ({ kind: "date", tab: String(new Date(dayOf(x.date, "UTC") * DAY).getUTCDate()), meta: x.n <= 0 ? L.today : wday(x.date), text: x.title, url: x.url, date: x.date, n: x.n }));
  m.brief = is.brief.map(s => ({ kind: "brief", tab: "·", meta: L.brief, text: s.short, url: s.url }));
  m.theses = is.theses.map(x => ({ kind: "thesis", tab: String(PCT(x.p)), meta: L.forecast + " · " + PCT(x.p) + "%", text: x.short, url: x.url, history: x.history, p: x.p }));
  return m;
};
const emptyView = m => {
  const f = m.f, big = f === "large" || f === "extraLarge" || f === "extraWide";
  const paper = f === "small" ? mark(28) : markMF(f === "extraLarge" ? 110 : big ? 64 : 44, m.title);
  const side = f === "medium" || f === "extraWide", words = VStack({ align: "leading", spacing: 8, ...FULL, frameAlign: "topLeading" }, f === "small" ? paper : serif(m.title, big ? 20 : 15, "bold", { lineLimit: 2, ...LEFT }),
    side || f === "small" ? null : paper, Spacer(), serif(m.L.empty, big ? 28 : f === "small" ? 15 : 20, "semibold", { lineLimit: 4, ...LEFT }));
  return side ? HStack({ ...m.base, spacing: 16, align: "center" }, words, paper) : VStack(m.base, words);
};
// The tab: each kind of page has its own mark in the same rounded box. A story is a page with its corner folded down,
// with its number (the lead's filled in the accent); a brief is a dot; a date is a calendar leaf, a band
// of the accent over the day; a forecast is its percent over a bar as long as it; listening is the accent's play sign.
const box = (size, fill, align, ...kids) => ZStack({ align, width: size, height: size, background: fill, cornerRadius: size / 4 }, ...kids);
const num = (s, size, color, o) => mono(s, size >= 32 ? 15 : 13, { weight: "bold", color, monospacedDigit: true, ...o });
const plate = (x, size = 32) => {
  const k = Math.round(size * 0.3);
  if (x.kind === "story") return box(size, x.lead ? C.accent : well, "topTrailing", num(x.tab, size, x.lead ? C.paper : C.ink, FULL),
    Path({ d: [["M", 0, 0], ["L", 1, 1], ["L", 0, 1], ["Z"]], fill: x.lead ? C.paper : C.accent, width: k, height: k }));
  if (x.kind === "brief") return box(size, well, "center", Circle({ fill: C.muted, width: 6, height: 6 }));
  if (x.kind === "date") return box(size, well, "top", num(x.tab, size, C.ink, { ...FULL, padding: { top: Math.round(size * 0.25) } }),
    Rectangle({ fill: C.accent, height: Math.round(size * 0.25), maxWidth: "infinity" }));
  if (x.kind === "thesis") return box(size, well, "bottomLeading", num(x.tab, size, C.ink, { ...FULL, padding: { bottom: 3 } }),
    Rectangle({ fill: C.accent, height: 3, width: Math.max(2, Math.round(size * (x.p || 0))) }));
  return box(size, well, "center", num(x.tab, size, C.accent));
};
const fold = (h = 2) => Rectangle({ fill: { color: C.ink, opacity: 0.85 }, height: h, maxWidth: "infinity" });
const spark = (m, x, w, h = 26) => x.history && x.history.length > 1
  ? Chart({ type: "line", data: [...x.history], color: C.accent, xAxis: false, yAxis: false, domain: [0, 1], lineWidth: 2, mark: { at: -1, dot: 6 }, width: w, height: h, label: m.is.lang === "de" ? "Prognoseverlauf" : "Forecast history" }) : null;
// the week ahead leads with its next date; with none, with its own name
const weekLead = m => { const next = m.dates[0];
  return next ? { kicker: m.L.week + " · " + m.wday(next.date), short: next.text, headline: "", url: next.url, item: next } : { kicker: m.title, short: m.L.week, headline: "", url: m.home }; };
const storyLead = m => { const s = m.stories.find(x => x.lead); return { kicker: s.meta, short: s.text, headline: s.headline, url: s.url, item: s }; };
// The lockup (docs/brand/lockup-italic-*.svg): the mark stands on the name's baseline, 1.55 of its capital heights
// tall and 0.39 of them before it; a leading article is italic, the rest upright ("The" Morning Fold).
const CAP = 0.7;   // the capital height of the widget's fonts, per point of type size
const withMF = (size, ...words) => HStack({ spacing: Math.round(0.39 * CAP * size), align: "baseline" }, markMF(Math.round(1.55 * CAP * size), ""), ...words);   // the words say it
const lockup = (title, size) => { const a = /^(The|A|An|Die|Der|Das|Le|La|Les|Il|Lo|El|Los|Las|De|Het)\s+(.+)$/.exec(title);
  const name = o => serif(o.s, size, "medium", { italic: o.i, lineLimit: 1, minScale: 0.8 });
  return withMF(size, HStack({ spacing: Math.round(0.25 * size), align: "baseline" }, a ? name({ s: a[1], i: true }) : null, name({ s: a ? a[2] : title }))); };
// The calendar: two weeks from this Monday (on a Sunday, from tomorrow), a bar under each day with dates due, its
// length the count; a day with dates opens the first of them.
const gridH = (ch, weeks = 2) => 16 + weeks * ch + 4;
const grid = (m, gw, ch, links, weeks = 2) => { const cw = gw / 7, wd = (new Date(m.today * DAY).getUTCDay() + 6) % 7, start = wd === 6 ? m.today + 1 : m.today - wd;
  const count = {}, firstUrl = {};
  for (const x of m.dates) { const d = dayOf(x.date, "UTC"); count[d] = (count[d] || 0) + 1; if (!firstUrl[d]) firstUrl[d] = x.url; }
  const cell = d => { const k = count[d] || 0, past = d < m.today, now = d === m.today;
    const body = VStack({ spacing: 3, width: cw, height: ch, background: now ? well : null, cornerRadius: 6 },
      mono(String(new Date(d * DAY).getUTCDate()), 13, { weight: k ? "bold" : "medium", color: k ? C.accent : past ? C.muted : C.ink, monospacedDigit: true }),
      Capsule({ fill: C.accent, width: Math.min(cw - 8, 4 + 5 * Math.max(0, k - 1)), height: 4, hidden: !k }));
    return links && k ? link(firstUrl[d], body) : body; };
  return VStack({ spacing: 2, width: gw },
    HStack({ spacing: 0 }, Array.from({ length: 7 }, (_, i) => mono(sayDay(start + i, m.locale, { weekday: "narrow" }), 13, { color: C.muted, width: cw, textAlign: "center" }))),
    HStack({ spacing: 0 }, Array.from({ length: 7 }, (_, i) => cell(start + i))),
    weeks > 1 ? HStack({ spacing: 0 }, Array.from({ length: 7 }, (_, i) => cell(start + 7 + i))) : null); };

widget = {
  layout: 2,
  initialState: { issue: null }, refreshMinutes: 180,
  async load(ctx) {
    const d = storage.get("data", null);
    if (!d || typeof d !== "object" || typeof d.date !== "string" || isNaN(dayOf(d.date, "UTC"))) return;
    const arr = (a, n) => (Array.isArray(a) ? a : []).filter(x => x && typeof x === "object").slice(0, n), url = safe(d.url);
    const week = d.kind === "week", labels = { ...LABELS }, colors = {};
    for (const k in LABELS) if (d.labels && str(d.labels[k], 60)) labels[k] = str(d.labels[k], 60);
    for (const k in DEFAULT) { const c = d.colors && d.colors[k] || {}; colors[k] = { light: hex(c.light) ? c.light : DEFAULT[k].light, dark: hex(c.dark) ? c.dark : DEFAULT[k].dark }; }
    // the widget sits on the paper's ground, as the edition does; a theme that sets its page but no paper keeps its page
    const own = d.colors || {}; if (!own.paper && own.page) colors.paper = colors.page;
    const prev = ctx.state.issue, since = prev && prev.date === d.date && prev.week === week && prev.since ? prev.since : ctx.now;
    ctx.state.issue = { date: d.date, week, since, url, title: str(d.title, 40) || TITLE, lang: str(d.lang, 12), labels, colors, audio: safe(d.audio),
      stories: week ? [] : arr(d.stories, 8).filter(s => str(s.short, 60)).map((s, i) => ({ page: +s.page || i + 1, kicker: str(s.kicker, 60), short: str(s.short, 60), headline: str(s.headline, 200) || str(s.short, 60), url: safe(s.url) || url })),
      brief: week ? [] : arr(d.brief, 12).filter(s => str(s.short, 60)).map(s => ({ short: str(s.short, 60), url: safe(s.url) || url })),
      dates: arr(d.dates, 12).filter(x => str(x.title, 40) && !isNaN(dayOf(x.date, "UTC"))).map(x => ({ date: x.date, end: str(x.end, 10), title: str(x.title, 40), url: safe(x.url) || url })),
      theses: arr(d.theses, 12).filter(x => str(x.short, 40) && typeof x.p === "number").map(x => ({ short: str(x.short, 40), p: Math.min(1, Math.max(0, x.p)), url: safe(x.url) || url,
        history: (Array.isArray(x.history) ? x.history : []).filter(v => typeof v === "number").slice(-12).map(v => Math.min(1, Math.max(0, v))) })) };
  },
  // the pages turn every ROT minutes, 12 hours ahead on the Lock Screen and 3 on the large sizes (the iPhone holds about
  // 400,000 characters of pictures a size; a reload every 3 hours goes on from there); elsewhere only the day turns
  timeline(ctx) { const f = ctx.family, is = ctx.state.issue, step = ROT * 60000;
    const turning = is && (LOCKS.includes(f) ? (is.week ? is.dates.length : is.stories.length + is.brief.length) > 1 : TURNS.includes(f) && !is.week && is.stories.length > 1);
    if (!turning) return midnights(ctx.now);
    const s = is.since || ctx.now, first = s + (Math.floor((ctx.now - s) / step) + 1) * step;
    const at = [...Array.from({ length: LOCKS.includes(f) ? ROTS : 12 }, (_, i) => first + i * step), ...midnights(ctx.now).map(x => x.at)].sort((a, b) => a - b).filter((x, i, all) => x !== all[i - 1]).slice(0, 60);
    return at.map(x => ({ at: x, state: {} })); },
  relevantNow(ctx) { const is = ctx.state.issue; if (!is) return false; const today = dayOf(ctx.now, ctx.timeZone);
    return dayOf(is.date, "UTC") === today || is.dates.some(x => dayOf(x.date, "UTC") === today); },
  render(ctx) {
    // The nameplate: the paper's lockup and date open the widget as on a front page, a thick-thin rule under them,
    // then the lead (on the week ahead's large sizes, the calendar of the next two weeks); then the pages, one line each,
    // under the listen link. A date shows its day once, on its tab.
    const m = model(ctx); if (m.empty) return emptyView(m);
    const { f, H, W, is, L } = m, wide = f === "extraWide";
    const lead = is.week ? weekLead(m) : storyLead(m), cal = is.week && f !== "small" && f !== "medium";
    const first = lead.item && !cal ? [lead.item] : [];
    const rest = [...m.stories.filter(x => !x.lead), ...m.brief, ...m.dates.filter(x => cal || x !== lead.item), ...m.theses];   // today's pages first
    const headed = { ...m.base, padding: { horizontal: 4, bottom: 4 } };
    // the one-line rows of the large sizes share one size: 15, or 14 or 13 for all when a title would not fit at 15
    const room1 = (wide ? (W - 72) / 2 : W - 48) - 28 - 12 - (rest.some(x => x.kind === "thesis") ? 52 : 0);
    const size1 = [15, 14, 13].find(z => rest.every(x => x.text.length * (x.kind === "story" ? 0.52 : 0.47) * z <= room1)) || 13;
    const row = (x, h, sparkW, lines = 2) => link(x.url, HStack({ spacing: 12, height: h, maxWidth: "infinity" }, plate(x, lines === 1 ? 28 : 32),
      serif(x.text, lines === 1 ? size1 : 15, x.kind === "story" ? "semibold" : "regular", { lineLimit: lines, ...(lines === 1 ? { minScale: 0.9 } : {}), ...LEFT }), sparkW && x.kind === "thesis" ? spark(m, x, sparkW) : null));
    // listening is a control in the header, never a page of its own
    if (f === "small") { const h = H - 68, pages = [...first, ...rest];
      return VStack(headed, List({ id: "pages", spacing: 0 },
        Header({ height: 32 }, link(m.home, HStack({ spacing: 6 }, mark(14), mono(sayDay(m.day, m.locale, { weekday: "short" }), 13, { weight: "semibold", color: m.old ? C.accent : C.ink, height: 32, minScale: 0.8, ...LEFT })))),
        pages.map(x => VStack({ align: "leading", spacing: 6, height: h, maxWidth: "infinity", frameAlign: "topLeading" },
          HStack({ spacing: 8 }, link(x.url, plate(x)), mono(x.meta.split(" · ")[0], 13, { color: x.kind === "date" ? C.accent : C.muted, minScale: 0.7, maxWidth: "infinity", frameAlign: "leading" })),
          serif(x.text, Math.max(...x.text.split(" ").map(w => w.length)) > 11 ? 15 : 17, "semibold", { lineLimit: 3, minScale: 0.7, ...LEFT }), Spacer({ minLength: 0 }))))); }
    const listenHead = s => Header({ height: 32 }, m.listen
      ? link(m.listen.url, mono("▶ " + L.listen, 13, { weight: "semibold", color: C.accent, minScale: 0.8, height: 32, ...LEFT }))
      : link(m.home, mono(s, 13, { weight: "semibold", color: C.muted, minScale: 0.8, height: 32, ...LEFT })));
    if (f === "medium") { const h = (H - 68) / 2;
      return VStack(headed, List({ id: "pages", spacing: 0 },
        Header({ height: 32 }, HStack({ spacing: 8, height: 32, maxWidth: "infinity" }, link(m.home, VStack({ height: 32, frameAlign: "leading" }, withMF(13, mono(is.week ? L.week : m.stamp, 13, { weight: "semibold", color: m.old ? C.accent : C.ink, minScale: 0.8 })))),
          m.listen ? link(m.listen.url, mono("▶ " + L.listen, 13, { weight: "semibold", color: C.accent, minScale: 0.8, height: 32 })) : null, Spacer({ minLength: 0 }))),
        [...first, ...rest].map(x => row(x, h)))); }
    // large and up: the nameplate and its rule, the lead, then one line a page: an index, not cards
    const plateRow = link(m.home, HStack({ spacing: 8, height: 32, maxWidth: "infinity", align: "center" }, lockup(m.title, 17), Spacer({ minLength: 4 }),
      mono(is.week ? L.week : m.stamp, 13, { weight: "semibold", color: m.old ? C.accent : C.muted, lineLimit: 1, layoutPriority: 1 })));
    const rule = VStack({ spacing: 2, maxWidth: "infinity" }, fold(2), Rectangle({ fill: { color: C.ink, opacity: 0.85 }, height: 1, maxWidth: "infinity" }));
    const masthead = VStack({ spacing: 6, maxWidth: "infinity" }, plateRow, rule);
    const room = H - 40 - 43 - 16, listH = 32, pitch = 36, inner = W - 48, avail = room - listH;
    // the week ahead leads with its calendar (large has room for one week, extra large for two); the daily issue has
    // none. Its lead takes the lines its words need (estimated from their length), and the pages take the rest: the
    // summary shows whole where large still shows 4 pages and extra large 6, else not at all.
    const weeks = f === "large" ? 1 : 2, lines = (x, size, per) => Math.max(1, Math.ceil(String(x || "").length * per * size / inner));
    const shortL = Math.min(3, lines(lead.short, 20, 0.46)), more = lead.headline && lead.headline !== lead.short ? Math.min(6, lines(lead.headline, 15, 0.45)) : 0;
    const need = k => 17 + 4 + shortL * 26 + (k ? 10 + k * 20 : 0), want = Math.min(rest.length, f === "large" ? 4 : 6);
    const sum = wide || Math.floor((avail - need(more)) / pitch) >= want ? more : 0;   // the summary whole, or not at all
    const leadMin = cal ? gridH(32, weeks) : is.week ? 44 : need(sum);
    const n = Math.min(rest.length, Math.max(1, Math.floor((avail - leadMin) / pitch)));
    const h = n ? Math.min(42, (avail - leadMin) / n) : 0, leadH = wide ? H - 40 - 43 - 8 : avail - n * h;
    const leadBlock = cal ? VStack({ maxWidth: "infinity", height: wide ? null : leadH, frameAlign: "top" }, grid(m, wide ? Math.round(inner * 0.45) : inner, 32, true, weeks), Spacer({ minLength: 0 }))
      : link(lead.url, VStack({ align: "leading", spacing: 4, maxWidth: "infinity", height: leadH, frameAlign: "topLeading", id: "lead-" + (lead.item ? lead.item.page : 0), transition: "push:bottom", animation: { curve: "smooth", duration: 0.6 } },
        mono(is.week && lead.item ? lead.item.meta : lead.kicker, 13, { weight: "semibold", color: C.accent, minScale: 0.7, ...LEFT }),
        serif(lead.short, wide ? 28 : 20, "bold", { lineLimit: 3, minScale: 0.85, ...LEFT, accentable: true }),
        sum ? serif(lead.headline, 15, "regular", { color: C.muted, lineLimit: sum + 1, minScale: 0.75, ...LEFT, padding: { top: 6 } }) : null, Spacer({ minLength: 0 })));
    const list = List({ id: "pages", spacing: 0 }, listenHead(m.stamp), rest.map(x => row(x, h, 40, 1)));
    if (wide) return VStack({ ...m.base, spacing: 8 }, masthead, HStack({ spacing: 32, align: "top", ...FULL }, leadBlock, VStack({ ...FULL }, list)));
    return VStack({ ...m.base, spacing: 8 }, masthead, leadBlock, list);
  },
  extraWide: ctx => widget.render(ctx),
  // The Lock Screen: the edition page by page, in the wallpaper's own colour (iOS takes the rest away).
  lockScreen: {
    // above the clock there is room for about 22 letters: the headline when it fits, else the page's section
    inline: ctx => { const p = lockPick(ctx); return Text(!p ? TITLE : p.text.length <= 22 ? p.text : p.meta, { lineLimit: 1, minScale: 0.6 }); },
    // the page's section (or day) at the leading edge and the mf at the trailing one, then its headline over two lines
    rectangular: ctx => { const p = lockPick(ctx) || { meta: TITLE, text: LABELS.empty };
      return VStack({ align: "leading", spacing: 0, maxWidth: "infinity", frameAlign: "leading" },
        HStack({ spacing: 6, align: "baseline", maxWidth: "infinity" }, Text(p.meta, { font: 15, weight: "semibold", lineLimit: 1, minScale: 0.6 }), Spacer({ minLength: 0 }), smallF()),
        Text(p.text, { font: 15, lineLimit: 2, minScale: 0.7 })); },
    // the circle: the paper's mark, which opens it (a day number there reads as today's date)
    circular: () => Text("mf", { font: 26, weight: "bold", design: "serif", label: TITLE }),
  },
};
