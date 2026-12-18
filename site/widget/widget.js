// The Morning Fold: today's edition on the Home Screen. Each run publishes data.json (engine/tools/widget.py); the widget only draws it.
// Everything about the paper comes from the data: masthead, language and labels, colours, page links.
const FULL = { maxWidth: "infinity", maxHeight: "infinity" };
const DEFAULT = { page: { light: "#FCFAF5", dark: "#151C31" }, ink: { light: "#1A2130", dark: "#E4E8EF" },
  muted: { light: "#5D6678", dark: "#9AA4B8" }, accent: { light: "#2B4C8C", dark: "#8FB0EC" }, sun: { light: "#D8662F", dark: "#F0A86A" } };   // the engine's issue colours
// The mark: the f with the sun rising off it, on a 16-unit square (x, y from 0 to 1 in its frame).
const F16 = (...steps) => steps.map(([k, ...n]) => [k, ...n.map(v => v / 16)]);
const MARK_F = F16(["M", 4, 14], ["L", 4, 5.6], ["C", 4, 2.7, 5.8, 1, 8.6, 1], ["L", 10, 1], ["L", 10, 2.2], ["L", 8.8, 2.2], ["C", 7.7, 2.2, 7, 3.2, 7, 5.6], ["L", 7, 14], ["Z"],
  ["M", 2, 6], ["L", 9, 6], ["L", 9, 7], ["L", 2, 7], ["Z"], ["M", 2, 13], ["L", 9, 13], ["L", 9, 14], ["L", 2, 14], ["Z"]);
const MARK_SUN = [["M", 13.4 / 16, 3.6 / 16], ["A", 11 / 16, 3.6 / 16, 2.4 / 16, 0, 360], ["Z"]];
const mark = size => ZStack({ width: size, height: size, label: "The Morning Fold" }, Path({ d: MARK_F, fill: C.ink }), Path({ d: MARK_SUN, fill: C.sun }));
const LABELS = { listen: "Listen", brief: "In brief", story: "Story", forecast: "Forecast", today: "Today",
  from: "From", week: "Week ahead", empty: "Next issue in the morning" };
const TITLE = "The Morning Fold";
const hex = c => typeof c === "string" && /^#[0-9a-fA-F]{6}$/.test(c);
const mix = (a, b, t) => "#" + [1, 3, 5].map(i => Math.round(parseInt(a.slice(i, i + 2), 16) * (1 - t) + parseInt(b.slice(i, i + 2), 16) * t).toString(16).padStart(2, "0")).join("");
let C = DEFAULT, well = { light: mix(DEFAULT.page.light, DEFAULT.ink.light, 0.1), dark: mix(DEFAULT.page.dark, DEFAULT.ink.dark, 0.1) };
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

widget = {
  layout: 2,
  initialState: { issue: null }, refreshMinutes: 720,
  async load(ctx) {
    const d = storage.get("data", null);
    if (!d || typeof d !== "object" || typeof d.date !== "string" || isNaN(dayOf(d.date, "UTC"))) return;
    const arr = (a, n) => (Array.isArray(a) ? a : []).filter(x => x && typeof x === "object").slice(0, n), url = safe(d.url);
    const week = d.kind === "week", labels = { ...LABELS }, colors = {};
    for (const k in LABELS) if (d.labels && str(d.labels[k], 60)) labels[k] = str(d.labels[k], 60);
    for (const k in DEFAULT) { const c = d.colors && d.colors[k] || {}; colors[k] = { light: hex(c.light) ? c.light : DEFAULT[k].light, dark: hex(c.dark) ? c.dark : DEFAULT[k].dark }; }
    ctx.state.issue = { date: d.date, week, url, title: str(d.title, 40) || TITLE, lang: str(d.lang, 12), labels, colors, audio: safe(d.audio),
      stories: week ? [] : arr(d.stories, 8).filter(s => str(s.short, 60)).map((s, i) => ({ page: +s.page || i + 1, kicker: str(s.kicker, 60), short: str(s.short, 60), headline: str(s.headline, 200) || str(s.short, 60), url: safe(s.url) || url })),
      brief: week ? [] : arr(d.brief, 12).filter(s => str(s.short, 60)).map(s => ({ short: str(s.short, 60), url: safe(s.url) || url })),
      dates: arr(d.dates, 12).filter(x => str(x.title, 40) && !isNaN(dayOf(x.date, "UTC"))).map(x => ({ date: x.date, end: str(x.end, 10), title: str(x.title, 40), url: safe(x.url) || url })),
      theses: arr(d.theses, 12).filter(x => str(x.short, 40) && typeof x.p === "number").map(x => ({ short: str(x.short, 40), p: Math.min(1, Math.max(0, x.p)), url: safe(x.url) || url,
        history: (Array.isArray(x.history) ? x.history : []).filter(v => typeof v === "number").slice(-12).map(v => Math.min(1, Math.max(0, v))) })) };
  },
  timeline(ctx) { return midnights(ctx.now); },
  relevantNow(ctx) { const is = ctx.state.issue; if (!is) return false; const today = dayOf(ctx.now, ctx.timeZone);
    return dayOf(is.date, "UTC") === today || is.dates.some(x => dayOf(x.date, "UTC") === today); },
  render(ctx) {
    const f = ctx.family, H = ctx.height, is = ctx.state.issue;
    C = is ? is.colors : DEFAULT;
    well = { light: mix(C.page.light, C.ink.light, 0.1), dark: mix(C.page.dark, C.ink.dark, 0.1) };
    const L = is ? is.labels : LABELS, title = is ? is.title : TITLE, locale = (is && is.lang) || ctx.locale;
    const base = { containerBackground: { linear: [C.page, C.page] }, tint: C.accent, color: C.ink, lineGap: 2, padding: 4, ...FULL, spacing: 0, align: "leading" };
    const empty = !is || (!is.week && !is.stories.length) || (is.week && !is.dates.length && !is.theses.length && !is.audio);
    if (empty) { const big = f === "large" || f === "extraLarge" || f === "extraWide";
      const paper = mark(f === "extraLarge" ? 220 : big ? 120 : f === "medium" ? 72 : 28);
      const side = f === "medium" || f === "extraWide", words = VStack({ align: "leading", spacing: 8, ...FULL, frameAlign: "topLeading" }, f === "small" ? paper : serif(title, big ? 20 : 15, "bold", { lineLimit: 2, ...LEFT }),
        side || f === "small" ? null : paper, Spacer(), serif(L.empty, big ? 28 : f === "small" ? 15 : 20, "semibold", { lineLimit: 4, ...LEFT }));
      return side ? HStack({ ...base, spacing: 16, align: "center" }, words, paper) : VStack(base, words); }
    const today = dayOf(ctx.now, ctx.timeZone), day = dayOf(is.date, "UTC"), old = today - day > (is.week ? 6 : 0), when = sayDay(day, locale);
    const home = is.week ? is.url : is.url && is.url.replace(/#.*$/, "") + "#p0", headed = { ...base, padding: { horizontal: 4, bottom: 4 } };
    const short = x => sayDay(dayOf(x.date, "UTC"), locale, { month: "short", day: "numeric" });
    // Rows: stories, the listen row, dates due, in brief, then forecasts when the paper sends them.
    const due = is.dates.map(x => ({ ...x, n: dayOf(x.date, "UTC") - today })).filter(x => (x.n >= 0 || dayOf(x.end, "UTC") >= today) && x.n <= 20);   // a running event stays until its end
    const all = [
      ...is.stories.map((s, i) => ({ kind: "story", tab: String(s.page), label: L.story + " " + s.page, text: s.short, url: s.url, lead: i === 0 })),
      ...(is.audio ? [{ kind: "listen", tab: "▶", label: L.listen, text: L.listen, url: is.audio }] : []),
      ...due.map(x => ({ kind: "date", tab: String(new Date(dayOf(x.date, "UTC") * DAY).getUTCDate()), label: x.n <= 0 ? L.today : short(x), text: (x.n <= 0 ? L.today : short(x)) + ": " + x.title, short: x.title, date: x.date, url: x.url })),
      ...is.brief.map(s => ({ kind: "brief", tab: "·", label: L.brief, text: s.short, url: s.url })),
      ...is.theses.map(x => ({ kind: "thesis", tab: String(Math.round(x.p * 100)), label: L.forecast, text: x.short, url: x.url, history: x.history }))];
    // The motif: each row is a page of the edition, its number on a tab; the lead's tab is filled in the paper's accent.
    const plate = x => mono(x.tab, 15, { weight: "bold", color: x.lead ? C.page : x.kind === "date" || x.kind === "listen" ? C.accent : C.ink, background: x.lead ? C.accent : well, cornerRadius: 8, width: 32, height: 32, textAlign: "center", monospacedDigit: true });
    const heading = s => Header({ height: 32 }, link(home, HStack({ spacing: 6 }, mark(14), mono(s + " ›", 13, { weight: "semibold", color: old ? C.accent : C.ink, minScale: 0.8, height: 32, ...LEFT }))));
    const stamp = (old ? L.from + " " : "") + (old ? short({ date: is.date }) : when);
    if (f === "small") { const h = H - 68;
      return VStack(headed, List({ id: "pages", spacing: 0 }, heading(sayDay(day, locale, { weekday: "short" })),
        all.map(x => VStack({ align: "leading", spacing: 4, height: h, maxWidth: "infinity", frameAlign: "topLeading" },
          HStack({ spacing: 8 }, link(x.url, plate(x)), mono(old ? short({ date: is.date }) : x.label, 13, { color: old ? C.accent : C.muted, minScale: 0.7, maxWidth: "infinity", frameAlign: "leading" })),
          Spacer({ minLength: 0 }), serif(x.short || x.text, 13, "semibold", { lineLimit: 3, ...LEFT }))))); }
    const spark = (x, w) => x.history && x.history.length > 1
      ? Chart({ type: "line", data: [...x.history], color: C.accent, xAxis: false, yAxis: false, domain: [0, 1], lineWidth: 2, mark: { at: -1, dot: 6 }, width: w, height: 26, label: is.lang === "de" ? "Prognoseverlauf" : "Forecast history" }) : null;
    const row = (x, h, lines, wide) => link(x.url, HStack({ spacing: 12, height: h, maxWidth: "infinity" }, plate(x),
      serif(x.text, wide && x.kind === "thesis" ? 13 : 15, x.kind === "story" ? "semibold" : "regular", { lineLimit: lines, ...LEFT }),
      wide && x.kind === "thesis" ? spark(x, 56) : null));
    if (f === "medium") { const h = (H - 68) / 2;
      return VStack(headed, List({ id: "pages", spacing: 0 }, heading(is.week ? L.week : stamp), all.map(x => row(x, h, 2, false)))); }
    // large and up: the lead above the fold, the other pages below it; the lead takes the room the rows leave.
    const xl = f === "extraLarge", wide = f === "extraWide", room = H - 40, next = is.week && all.find(x => x.kind === "date");
    // the week ahead leads with its next date; with none, with its own name
    const lead = !is.week ? is.stories[0] : next ? { kicker: L.week, short: next.short, url: next.url, headline: sayDay(dayOf(next.date, "UTC"), locale, { weekday: "long", month: "long", day: "numeric" }) }
      : { kicker: title, short: L.week, headline: "", url: home }, rest = all.filter(x => !x.lead && x !== next);
    const avail = wide ? room - 32 : room - 50 - (xl ? 190 : 70), n = Math.max(1, Math.min(rest.length, Math.floor(avail / 48))), h = Math.min(56, avail / n);
    const leadH = wide ? room : rest.length ? room - 50 - n * h : room, big = wide || leadH >= 110;
    const leadBlock = link(lead.url, VStack({ align: "leading", spacing: 4, maxWidth: "infinity", height: leadH, frameAlign: "topLeading" },
      mono(lead.kicker, 15, { weight: "semibold", color: C.accent, minScale: 0.7, ...LEFT }),
      serif(lead.short, wide ? 28 : big ? 20 : 17, "bold", { lineLimit: 3, ...LEFT, accentable: true }),
      big && lead.headline ? serif(lead.headline, wide ? 20 : 15, "regular", { color: C.muted, lineLimit: 6, ...LEFT, padding: { top: 6 } }) : null, Spacer({ minLength: 0 })));
    if (!rest.length) return VStack(base, leadBlock);
    const fold = Rectangle({ fill: { color: C.ink, opacity: 0.85 }, height: 2, maxWidth: "infinity" });
    const list = List({ id: "pages", spacing: 0 }, heading(stamp), rest.map(x => row(x, h, 2, true)));
    if (wide) return HStack({ ...base, spacing: 32, align: "top" }, VStack({ maxWidth: "infinity", maxHeight: "infinity", spacing: 8 }, leadBlock), VStack({ maxWidth: "infinity", maxHeight: "infinity" }, list));
    return VStack({ ...base, spacing: 8 }, leadBlock, fold, list);
  },
  extraWide: ctx => widget.render(ctx),
};
