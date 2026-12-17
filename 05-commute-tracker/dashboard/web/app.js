/* Commute dashboard: draws the six pages from /api/dashboard (D-38, D-40, D-41; the look is D-44 and D-45).

   Every page answers one plain question, in words first and pictures second.

   Safety rules (the same as Showfinder): every value from the data is shown with textContent, never as
   HTML, and nothing uses inline styles or scripts, so the page's Content Security Policy can stay strict.
   The only thing loaded from outside is the street map itself, straight from OpenStreetMap (D-40). */
"use strict";

const REFRESH_SECONDS = 60;
const STALE_MINUTES = 30;            // older than this and the monitor has probably stopped
const LATE_GRACE_MINUTES = 5;        // a check this long past its turn shows amber: LATE (D-45)
const EXPECTED_RUNS_PER_HOUR = 4;    // every 15 minutes
const SVG_NS = "http://www.w3.org/2000/svg";
const TILE_URL = "https://tile.openstreetmap.org/";   // OpenStreetMap's own tile server (policy: D-40)
const TILE = 256;

const PAGES = {
  now: { title: "Your commute", filters: false, draw: drawNow },
  map: { title: "Live map", filters: false, draw: drawMap },
  lines: { title: "Lines", filters: true, draw: drawLines },
  waits: { title: "Buses and waits", filters: true, draw: drawWaits },
  roads: { title: "Roads", filters: true, draw: drawRoads },
  health: { title: "Data health", filters: true, draw: drawHealth },
};

const state = {
  page: "now",
  range: localStorage.getItem("range") || "7d",
  period: localStorage.getItem("period") || "all",
  data: null,
  error: null,
  tableView: new Set(),     // cards showing their table instead of the picture
  mapFocus: null,           // a line to zoom to when the map opens ("Show on map")
  dragging: false,          // don't redraw the page under someone dragging a map
  renderPending: false,
  tickers: [],              // timers belonging to the page on screen
};

// =====================================================================================
// Small helpers
// =====================================================================================

/** Make an HTML element. `text` is always set as text, never parsed as HTML. */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function add(parent, ...children) {
  for (const child of children) if (child) parent.appendChild(typeof child === "string" ? document.createTextNode(child) : child);
  return parent;
}

/** Make an SVG element with attributes (SVG attributes are allowed by the CSP; inline styles are not). */
function svg(tag, attrs = {}, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = String(text);
  return node;
}

function button(text, className, onClick, title) {
  const node = el("button", className, text);
  node.type = "button";
  if (title) node.title = title;
  node.addEventListener("click", onClick);
  return node;
}

/** Is the page dark right now? The design is dark unless the Theme button has chosen light (D-44). */
function isDark() { return document.documentElement.dataset.theme !== "light"; }

function hhmm(iso) { return iso ? iso.slice(11, 16) : "–"; }

function dayTime(iso) {
  if (!iso) return "–";
  const date = new Date(iso.slice(0, 10) + "T12:00:00");
  return date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" }) + " " + hhmm(iso);
}

function isToday(iso) { return iso && iso.slice(0, 10) === (state.data ? state.data.generated.slice(0, 10) : ""); }

/** "at 11:35" today, otherwise "Thu 17 Dec 11:35". */
function when(iso) { return isToday(iso) ? "at " + hhmm(iso) : dayTime(iso); }

/** "10:28" today, otherwise "Thu 17 Dec 10:28" (for "since ..."). */
function sinceWords(iso) { return isToday(iso) ? hhmm(iso) : dayTime(iso); }

function hourLabel(hour) { return String(hour).padStart(2, "0") + ":00"; }

function fmt(value, digits = 1) {
  return value === null || value === undefined ? "–" : Number(value).toFixed(digits);
}

function minutesText(value) {
  if (value === null || value === undefined) return "–";
  return value < 1 ? "<1 min" : Math.round(value) + " min";
}

function plural(n, word, many) { return `${n} ${n === 1 ? word : (many || word + "s")}`; }

const MODE_NAMES = { tube: "Tube", "elizabeth-line": "Elizabeth line", overground: "Overground",
                     "national-rail": "National Rail", bus: "Bus route", dlr: "DLR" };

function lineName(line) { return line.mode === "bus" ? `Bus ${line.name}` : line.name; }

function modeName(line) {
  const name = MODE_NAMES[line.mode] || line.mode;
  return name === line.name ? "" : name;
}

/** TfL's road-works location without its code prefix and shouting capitals: "[A4000] HIGH STREET (W3 )" -> "High Street (W3)". */
function niceLocation(text) {
  return (text || "")
    .replace(/^\[[^\]]*\]\s*/, "")
    .replace(/\s+\)/g, ")")
    .replace(/\s{2,}/g, " ")
    .replace(/\b([A-Z][A-Z']+)\b/g, (word) => word[0] + word.slice(1).toLowerCase())
    .trim();
}

// ---- Status: a colour, an icon and a label together, never colour alone ----

// Each line and road arrives from the server with its level (good, warning, serious or critical), so the
// rules for what counts as a problem live in one place: dashboard_server.py. "none" means not checked.
const ICONS = { good: "✓", warning: "!", serious: "!", critical: "✕", none: "–" };
const LEVEL_RANK = { none: -1, good: 0, warning: 1, serious: 2, critical: 3 };

function statusChip(level, label) {
  const chip = el("span", "status " + level);
  const icon = el("span", "icon", ICONS[level]);
  icon.setAttribute("aria-hidden", "true");
  add(chip, icon, el("span", "", label));
  return chip;
}

// ---- Tooltip ----

const tooltip = () => document.getElementById("tooltip");

/** Show a tooltip: a title and [label, value] rows. */
function showTip(event, title, rows = []) {
  if (state.dragging) return;
  const tip = tooltip();
  tip.replaceChildren(el("strong", "", title));
  for (const [label, value] of rows) {
    add(tip, add(el("div", "tip-row"), el("span", "", label), el("span", "", value)));
  }
  tip.hidden = false;
  tipSize = null;
  moveTip(event);
}

let tipSize = null;     // measured once per tooltip: measuring on every mouse move makes the browser re-lay out the page

function moveTip(event) {
  const tip = tooltip();
  if (tip.hidden) return;
  const gap = 14;
  let x = event.clientX + gap;
  let y = event.clientY + gap;
  if (!tipSize) { const r = tip.getBoundingClientRect(); tipSize = { width: r.width, height: r.height }; }
  const box = tipSize;
  if (x + box.width > window.innerWidth - 8) x = event.clientX - box.width - gap;
  if (y + box.height > window.innerHeight - 8) y = event.clientY - box.height - gap;
  tip.style.left = Math.max(8, x) + "px";       // CSSOM style is allowed by the CSP
  tip.style.top = Math.max(8, y) + "px";
}

function hideTip() { tooltip().hidden = true; }

/** Give an element a hover tooltip. `rows` may be a function, so it can be worked out when shown. */
function withTip(node, title, rows) {
  node.addEventListener("mouseenter", (e) => showTip(e, typeof title === "function" ? title() : title,
                                                     typeof rows === "function" ? rows() : rows));
  node.addEventListener("mousemove", moveTip);
  node.addEventListener("mouseleave", hideTip);
  return node;
}

function every(seconds, action) { state.tickers.push(setInterval(action, seconds * 1000)); }

// ---- Cards, tiles, tables ----

/** A card with a heading. If `table` is given, a button swaps the picture for a table of the same figures. */
function card(id, title, subtitle, drawBody, table) {
  const box = el("section", "card");
  box.id = id;
  const head = el("div", "card-head");
  add(head, add(el("div"), el("h2", "", title), subtitle ? el("p", "muted small", subtitle) : null));
  const body = el("div");
  const toggle = table ? button("", "", () => {
    if (state.tableView.has(id)) state.tableView.delete(id); else state.tableView.add(id);
    paint();
  }) : null;
  function paint() {
    body.replaceChildren();
    const showTable = table && state.tableView.has(id);
    if (toggle) {
      toggle.textContent = showTable ? "Show picture" : "Show table";
      toggle.setAttribute("aria-pressed", String(showTable));
    }
    if (showTable) body.appendChild(makeTable(table.columns, table.rows));
    else drawBody(body);
  }
  add(head, toggle);
  add(box, head, body);
  box._paint = paint;
  return box;
}

/** columns: [{label, num?}], rows: arrays of values (text) or Nodes. */
function makeTable(columns, rows) {
  const wrap = el("div", "scroll");
  const table = el("table");
  const headRow = el("tr");
  for (const column of columns) add(headRow, el("th", column.num ? "num" : "", column.label));
  add(table, add(el("thead"), headRow));
  const body = el("tbody");
  for (const row of rows) {
    const tr = el("tr");
    row.forEach((value, i) => {
      const td = el("td", columns[i].num ? "num" : "");
      if (value instanceof Node) td.appendChild(value); else td.textContent = value ?? "–";
      tr.appendChild(td);
    });
    body.appendChild(tr);
  }
  if (!rows.length) {
    const td = el("td", "muted", "Nothing in this period.");
    td.colSpan = columns.length;
    body.appendChild(add(el("tr"), td));
  }
  add(wrap, add(table, body));
  return wrap;
}

/** A figure tile. With `onClick` it becomes a button that takes you to the detail. */
function tile(label, value, unit, note, onClick, hint) {
  const box = onClick ? button("", "card tile clickable", onClick, hint) : el("div", "card tile");
  const big = el("div", "value num", value);
  if (unit) big.appendChild(el("small", "", unit));
  add(box, el("div", "label", label), big);
  if (note) add(box, note instanceof Node ? add(el("div", "note"), note) : el("div", "note", note));
  if (onClick && hint) box.appendChild(el("div", "go", hint + " →"));
  return box;
}

function emptyMessage(text) { return el("div", "empty", text); }

function widthOf(container, fallback = 640) {
  return Math.max(280, Math.floor(container.getBoundingClientRect().width) || fallback);
}

/** Scroll to something on the page and make it flash, so the eye finds it. */
function goTo(id) {
  const target = document.getElementById(id);
  if (!target) return;
  target.scrollIntoView({ behavior: "smooth", block: "center" });
  target.classList.remove("flash");
  void target.offsetWidth;            // restart the animation
  target.classList.add("flash");
}

/** The sentence under each page heading: what period the figures cover. */
function periodWords(data) {
  const f = data.filters;
  const range = { today: "Today", "7d": "Last 7 days", "30d": "Last 30 days", all: "All history (up to 90 days)" }[f.range];
  const period = f.period === "all" ? "" : ` · ${f.period} only`;
  if (!f.runs) return `${range}${period}: no checks yet.`;
  return `${range}${period}: ${plural(f.runs, "check")}, ${dayTime(f.first)} to ${dayTime(f.last)}. ` +
         "A check is the monitor looking at TfL, every 15 minutes.";
}

// =====================================================================================
// Pictures
// =====================================================================================

/** Vertical bars. items: [{label, value, tip:[title, rows]}]. One series, one axis. */
function columnChart(container, items, { max, reference, referenceLabel, height = 220, tickEvery = 1, yLabel = "" } = {}) {
  if (!items.length) { container.appendChild(emptyMessage("Nothing in this period.")); return; }
  const width = widthOf(container);
  const pad = { top: 22, right: 12, bottom: 28, left: 40 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const top = niceCeil(Math.max(max ?? 0, reference ?? 0, ...items.map((d) => d.value)) || 1);
  const y = (v) => pad.top + plotH - (v / top) * plotH;
  const slot = plotW / items.length;
  const barW = Math.max(2, Math.min(36, slot - 4));
  const chart = svg("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Column chart" });
  if (yLabel) add(chart, svg("text", { x: 0, y: 10 }, yLabel));
  for (const tick of ticks(top)) {
    add(chart, svg("line", { class: "grid-line", x1: pad.left, x2: width - pad.right, y1: y(tick), y2: y(tick) }),
        svg("text", { x: pad.left - 6, y: y(tick) + 4, "text-anchor": "end" }, tick));
  }
  add(chart, svg("line", { class: "axis-line", x1: pad.left, x2: width - pad.right, y1: y(0), y2: y(0) }));
  items.forEach((item, i) => {
    const cx = pad.left + slot * i + slot / 2;
    const h = Math.max(item.value > 0 ? 2 : 0, y(0) - y(item.value));
    const group = svg("g");
    if (h > 0) add(group, svg("path", { class: "bar", d: roundedTopBar(cx - barW / 2, y(0) - h, barW, h, Math.min(4, barW / 2)) }));
    add(group, svg("rect", { class: "hit", x: pad.left + slot * i, y: pad.top, width: slot, height: plotH }));
    withTip(group, item.tip[0], item.tip[1]);
    chart.appendChild(group);
    if (i % tickEvery === 0) add(chart, svg("text", { x: cx, y: height - 8, "text-anchor": "middle" }, item.label));
  });
  if (reference !== undefined) {
    add(chart, svg("line", { class: "ref", x1: pad.left, x2: width - pad.right, y1: y(reference), y2: y(reference) }),
        svg("text", { x: width - pad.right, y: y(reference) - 5, "text-anchor": "end", class: "ink" }, referenceLabel));
  }
  container.appendChild(chart);
}

function roundedTopBar(x, y, w, h, r) {
  r = Math.min(r, h, w / 2);
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

function niceCeil(v) {
  if (v <= 5) return Math.max(1, Math.ceil(v));
  const step = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * step >= v) return m * step;
  return 10 * step;
}

function ticks(top) {
  const count = top <= 5 ? top : 4;
  return Array.from({ length: count + 1 }, (_, i) => +(top * i / count).toFixed(2));
}

// ---- Status over time: one strip per line or road, one block per stretch of time ----

// ---- Timelines (D-48): each line's status as spells on a real time axis ----
// Good service is a thin green line, so the eye goes to the problems: thick amber or red bars that name TfL's
// status and the times. A dashed line means no checks (the monitor wasn't running). Peak hours are shaded.

const MS_MINUTE = 60000;

/** 45 -> "45 min", 485 -> "8 h 5 min", 3000 -> "2 days 2 h": how long, the way people say it. */
function duration(minutes) {
  const m = Math.round(minutes);
  if (m < 60) return `${m} min`;
  if (m < 1440) return `${Math.floor(m / 60)} h${m % 60 ? ` ${m % 60} min` : ""}`;
  const days = Math.floor(m / 1440);
  const hours = Math.round((m % 1440) / 60);
  return `${plural(days, "day")}${hours ? ` ${hours} h` : ""}`;
}

function minutesBetween(a, b) { return (new Date(b) - new Date(a)) / MS_MINUTE; }

/** The marks along the time axis: every hour or two for a day, then days. */
function timeTicks(start, end) {
  const span = end - start;
  const ticks = [];
  if (span <= 36 * 3600000) {
    const stepHours = span <= 12 * 3600000 ? 1 : 2;
    const t = new Date(start);
    t.setMinutes(0, 0, 0);
    if (t < start) t.setHours(t.getHours() + 1);
    while (t.getHours() % stepHours) t.setHours(t.getHours() + 1);
    for (; t <= end; t.setHours(t.getHours() + stepHours)) {
      const midnight = t.getHours() === 0;
      ticks.push({ at: new Date(t), text: midnight ? t.toLocaleDateString("en-GB", { weekday: "short", day: "numeric" })
                                                   : hourLabel(t.getHours()), major: midnight });
    }
  } else {
    const stepDays = span <= 9 * 86400000 ? 1 : span <= 35 * 86400000 ? 7 : 14;
    const t = new Date(start);
    t.setHours(0, 0, 0, 0);
    if (t < start) t.setDate(t.getDate() + 1);
    if (stepDays === 7) while (t.getDay() !== 1) t.setDate(t.getDate() + 1);     // weeks start on Monday
    for (; t <= end; t.setDate(t.getDate() + stepDays)) {
      ticks.push({ at: new Date(t), text: t.toLocaleDateString("en-GB", stepDays === 1 ? { weekday: "short", day: "numeric" }
                                                                                     : { day: "numeric", month: "short" }), major: true });
    }
  }
  return ticks;
}

/** The peak windows (weekdays only) that fall inside the timeline. */
function peakBands(start, end, peaks) {
  const bands = [];
  const day = new Date(start);
  day.setHours(0, 0, 0, 0);
  for (; day <= end; day.setDate(day.getDate() + 1)) {
    if (day.getDay() === 0 || day.getDay() === 6) continue;
    for (const [name, [from, to]] of Object.entries(peaks || {})) {
      const at = (hhmmText) => { const d = new Date(day); d.setHours(+hhmmText.slice(0, 2), +hhmmText.slice(3, 5), 0, 0); return d; };
      const a = new Date(Math.max(at(from), start));
      const b = new Date(Math.min(at(to), end));
      if (b > a) bands.push({ name, from, to, a, b });
    }
  }
  return bands;
}

/**
 * rows: [{name, sub, spells, now, problem_minutes, id?}]; window: {start, end}. Rows with no problems at all are
 * folded into one line of names at the bottom, so the timeline only spends room on what went wrong.
 */
function timeline(rows, window, peaks, { quietLabel = "Good service all the time" } = {}) {
  const start = new Date(window.start);
  const end = new Date(window.end);
  const span = Math.max(1, end - start);
  const pos = (iso) => Math.min(100, Math.max(0, (100 * (new Date(iso) - start)) / span));
  const showPeakNames = span <= 36 * 3600000;

  const wrap = el("div", "tl-wrap");
  const grid = el("div", "tl");
  wrap.appendChild(grid);
  const troubled = rows.filter((row) => row.problem_minutes > 0 || (row.now && row.now.level !== "good"));
  const quiet = rows.filter((row) => !troubled.includes(row));

  // Axis along the top, and the peak shading and the "now" line behind every row
  const axis = el("div", "tl-axis");
  const bands = el("div", "tl-bands");
  bands.setAttribute("aria-hidden", "true");
  for (const band of peakBands(start, end, peaks)) {
    const left = pos(band.a), width = pos(band.b) - left;
    const shade = el("span", "tl-band");
    shade.style.setProperty("--l", left + "%");
    shade.style.setProperty("--w", width + "%");
    bands.appendChild(shade);
    if (showPeakNames && width > 6) {
      const name = el("span", "tl-band-name", band.name);
      name.style.setProperty("--l", left + width / 2 + "%");
      axis.appendChild(name);
    }
  }
  for (const tick of timeTicks(start, end)) {
    const p = pos(tick.at);
    if (p > 93) continue;                                   // leave room for "now"
    const mark = el("span", "tl-tick" + (tick.major ? " major" : ""), tick.text);
    mark.style.setProperty("--l", p + "%");
    axis.appendChild(mark);
    const line = el("span", "tl-grid" + (tick.major ? " major" : ""));
    line.style.setProperty("--l", p + "%");
    bands.appendChild(line);
  }
  const nowMark = el("span", "tl-tick now", "now");
  nowMark.style.setProperty("--l", "100%");
  axis.appendChild(nowMark);
  grid.appendChild(add(el("div", "tl-head"), el("div"), axis, el("div")));
  grid.appendChild(bands);

  for (const row of troubled) {
    const label = add(el("div", "tl-label"), el("div", "tl-name", row.name), row.sub ? el("div", "tl-sub", row.sub) : null);
    const track = el("div", "tl-track");
    track.setAttribute("role", "img");
    track.setAttribute("aria-label", `${row.name}: ${row.spells.filter((s) => s.level !== "good")
      .map((s) => `${s.status} ${hhmm(s.start)} to ${hhmm(s.end)}`).join("; ") || "good service"}`);
    for (const spell of row.spells) {
      const left = pos(spell.start), width = Math.max(0.4, pos(spell.end) - left);
      const bar = el("div", "tl-spell " + spell.level);
      bar.style.setProperty("--l", left + "%");
      bar.style.setProperty("--w", width + "%");
      const isNow = spell.end === window.end;
      if (spell.level !== "good") {
        const icon = el("span", "tl-icon", ICONS[spell.level]);
        icon.setAttribute("aria-hidden", "true");
        add(bar, icon, el("span", "tl-text", spell.status),
            el("span", "tl-when", `${hhmm(spell.start)}–${isNow ? "now" : hhmm(spell.end)}`));
      }
      withTip(bar, `${row.name}: ${spell.status}`, [
        ["From", dayTime(spell.start)], ["To", isNow ? "now (still going)" : dayTime(spell.end)],
        ["For", duration(minutesBetween(spell.start, spell.end))]]);
      track.appendChild(bar);
    }
    const nowBox = el("div", "tl-now");
    const since = sinceWords(row.now.since);
    if (row.now.level !== "good") {
      add(nowBox, statusChip(row.now.level, `${row.now.status} now`),
          el("div", "tl-sub", `since ${since}, ${duration(minutesBetween(row.now.since, window.end))} so far`));
    } else {
      add(nowBox, statusChip("good", "Good service now"),
          el("div", "tl-sub", `since ${since}, after ${duration(row.problem_minutes)} of problems`));
    }
    const line = add(el("div", "tl-row"), label, track, nowBox);
    if (row.id) line.id = row.id;
    grid.appendChild(line);
  }
  if (!troubled.length) wrap.appendChild(el("p", "tl-quiet", "No problems at all in this period."));
  // A label shows in full or not at all: once the bars are on screen, drop the times, then the words, from any bar
  // too short for them (the tooltip still has everything).
  requestAnimationFrame(() => {
    for (const bar of grid.querySelectorAll(".tl-spell:not(.good)")) {
      if (bar.scrollWidth > bar.clientWidth) bar.classList.add("no-time");
      if (bar.scrollWidth > bar.clientWidth) bar.classList.add("no-words");
      if (bar.scrollWidth > bar.clientWidth) bar.classList.add("no-icon");
    }
  });
  if (quiet.length) {
    const tick = el("span", "big-tick small", "✓");
    tick.setAttribute("aria-hidden", "true");
    wrap.appendChild(add(el("div", "tl-quiet"), tick, el("strong", "", quietLabel + ": "),
                         el("span", "", quiet.map((row) => row.name).join(", "))));
  }
  return wrap;
}

function timelineKey() {
  const key = el("div", "legend tl-key");
  const sample = (cls) => { const s = el("span", "tl-key-mark " + cls); s.setAttribute("aria-hidden", "true"); return s; };
  add(key, add(el("span"), sample("good"), "Good service"),
      add(el("span"), sample("warning"), "Problems"),
      add(el("span"), sample("critical"), "Severe or closed"),
      add(el("span"), sample("gap"), "No checks (the monitor wasn't running)"),
      add(el("span"), sample("peak"), "Peak hours"));
  return key;
}

// =====================================================================================
// The street map (D-40): OpenStreetMap pictures underneath, our data drawn on top
// =====================================================================================

/** Longitude/latitude to "Web Mercator" map units (0-256 across the world), as map tiles use. */
function mercator(lon, lat) {
  const s = Math.sin((lat * Math.PI) / 180);
  return [((lon + 180) / 360) * TILE, (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * TILE];
}

/** Metres per screen pixel at a latitude and zoom. */
function metresPerPixel(lat, zoom) { return (156543.03 * Math.cos((lat * Math.PI) / 180)) / 2 ** zoom; }

/* How the map keeps the computer quiet (D-42):
   - While you drag or scroll, nothing is redrawn. The picture already drawn is slid and stretched as one piece
     (a CSS transform, which the graphics card does almost for free). The real redraw happens once, when you stop.
   - The picture is drawn a little bigger than the window (MAP_MARGIN), so a short drag doesn't show bare edges.
   - Each redraw only draws the parts of each line that are near the window, and skips points too close together
     to see.
   - The moving dots, pulses and rings live in their own layer, tick a few times a second rather than 60, and
     stop while you move the map. They can also be switched off. */
const MAP_MARGIN = 128;            // pixels drawn beyond each edge of the window
const SETTLE_MS = 200;             // wait this long after the last scroll before redrawing properly
const MIN_REDRAW_GAP_MS = 300;     // during a long drag, redraw at most this often

/** Street-map tiles already loaded, kept for reuse when the page is rebuilt (only a few, to keep memory low). */
const tilePool = new Map();
const TILE_POOL_SPARE = 12;

/** A draggable, zoomable street map in `box`. `store` keeps the view between refreshes. */
function createMap(box, { height, store, home, minZoom = 10, maxZoom = 18 }) {
  box.classList.add("slippy");
  box.style.height = height + "px";
  const W = Math.floor(box.getBoundingClientRect().width) || 800;
  const H = height;
  if (store.zoom === undefined) {
    const [mx, my] = mercator(home.lon, home.lat);
    Object.assign(store, { mx, my, zoom: home.zoom });
  }
  const pane = el("div", "map-pane");            // everything that moves with the map
  const tileLayer = el("div", "tile-layer");
  const overlay = svg("svg", { class: "map-overlay", width: W, height: H, viewBox: `0 0 ${W} ${H}` });
  const motion = svg("svg", { class: "map-motion", width: W, height: H, viewBox: `0 0 ${W} ${H}`, "aria-hidden": "true" });
  const layers = { motion };
  for (const name of ["under", "lines", "markers", "labels"]) layers[name] = overlay.appendChild(svg("g", { class: "layer-" + name }));
  const credit = el("div", "map-credit");
  const link = el("a", "", "© OpenStreetMap contributors");
  link.href = "https://www.openstreetmap.org/copyright";
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  add(credit, "Map ", link);
  add(pane, tileLayer, overlay, motion);
  add(box, pane, credit);

  const scale = () => 2 ** store.zoom;
  const toScreen = ([mx, my]) => [(mx - store.mx) * scale() + W / 2, (my - store.my) * scale() + H / 2];
  const tiles = new Map();
  const listeners = [];
  let shown = { ...store };                      // the view the picture was last drawn for

  function drawTiles() {
    const tz = Math.min(19, Math.max(0, Math.round(store.zoom)));
    const s = 2 ** (store.zoom - tz);
    const n = 2 ** tz;
    const cx = store.mx / TILE * n * TILE;
    const cy = store.my / TILE * n * TILE;
    const halfW = (W / 2 + MAP_MARGIN) / s, halfH = (H / 2 + MAP_MARGIN) / s;
    const x0 = Math.floor((cx - halfW) / TILE), x1 = Math.floor((cx + halfW) / TILE);
    const y0 = Math.floor((cy - halfH) / TILE), y1 = Math.floor((cy + halfH) / TILE);
    const wanted = new Set();
    for (let x = x0; x <= x1; x++) {
      for (let y = Math.max(0, y0); y <= Math.min(n - 1, y1); y++) {
        const key = `${tz}/${((x % n) + n) % n}/${y}`;
        wanted.add(key);
        let img = tiles.get(key);
        if (!img) {
          img = tilePool.get(key);
          if (img) tilePool.delete(key);
          else {
            img = el("img", "map-tile");
            img.alt = "";
            img.draggable = false;
            img.decoding = "async";
            img.referrerPolicy = "strict-origin-when-cross-origin";   // the tile policy asks for a Referer
            img.addEventListener("error", () => img.classList.add("tile-missing"));
            img.src = `${TILE_URL}${key}.png`;
          }
          tiles.set(key, img);
          tileLayer.appendChild(img);
        }
        img.style.left = ((x * TILE - cx) * s + W / 2) + "px";
        img.style.top = ((y * TILE - cy) * s + H / 2) + "px";
        img.style.width = img.style.height = (TILE * s + 0.5) + "px";
      }
    }
    for (const [key, img] of tiles) if (!wanted.has(key)) { img.remove(); tiles.delete(key); spare(key, img); }
  }

  function spare(key, img) {
    tilePool.set(key, img);
    while (tilePool.size > TILE_POOL_SPARE) tilePool.delete(tilePool.keys().next().value);
  }

  // When the page is rebuilt, this map's tiles go back in the pool for the next map to pick up.
  box._release = () => { for (const [key, img] of tiles) { img.remove(); spare(key, img); } tiles.clear(); };

  let frame = null;
  let lastFull = 0;
  /** The full redraw: tiles, lines, markers and labels for the current view. */
  function drawFull() {
    if (frame) { cancelAnimationFrame(frame); frame = null; }
    pane.style.transform = "";
    shown = { ...store };
    lastFull = performance.now();
    drawTiles();
    for (const fn of listeners) fn();
  }
  function redraw() { if (!frame) frame = requestAnimationFrame(drawFull); }

  /** The cheap version while the map is moving: slide and stretch what's already drawn. */
  function follow() {
    const k = 2 ** (store.zoom - shown.zoom);
    const s = scale();
    const tx = (W / 2) * (1 - k) + (shown.mx - store.mx) * s;
    const ty = (H / 2) * (1 - k) + (shown.my - store.my) * s;
    // Gone past the extra edge? Then it's time for a real redraw (but not too often).
    const offEdge = Math.abs(tx) + (W / 2) * Math.abs(1 - k) > MAP_MARGIN * 0.8 ||
                    Math.abs(ty) + (H / 2) * Math.abs(1 - k) > MAP_MARGIN * 0.8 || k < 0.7 || k > 1.45;
    if (offEdge && performance.now() - lastFull > MIN_REDRAW_GAP_MS) { drawFull(); return; }
    pane.style.transform = `translate(${tx}px, ${ty}px) scale(${k})`;
  }

  let moving = false;
  let settleTimer = null;
  function startMoving() {
    if (moving) return;
    moving = true;
    state.dragging = true;                       // hold back page refreshes and tooltips until it stops
    box.classList.add("moving");
    hideTip();
  }
  function settle() {
    clearTimeout(settleTimer);
    if (!moving) return;
    moving = false;
    box.classList.remove("moving", "dragging");
    drawFull();
    state.dragging = false;
    if (state.renderPending) { state.renderPending = false; render(); }
  }

  function zoomAround(newZoom, px, py) {
    newZoom = Math.min(maxZoom, Math.max(minZoom, newZoom));
    const mx = store.mx + (px - W / 2) / scale();
    const my = store.my + (py - H / 2) / scale();
    store.zoom = newZoom;
    store.mx = mx - (px - W / 2) / scale();
    store.my = my - (py - H / 2) / scale();
  }

  /** Zoom by a whole step (buttons, double-click): redraw straight away. */
  function zoomAt(newZoom, px = W / 2, py = H / 2) { zoomAround(newZoom, px, py); redraw(); }

  box.addEventListener("wheel", (event) => {
    if (!event.target.closest || !event.target.closest(".map-pane")) return;    // not over the controls or boxes
    event.preventDefault();
    const rect = box.getBoundingClientRect();
    startMoving();
    zoomAround(store.zoom - event.deltaY * 0.002, event.clientX - rect.left, event.clientY - rect.top);
    follow();
    clearTimeout(settleTimer);
    settleTimer = setTimeout(settle, SETTLE_MS);
  }, { passive: false });
  pane.addEventListener("dblclick", (event) => {
    const rect = box.getBoundingClientRect();
    zoomAt(store.zoom + 1, event.clientX - rect.left, event.clientY - rect.top);
  });
  let drag = null;
  pane.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    drag = { x: event.clientX, y: event.clientY, mx: store.mx, my: store.my, moved: false, id: event.pointerId };
  });
  pane.addEventListener("pointermove", (event) => {
    if (!drag) return;
    const dx = event.clientX - drag.x, dy = event.clientY - drag.y;
    if (!drag.moved) {
      if (Math.hypot(dx, dy) < 3) return;
      drag.moved = true;
      pane.setPointerCapture(drag.id);
      startMoving();
      box.classList.add("dragging");
    }
    store.mx = drag.mx - dx / scale();
    store.my = drag.my - dy / scale();
    follow();
  });
  const endDrag = () => {
    const moved = drag && drag.moved;
    drag = null;
    if (moved) settle();
  };
  pane.addEventListener("pointerup", endDrag);
  pane.addEventListener("pointercancel", endDrag);

  const controls = el("div", "map-controls");
  add(controls,
    button("+", "", () => zoomAt(Math.round(store.zoom) + 1), "Zoom in"),
    button("−", "", () => zoomAt(Math.round(store.zoom) - 1), "Zoom out"),
    button("⌂", "", () => { [store.mx, store.my] = mercator(home.lon, home.lat); store.zoom = home.zoom; redraw(); }, "Back to HQ"));
  box.appendChild(controls);

  return {
    W, H, layers, overlay, motion, box, toScreen, redraw, drawFull,
    zoom: () => store.zoom,
    onDraw(fn) { listeners.push(fn); },
    /** Zoom to fit points (in mercator units), with some room round the edge. */
    fit(points, padding = 60, most = 16) {
      if (!points.length) return;
      const xs = points.map((p) => p[0]), ys = points.map((p) => p[1]);
      const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
      store.mx = (x0 + x1) / 2;
      store.my = (y0 + y1) / 2;
      const span = Math.max((x1 - x0) / (W - 2 * padding), (y1 - y0) / (H - 2 * padding), 1e-9);
      store.zoom = Math.min(most, maxZoom, Math.max(minZoom, Math.log2(1 / span)));
      redraw();
    },
    centreOn(point, zoom) { [store.mx, store.my] = point; if (zoom) store.zoom = zoom; redraw(); },
  };
}

/** A circle on the map that stays the right size on the ground (e.g. the road-works radius). */
function groundCircle(map, layer, lat, lon, radiusKm, className) {
  const centre = mercator(lon, lat);
  const ring = layer.appendChild(svg("circle", { class: className }));
  map.onDraw(() => {
    const [x, y] = map.toScreen(centre);
    ring.setAttribute("cx", x);
    ring.setAttribute("cy", y);
    ring.setAttribute("r", (radiusKm * 1000) / metresPerPixel(lat, map.zoom()));
  });
  return ring;
}

/** A marker that follows the map, built at (0, 0). `shown` can say when it's switched off, so it isn't moved. */
function pin(map, layer, lon, lat, node, shown) {
  const point = mercator(lon, lat);
  layer.appendChild(node);
  map.onDraw(() => {
    if (shown && !shown()) return;
    const [x, y] = map.toScreen(point);
    node.setAttribute("transform", `translate(${x.toFixed(1)},${y.toFixed(1)})`);
  });
  return node;
}

/** The SVG path for a line on screen: only the stretches near the window, without points too close to see. */
function screenPath(points, toScreen, W, H) {
  const lo = -MAP_MARGIN, hiX = W + MAP_MARGIN, hiY = H + MAP_MARGIN;
  let d = "";
  let px = 0, py = 0, havePrev = false, penDown = false, lastX = 0, lastY = 0;
  for (const point of points) {
    const [x, y] = toScreen(point);
    if (havePrev) {
      const near = !(Math.max(px, x) < lo || Math.min(px, x) > hiX || Math.max(py, y) < lo || Math.min(py, y) > hiY);
      if (near) {
        if (!penDown) { d += "M" + px.toFixed(1) + "," + py.toFixed(1); penDown = true; lastX = px; lastY = py; }
        if (Math.abs(x - lastX) + Math.abs(y - lastY) >= 2) { d += "L" + x.toFixed(1) + "," + y.toFixed(1); lastX = x; lastY = y; }
      } else penDown = false;
    }
    px = x; py = y; havePrev = true;
  }
  return d;
}

/** HQ: the marker you can point at, plus its breathing halo in the moving layer. */
function hqMarker(map, hq) {
  pin(map, map.layers.motion, hq.lon, hq.lat, add(svg("g", { class: "hq-mark" }), svg("circle", { class: "hq-halo", r: 16 })));
  const group = svg("g", { class: "hq-mark" });
  add(group, svg("rect", { x: -8, y: -8, width: 16, height: 16, rx: 3 }),
      svg("text", { class: "hq-text", y: 4, "text-anchor": "middle" }, "HQ"));
  return pin(map, map.layers.markers, hq.lon, hq.lat, group);
}

function worksMarker(work, label) {
  const group = svg("g", { class: "work-pin" + (work.closes_road ? " closure" : "") + (work.now === false ? " old" : "") });
  add(group, svg("circle", { class: "pin", r: label ? 10 : 8 }),
      svg("text", { class: "pin-icon", "text-anchor": "middle", y: 4 }, label || "!"));
  return group;
}

/** The ring that spreads out from a current road works pin, in the moving layer. */
function worksPing(map, work, shown) {
  if (work.now === false) return;
  const group = add(svg("g", { class: "work-pin works-layer" + (work.closes_road ? " closure" : "") }), svg("circle", { class: "ping", r: 9 }));
  pin(map, map.layers.motion, work.lon, work.lat, group, shown);
}

function worksTip(work) {
  return [`${work.road || "Road works"}: ${niceLocation(work.location)}`, [
    ["Distance", `${fmt(work.distance_km, 1)} km ${work.direction} of HQ`],
    ["What", work.sub_category || work.category], ["Impact (TfL)", work.severity],
    ["Closes the road", work.closes_road ? "Yes" : "No"], ["Until", dayTime(work.end)]]];
}

// =====================================================================================
// Page 1: Your commute. "Can I get in right now?" (the D-44 design)
// =====================================================================================

/* Line colours, close to TfL's own and lightened a little where needed to show on the dark map. A colour
   only says WHICH line it is; how the line is running is always given in words (and a badge) beside it.
   They aren't copied from TfL's brand guide, so treat them as approximate. */
const LINE_COLOURS = {
  bakerloo: "#c0711c", central: "#e8382c", piccadilly: "#4a7be6", elizabeth: "#9b6ed8",
  lioness: "#f2b632", mildmay: "#3d93dc", district: "#2fa05a", jubilee: "#a0a5a9", victoria: "#2aa3de",
  metropolitan: "#b0447a", northern: "#c9c9c9", "hammersmith-city": "#f08aa8", circle: "#ffd32f",
  "waterloo-city": "#6fc4b3", dlr: "#22b4a8",
};
const BUS_COLOUR = "#9fb7c9";
const OTHER_COLOUR = "#3ddba3";

function lineColour(line) {
  return LINE_COLOURS[line.id] || (line.mode === "bus" ? BUS_COLOUR : OTHER_COLOUR);
}

/** "Elizabeth line" -> "elizabeth", "Lioness" -> "lioness": the departure boards give names, not IDs. */
function lineFromName(name, isBus) {
  return { id: (name || "").toLowerCase().replace(/ line$/, "").replace(/ & /g, "-").replace(/ /g, "-"),
           mode: isBus ? "bus" : "rail" };
}

/** A small mark for a line: a coloured ring for rail, a bus outline for buses. (Not TfL's roundel, which is their trademark.) */
function lineMark(line) {
  const colour = lineColour(line);
  const mark = svg("svg", { class: "line-mark", viewBox: "0 0 24 24", "aria-hidden": "true" });
  if (line.mode === "bus") {
    add(mark, svg("rect", { x: 5, y: 3.5, width: 14, height: 15, rx: 3, fill: "none", stroke: colour, "stroke-width": 2 }),
        svg("path", { d: "M5 11h14M8.5 21v-2.5M15.5 21v-2.5", fill: "none", stroke: colour, "stroke-width": 2, "stroke-linecap": "round" }));
  } else {
    add(mark, svg("circle", { cx: 12, cy: 12, r: 7.5, fill: "none", stroke: colour, "stroke-width": 3.5 }));
  }
  return mark;
}

function colourDot(colour) {
  return add(svg("svg", { class: "dot-mark", viewBox: "0 0 10 10", "aria-hidden": "true" }), svg("circle", { cx: 5, cy: 5, r: 4.5, fill: colour }));
}

/** The short badge beside a disrupted line. TfL's words, shortened: "Severe Delays" -> SEVERE. "DIVERSION" only
    when TfL's own explanation says the route is diverted. */
function statusBadge(line) {
  const short = { "Severe Delays": "SEVERE", "Minor Delays": "MINOR", "Part Suspended": "PART SUSPENDED" }[line.status];
  const diverted = /divert|diversion/i.test(line.reason || "");
  const text = short || (diverted && !line.severe ? "DIVERSION" : line.status.toUpperCase());
  const badge = el("span", "status-badge " + line.level, text);
  badge.title = `TfL says: ${line.status}`;
  return badge;
}

/** Road works impact in TfL's words, as a level. */
function impactLevel(severity) {
  const text = (severity || "").toLowerCase();
  return text.includes("minimal") ? "good" : text.includes("moderate") ? "warning" : text.includes("serious") ? "serious" : "critical";
}

const ICON_PATHS = {
  train: "M7.5 3.5h9a3 3 0 0 1 3 3v8a3 3 0 0 1-3 3h-9a3 3 0 0 1-3-3v-8a3 3 0 0 1 3-3zM4.5 10.5h15M8.5 14.5h.01M15.5 14.5h.01M8 21l2-3.5M16 21l-2-3.5",
  warning: "M12 3.5 2.5 20h19zM12 9.5v5M12 17.3v.2",
  cone: "M9.7 4h4.6l4 15H5.7zM7.9 11h8.2M6.7 15.5h10.6M3.5 19.5h17",
};

function icon(name, className) {
  return add(svg("svg", { class: "kpi-icon " + (className || ""), viewBox: "0 0 24 24", "aria-hidden": "true" }),
             svg("path", { d: ICON_PATHS[name] }));
}

/** One of the header's three figures. With `onClick` it's a button that takes you to the detail. */
function kpi(iconName, iconClass, value, unit, label, onClick, hint) {
  const box = onClick ? button("", "kpi", onClick, hint) : el("div", "kpi");
  const big = el("div", "kpi-value", value);
  if (unit) big.appendChild(el("small", "", unit));
  add(box, icon(iconName, iconClass), big, el("div", "kpi-label", label));
  return box;
}

const commuteView = {};          // where the Commute map is looking; kept between refreshes
const COMMUTE_RADIUS_KM = 1.4;   // the Commute map starts this far round HQ: the nearest stations, clearly apart (D-45)

function drawNow(main, data) {
  const now = data.now;
  if (!now) {
    main.appendChild(emptyMessage("No checks yet. Start the monitor (python commute_monitor.py --every 15) and this page fills in."));
    return;
  }
  const layout = el("div", "commute");
  const mapCard = el("section", "card map-card commute-map");
  const disruptions = el("section", "commute-section disruptions");
  disruptions.id = "now-lines";
  const trends = el("section", "commute-section trends");
  trends.id = "now-trends";
  const departures = el("section", "commute-section departures");
  const roads = el("section", "commute-section roads-works");
  roads.id = "now-roads";
  add(layout, mapCard, disruptions, trends, departures, roads);
  main.appendChild(layout);
  drawTrends(trends, data);

  // ---- Line disruptions: fine lines between rows, a coloured bar for each line ----
  add(disruptions, el("h2", "section-title", "Line disruptions"),
      el("p", "muted", `Current issues affecting travel to ${data.hq.name}.`));
  const list = el("div", "dis-list");
  const disruptionRows = [];
  for (const line of now.lines.filter((l) => l.disrupted)) {
    const row = el("div", "dis-row");
    row.id = `now-line-${line.id}`;
    row.style.setProperty("--line", lineColour(line));          // the coloured bar (CSSOM is allowed by the CSP)
    const reason = el("p", "dis-reason", line.reason || line.status);
    if (line.reason) reason.title = line.reason;
    const link = line.mode === "national-rail" ? el("span", "muted small", "No map shape")
      : button("View map →", "link", () => { state.mapFocus = line.id; location.hash = "#map"; }, "Show this line on the live map");
    add(row, add(el("div", "dis-name"), lineMark(line), el("span", "", lineName(line))), statusBadge(line), reason, link);
    if (line.planned) reason.appendChild(el("span", "dis-planned", ` Planned: ${line.planned}`));
    list.appendChild(row);
    disruptionRows.push([row, line.id]);
  }
  const fine = now.lines.filter((l) => !l.disrupted);
  if (fine.length) {
    const tick = el("span", "big-tick", "✓");
    tick.setAttribute("aria-hidden", "true");
    list.appendChild(add(el("div", "dis-fine"),
      add(el("div", "dis-fine-head"), tick, el("span", "serif", `${plural(fine.length, "service")} running normally`)),
      el("p", "muted", fine.map(lineName).join(", "))));
  }
  disruptions.appendChild(list);

  // The map is drawn after the disruptions so it can be as tall as they are (side by side on a wide
  // screen), leaving no gap under it. On a narrow screen they stack, so the map keeps 500 px.
  const sideBySide = !window.matchMedia("(max-width: 1200px)").matches;
  const listHeight = Math.round(disruptions.getBoundingClientRect().height);
  const map = drawCommuteMap(mapCard, data, sideBySide ? Math.min(900, Math.max(500, listHeight)) : 500);

  // Point at a disruption: its line stands out on the map
  for (const [row, id] of disruptionRows) {
    row.addEventListener("mouseenter", () => map.focusLine(id));
    row.addEventListener("mouseleave", () => map.focusLine(null));
  }

  // ---- Next departures: trains and buses apart, each stop a little departure board ----
  add(departures, add(el("div", "section-head"), el("h2", "section-title", "Next departures"),
                      el("p", "muted", "Counting down from the latest check.")));
  const shownBefore = new Map();      // what each countdown said last time, so a change can flip in
  const sections = [
    ["Trains", now.stops.filter((s) => s.type !== "bus stop"), { mode: "rail", id: "" }],
    ["Buses", now.stops.filter((s) => s.type === "bus stop"), { mode: "bus", id: "" }],
  ].filter(([, stops]) => stops.length);
  const grids = [];
  for (const [title, stops, mark] of sections) {
    const grid = el("div", "boards-grid");
    grids.push([grid, stops]);
    departures.appendChild(add(el("div", "dep-section"), add(el("h3"), lineMark(mark), title), grid));
  }
  const paint = () => {
    for (const [grid, stops] of grids) {
      grid.replaceChildren();
      for (const stop of stops) grid.appendChild(departureBoard(stop, shownBefore, map));
    }
  };
  paint();
  every(15, paint);

  // ---- Roads and works: the main roads, then the nearest works as a table ----
  add(roads, el("h2", "section-title", "Roads & works"),
      el("p", "muted", `Main roads, and works within ${data.hq.radius_km} km of HQ, nearest first.`));
  const pills = el("div", "road-pills");
  for (const road of now.roads) {
    pills.appendChild(add(el("div", "road-pill"), el("span", "road-name", road.name.replace(/^North Circular \((.+)\)$/, "$1")),
                          statusChip(road.level, road.description || road.status)));
  }
  roads.appendChild(pills);
  roads.appendChild(el("p", "note-box", "TfL rates each main road as a whole, so this can be about works miles away."));
  roads.appendChild(el("h3", "spaced", "Nearest works"));
  if (now.works.length) {
    const table = el("table", "works-table");
    const head = el("tr");
    for (const [text, cls] of [["Road", ""], ["Distance", "num"], ["Severity", ""]]) head.appendChild(el("th", cls, text));
    const body = el("tbody");
    now.works.slice(0, 6).forEach((w, index) => {
      const severity = w.closes_road ? statusChip("critical", "Closes the road")
        : add(el("span", "impact"), el("span", "impact-dot " + impactLevel(w.severity)), w.severity || "Not given");
      const row = add(el("tr"),
        add(el("td", "road-cell"), el("strong", "", w.road || "Road works"), el("span", "", niceLocation(w.location))),
        el("td", "num", `${fmt(w.distance_km, 1)} km`), add(el("td"), severity));
      row.title = `${w.sub_category || w.category || "Works"} · ${w.distance_km !== null ? fmt(w.distance_km, 1) + " km " + w.direction + " of HQ" : ""}`;
      row.addEventListener("mouseenter", () => { row.classList.add("picked"); map.pickWorks(index); });
      row.addEventListener("mouseleave", () => { row.classList.remove("picked"); map.pickWorks(null); });
      body.appendChild(row);
    });
    roads.appendChild(add(table, add(el("thead"), head), body));
  } else {
    roads.appendChild(el("p", "muted", "No works within the radius."));
  }
  roads.appendChild(button("All road works on a map →", "link", () => { location.hash = "#roads"; }));
}

// ---- Getting busier or quieter? Running better or worse? (D-46) ----
// The server works out every comparison (dashboard_server.py, trends_page); this only shows them.
// Busier and worse are amber, quieter and better green, always with an arrow and words too.

const TREND_LOOK = {
  busier: { cls: "up", arrow: "↑", words: "Getting busier" },
  quieter: { cls: "down", arrow: "↓", words: "Getting quieter" },
  steady: { cls: "flat", arrow: "→", words: "Steady" },
  worse: { cls: "up", arrow: "↓", words: "Worse" },
  better: { cls: "down", arrow: "↑", words: "Better" },
  same: { cls: "flat", arrow: "→", words: "Same" },
};

function trendPill(kind, words) {
  const look = TREND_LOOK[kind];
  const pill = el("span", "trend-pill " + look.cls);
  const arrow = el("span", "trend-arrow", look.arrow);
  arrow.setAttribute("aria-hidden", "true");
  return add(pill, arrow, el("span", "", words || look.words));
}

function dayName(iso) {
  return new Date(iso).toLocaleDateString("en-GB", { weekday: "long" });
}

/** "2026-12-17T20:06:00" -> "8pm", "07:40" -> "7:40am": how people say a time. */
function clockWords(iso) {
  const [h, m] = [Number(iso.slice(11, 13)), Number(iso.slice(14, 16))];
  const near = Math.floor(m / 15) * 15;                        // the start of TfL's 15-minute slot, as the server uses (usual_busyness)
  const hour = (h + (near === 60 ? 1 : 0)) % 24;
  const minutes = near % 60;
  return `${hour % 12 || 12}${minutes ? ":" + String(minutes).padStart(2, "0") : ""}${hour < 12 ? "am" : "pm"}`;
}

function percentOf(share) { return `${Math.round(share * 100)}%`; }

const BUSY_WORDS = { quiet: "Quiet", busy: "Busy", "very busy": "Very busy" };
const BUSY_PEOPLE = { quiet: 1, busy: 2, "very busy": 3 };

/** Three small people, 1 to 3 filled, and the word: the way travel apps show crowding. */
function busyBadge(level) {
  const badge = el("div", "busy-badge");
  const people = svg("svg", { class: "busy-people", viewBox: "0 0 42 16", "aria-hidden": "true" });
  for (let i = 0; i < 3; i++) {
    const on = level && i < BUSY_PEOPLE[level];
    const g = add(svg("g", { class: on ? "on" : "off", transform: `translate(${i * 14} 0)` }),
                  svg("circle", { cx: 6, cy: 3.6, r: 2.8 }), svg("path", { d: "M1 15.5c0-3.8 2.2-6.2 5-6.2s5 2.4 5 6.2z" }));
    people.appendChild(g);
  }
  return add(badge, people, el("span", "busy-level", level ? BUSY_WORDS[level] : "No usual pattern"));
}

/** One sentence that answers the panel's question before any picture. */
function busySummary(stations, services) {
  const parts = [];
  const name = (s) => s.name.replace(" (Underground)", "");
  const list = (items) => items.length > 1 ? `${items.slice(0, -1).join(", ")} and ${items.at(-1)}` : items[0];
  for (const level of ["very busy", "busy", "quiet"]) {
    const here = stations.filter((s) => s.level === level).map(name);
    if (here.length) parts.push(`${list(here)} ${here.length > 1 ? "are" : "is"} ${level}`);
  }
  let text = parts.length ? parts.join("; ") + "." : "";
  const busier = stations.filter((s) => s.vs_usual === "busier").map(name);
  if (busier.length) text += ` ${list(busier)} ${busier.length > 1 ? "are" : "is"} busier than normal for now.`;
  if (services && services.ready) {
    text += ` Since ${hhmm(services.since)}, ${plural(services.worse, "service")} got worse and ${services.better} got better.`;
  }
  return text.trim() || "Leave the monitor running: this fills in after a couple of checks.";
}

function drawTrends(box, data) {
  const trends = data.trends;
  if (!trends) return;
  const crowd = trends.crowding;
  const head = add(el("div", "section-head"), el("h2", "section-title", "Getting busier or quieter?"));
  if (crowd.headline) head.appendChild(trendPill(crowd.headline));
  box.appendChild(head);
  const withData = crowd.stations.filter((s) => s.now !== null);
  box.appendChild(el("p", "trend-summary", busySummary(withData, trends.services)));      // words first
  const grid = el("div", "trends-grid");
  box.appendChild(grid);

  // ---- Stations: how busy (people icons, a word and a bar from empty to a usual rush hour), then normal or not ----
  // Each tell stands on its own: the number of filled people, the word, the colour and the bar all say the same.
  const stations = el("div", "trend-part");
  add(stations, add(el("h3"), lineMark({ mode: "rail", id: "" }), "How busy are the stations?"));
  if (!crowd.stations.length) {
    stations.appendChild(el("p", "muted", "No stations are set up for busyness (crowding_stations in config.json)."));
  } else if (!withData.length) {
    stations.appendChild(el("p", "muted", "No busyness readings yet. They arrive with the next check."));
  }
  if (withData.some((s) => s.level)) {
    const tick = el("span", "busy-key-tick");
    tick.setAttribute("aria-hidden", "true");
    stations.appendChild(add(el("div", "busy-scale"), el("span", "", "Empty"),
      add(el("span", "busy-key"), tick, "normal for now"), el("span", "", "Usual rush hour")));
  }
  for (const s of withData) {
    const row = el("div", "busy-row " + (s.level ? s.level.replace(" ", "-") : "unknown"));
    const bar = el("div", "busy-bar");
    if (s.share !== null) {
      const top = Math.max(1, s.share, s.usual_share || 0);           // the bar ends at a usual rush hour (or beyond, if busier)
      const fill = el("span", "busy-fill");
      fill.style.setProperty("--w", `${(100 * s.share) / top}%`);      // CSSOM is allowed by the CSP
      bar.appendChild(fill);
      if (s.usual_share !== null) {
        const mark = el("span", "busy-usual");
        mark.style.setProperty("--u", `${(100 * s.usual_share) / top}%`);
        bar.appendChild(mark);
      }
    }
    const notes = el("div", "busy-words");
    if (s.vs_usual) {
      const when = `${dayName(s.at)} ${clockWords(s.at)}`;
      const look = { busier: ["busier", `Busier than normal for ${when}`], quieter: ["quieter", `Quieter than normal for ${when}`],
                     steady: ["steady", `Normal for ${when}`] }[s.vs_usual];
      notes.appendChild(trendPill(look[0], look[1]));
    }
    if (s.trend) notes.appendChild(trendPill(s.trend, { busier: "Filling up", quieter: "Emptying", steady: "No change" }[s.trend]
                                                    + ` since ${hhmm(s.previous_at)}`));
    add(row, el("div", "busy-name", s.name.replace(" (Underground)", "")), busyBadge(s.level), bar, notes);
    withTip(row, s.name, () => [
      ["Now", s.share !== null ? `${percentOf(s.share)} of a usual rush hour` : "–"],
      ["Normal for now", s.usual_share !== null ? `${percentOf(s.usual_share)} of a usual rush hour` : "not available"],
      ["Last check", s.previous !== null ? `${hhmm(s.previous_at)}` : "none in the last 45 min"],
      ["TfL's figures (now / normal / rush hour)", `${fmt(s.now, 1)} / ${fmt(s.usual, 1)} / ${fmt(s.peak, 1)}`],
    ]);
    stations.appendChild(row);
  }
  const missing = crowd.stations.filter((s) => s.now === null).map((s) => s.name);
  if (withData.length && missing.length) stations.appendChild(el("p", "muted small", `No reading for ${missing.join(", ")}.`));
  if (withData.length) {
    const notes = ["Compared with each station's own usual rush hour, from TfL's live data (Underground stations only)."];
    if (!withData.some((s) => s.trend)) notes.push("Filling up or emptying shows from the next check.");
    if (!crowd.has_typical) notes.push("Busy levels appear once the dashboard has fetched the usual pattern from TfL.");
    stations.appendChild(el("p", "muted small", notes.join(" ")));
  }
  grid.appendChild(stations);

  // ---- Lines and routes: status now against an hour or so ago, and the typical wait ----
  const services = trends.services;
  const part = el("div", "trend-part");
  add(part, add(el("h3"), lineMark({ mode: "bus" }), "Running better or worse?"));
  grid.appendChild(part);
  if (!services.ready) {
    part.appendChild(el("p", "muted", "Needs about an hour of checks to compare. Leave the monitor running and this fills in."));
    return;
  }
  part.appendChild(el("p", "muted small",
    `Each line's TfL status now against ${hhmm(services.since)}, and its typical wait in the last hour against the hour before.`));
  const changed = services.lines.filter((l) => l.verdict !== "same");
  const same = services.lines.filter((l) => l.verdict === "same");
  const list = el("div", "trend-list");
  for (const line of changed) {
    const what = [];
    if (line.then_status && line.then_status !== line.status) what.push(`${line.then_status} → ${line.status}`);
    if (line.wait_change !== null && Math.abs(line.wait_change) >= 2) {
      what.push(`typical wait ${minutesText(line.wait_then)} → ${minutesText(line.wait_now)}`);
    }
    const row = add(el("div", "trend-row"), add(el("div", "dis-name"), lineMark(line), el("span", "", lineName(line))),
                    el("div", "trend-what", what.join(" · ") || line.status), trendPill(line.verdict));
    row.style.setProperty("--line", lineColour(line));
    list.appendChild(row);
  }
  if (!changed.length) {
    list.appendChild(add(el("div", "trend-row calm"), el("span", "serif", `Everything is running as it was at ${hhmm(services.since)}.`)));
  }
  part.appendChild(list);
  if (same.length && changed.length) {
    part.appendChild(el("p", "muted small", `The same as at ${hhmm(services.since)}: ${same.map(lineName).join(", ")}.`));
  }
}

/** One stop as a departure board: its name, then the next few departures with amber countdowns. */
function departureBoard(stop, shownBefore, map) {
  const isBus = stop.type === "bus stop";
  const names = [...new Set(stop.departures.map((d) => d.line))];
  const board = el("div", "dep-board");
  board.appendChild(add(el("div", "dep-head"), lineMark(isBus ? { mode: "bus" } : lineFromName(names[0], false)),
    add(el("div"), el("div", "dep-stop", stop.stop),
        el("div", "dep-sub", isBus ? (names.length ? `Bus stop · ${names.join(", ")}` : "Bus stop") : names.join(" · ") || "Station"))));
  // A station with one line already names it in the heading, so its rows leave it out and the
  // destination gets the room. Bus stops and shared stations keep it: it's how you tell them apart.
  const oneLine = !isBus && names.length === 1;
  const due = dueDepartures(stop, 4);
  if (!due.length) board.appendChild(el("div", "empty-board", "Nothing due from the latest check."));
  for (const { dep, minutes } of due) {
    const row = add(el("div", "dep dep-dot" + (oneLine ? " one-line" : isBus ? " bus" : "")),
                    colourDot(lineColour(lineFromName(dep.line, isBus))));
    if (!oneLine) row.appendChild(el("span", "line", dep.line));
    // TfL sometimes leaves the destination out; say so rather than show a gap
    row.appendChild(el("span", "dest" + (dep.destination ? "" : " muted"), dep.destination || "Destination not given"));
    const isDue = minutes <= 1;
    const time = el("span", "min" + (isDue ? " due" : ""), isDue ? "Due" : String(minutes));
    if (!isDue) time.appendChild(el("small", "", "min"));
    const key = `${stop.id}|${dep.line}|${dep.expected}|${dep.destination}`;
    if (shownBefore.has(key) && shownBefore.get(key) !== minutes) time.classList.add("changed");
    shownBefore.set(key, minutes);
    board.appendChild(add(row, time));
  }
  // Point at a station's board: the station is picked out on the map (bus stops aren't drawn there)
  if (!isBus) {
    board.addEventListener("mouseenter", () => map.pickStation(stop.id));
    board.addEventListener("mouseleave", () => map.pickStation(null));
  }
  return board;
}

/** The Commute page's map: your lines in their own colours, your stations, road works and HQ.
    Returns ways to pick things out on it, used when you point at the lists beside it. */
function drawCommuteMap(card, data, height) {
  const nothing = { focusLine() {}, pickStation() {}, pickWorks() {} };
  if (!mapStore.data) {
    card.classList.add("map-waiting");
    card.appendChild(emptyMessage(mapStore.status === "failed" ? (mapStore.message || "The map couldn't load.")
      : "Getting the shapes of the lines from TfL (about a minute, only the first time)…"));
    return nothing;
  }
  const { hq, now } = data;
  const project = projectMap();
  const statusById = new Map(now.lines.map((line) => [line.id, line]));
  const map = createMap(card, { height, store: commuteView, home: { lon: hq.lon, lat: hq.lat, zoom: 14.5 } });
  const { layers, overlay, motion } = map;
  motion.classList.toggle("hide-motion", !mapLayers.motion);     // the same switch as on the live map

  // Lines: buses thin and quiet underneath, rail lines on top in their colours with a soft glow
  const parts = [];
  const groups = new Map();
  const watched = project.lines.filter((line) => line.watched);
  for (const line of [...watched].sort((a, b) => (b.mode === "bus") - (a.mode === "bus"))) {
    const colour = lineColour(line);
    const isBus = line.mode === "bus";
    const group = svg("g", { class: "map-line c-line" + (isBus ? " c-bus" : "") });
    for (const points of line.m) {
      const paths = isBus ? [svg("path", { class: "c-core", stroke: colour })]
        : [svg("path", { class: "c-glow", stroke: colour }), svg("path", { class: "c-core", stroke: colour })];
      for (const path of paths) group.appendChild(path);
      parts.push([points, paths]);
    }
    const info = statusById.get(line.id);
    withTip(group, isBus ? `Bus ${line.name}` : line.name, [["Status", info ? info.status : "Not in the latest check"]]
      .concat(info && info.reason ? [["Why", info.reason.length > 140 ? info.reason.slice(0, 137) + "…" : info.reason]] : []));
    groups.set(line.id, group);
    layers.lines.appendChild(group);
  }
  map.onDraw(() => {
    for (const [points, paths] of parts) {
      const d = screenPath(points, map.toScreen, map.W, map.H);
      for (const path of paths) path.setAttribute("d", d);
    }
  });

  // Your stations, labelled. A station on a disrupted line gets a ring spreading out from it.
  const railIds = new Set(watched.filter((l) => l.mode !== "bus").map((l) => l.id));
  const stations = project.stops.filter((stop) => stop.type === "station");
  const stationGroups = new Map();
  // Two stations can share a name and almost a spot (Harlesden Underground and Overground),
  // so the map labels each place once, without the bracket. The tooltip keeps the full name.
  const labelled = new Set();
  for (const stop of stations) {
    const first = stop.lines.find((id) => railIds.has(id));
    const place = stop.name.replace(/\s*\(.*\)\s*$/, "");
    const group = add(svg("g", { class: "c-station" }),
      svg("circle", { r: 6.5, stroke: first ? lineColour({ id: first }) : OTHER_COLOUR }),
      svg("circle", { class: "c-ring", r: 15 }));
    if (!labelled.has(place)) {
      labelled.add(place);
      group.appendChild(svg("text", { class: "c-label", x: 11, y: -9 }, place));
    }
    pin(map, layers.markers, stop.lon, stop.lat, group);
    stationGroups.set(stop.id, group);
    const deps = (now.stops.find((s) => s.id === stop.id) || { departures: [] });
    withTip(group, stop.name, () => {
      const rows = dueDepartures(deps, 4).map(({ dep, minutes }) => [`${dep.line} to ${dep.destination}`, dueText(minutes)]);
      return rows.length ? rows : [["Next departures", "none in the latest check"]];
    });
    const worst = stop.lines.map((id) => statusById.get(id)).filter((l) => l && l.disrupted)
      .sort((a, b) => LEVEL_RANK[b.level] - LEVEL_RANK[a.level])[0];
    // The ring animates its own size, so its place on the map goes on a group round it
    if (worst) pin(map, motion, stop.lon, stop.lat, add(svg("g"), svg("circle", { class: "c-alert " + worst.level, r: 9 })));
  }

  // Road works near HQ
  const worksNodes = [];
  for (const work of now.works) {
    if (work.lat === null || work.lon === null) { worksNodes.push(null); continue; }
    const node = pin(map, layers.markers, work.lon, work.lat,
      add(svg("g", { class: "c-works" + (work.closes_road ? " closure" : "") }),
          svg("path", { d: "M0 -11 L10 7 L-10 7 Z" }), svg("text", { y: 4.5, "text-anchor": "middle" }, "!")));
    const [title, rows] = worksTip(work);
    withTip(node, title, rows);
    worksNodes.push(node);
  }

  // HQ: a pin and a label card
  const [hqName, hqPlace] = hq.name.split(/,\s*/);
  const hqGroup = add(svg("g", { class: "c-hq" }),
    svg("path", { class: "c-hq-pin", d: "M0 0 C-3 -7 -10 -11 -10 -19 A10 10 0 0 1 10 -19 C10 -11 3 -7 0 0 Z" }),
    svg("circle", { class: "c-hq-dot", cy: -19, r: 3.6 }),
    svg("rect", { class: "c-hq-card", x: 16, y: -44, width: 128, height: hqPlace ? 44 : 28, rx: 8 }),
    svg("text", { class: "c-hq-name", x: 27, y: -24 }, hqName),
    hqPlace ? svg("text", { class: "c-hq-place", x: 27, y: -8 }, `(${hqPlace})`) : null);
  pin(map, layers.markers, hq.lon, hq.lat, hqGroup);
  withTip(hqGroup, hq.name, [["Postcode", hq.postcode]]);

  // Picking things out: one line, one station or one set of works at a time
  const focusLine = (id) => {
    for (const group of groups.values()) group.classList.remove("focused");
    const group = id && groups.get(id);
    overlay.classList.toggle("focus", Boolean(group));
    if (group) group.classList.add("focused");
  };
  const pickOne = (nodes, chosen) => { for (const node of nodes) if (node) node.classList.toggle("picked", node === chosen); };

  // "Nearby services": a key that's also a way in. Point to pick a line out; click for the live map.
  const chips = el("div", "chip-row");
  const shown = watched.filter((l) => l.mode !== "bus" || (statusById.get(l.id) || {}).disrupted)
    .sort((a, b) => (LEVEL_RANK[levelOf(statusById, b.id)] - LEVEL_RANK[levelOf(statusById, a.id)]));
  for (const line of shown) {
    const chip = button("", "service-chip", () => { state.mapFocus = line.id; location.hash = "#map"; }, "Show on the live map");
    add(chip, line.mode === "bus" ? lineMark(line) : colourDot(lineColour(line)), line.mode === "bus" ? `Bus ${line.name}` : line.name);
    chip.addEventListener("mouseenter", () => focusLine(line.id));
    chip.addEventListener("mouseleave", () => focusLine(null));
    chips.appendChild(chip);
  }
  const services = add(el("div", "map-services"), add(el("div", "map-services-title"), lineMark({ mode: "bus", id: "" }), "Nearby services"), chips);
  card.appendChild(services);

  // Start centred on HQ, showing COMMUTE_RADIUS_KM all round (once; after that your view is kept). The
  // "Nearby services" panel covers the bottom of the map, so HQ goes in the middle of the part above it.
  if (!commuteView.fitted) {
    const dLat = COMMUTE_RADIUS_KM / 111.32;
    const dLon = COMMUTE_RADIUS_KM / (111.32 * Math.cos((hq.lat * Math.PI) / 180));
    const covered = services.getBoundingClientRect().height + 26;
    const [, hqY] = mercator(hq.lon, hq.lat);
    const [, southY] = mercator(hq.lon, hq.lat - dLat);
    const [westX] = mercator(hq.lon - dLon, hq.lat);
    const [eastX] = mercator(hq.lon + dLon, hq.lat);
    // fit the circle into the uncovered height, then move the centre down by half the covered strip
    const [h, w] = [map.H - covered, map.W];
    const zoom = Math.min(16, Math.log2(Math.min((w - 24) / (eastX - westX), (h - 24) / (2 * (southY - hqY)))));
    map.centreOn([(westX + eastX) / 2, hqY + covered / 2 / 2 ** zoom], zoom);
    commuteView.fitted = true;
  }
  map.drawFull();

  return {
    focusLine,
    pickStation: (id) => pickOne(stationGroups.values(), id ? stationGroups.get(id) : null),
    pickWorks: (index) => pickOne(worksNodes, index === null ? null : worksNodes[index]),
  };
}

/** A stop's departures that haven't gone yet, soonest first, each with its minutes counted down live. */
function dueDepartures(stop, limit = Infinity) {
  return stop.departures
    .map((dep) => { const live = minutesUntil(dep.expected); return { dep, minutes: live === null ? dep.minutes : live }; })
    .filter(({ minutes }) => minutes >= 0)
    .slice(0, limit);
}

function dueText(minutes) { return minutes <= 1 ? "due" : minutes + " min"; }

/** One departure as a row: line, destination, minutes. */
function departureRow({ dep, minutes }) {
  return add(el("div", "dep"), el("span", "line", dep.line), el("span", "dest", dep.destination),
             el("span", "min" + (minutes <= 1 ? " due" : ""), dueText(minutes)));
}

/** Minutes until a departure, counted down live from its expected time. */
function minutesUntil(expected) {
  if (!expected) return null;
  return Math.round((new Date(expected).getTime() - Date.now()) / 60000);
}

// =====================================================================================
// Page 2: Live map. "What's happening around HQ?" (D-39, D-40)
// =====================================================================================

const mapStore = { status: "unknown", message: "", data: null, projected: null };
const mapView = {};                       // where the live map is looking; kept between refreshes
const roadsView = {};                     // the same for the Roads page's map
const mapLayers = { bus: true, context: true, works: true, stations: false,
                    motion: localStorage.getItem("mapMotion") !== "off" };   // remembered in this browser

async function loadMap() {
  try {
    const response = await fetch("/api/map", { cache: "no-store" });
    const answer = await response.json();
    mapStore.status = answer.status;
    mapStore.message = answer.message;
    if (answer.map && answer.map !== mapStore.data) {
      mapStore.data = answer.map;
      mapStore.projected = null;
    }
  } catch (error) {
    mapStore.status = "failed";
    mapStore.message = "Can't reach the dashboard server. Is it still running?";
  }
  if (mapStore.status === "loading" || mapStore.status === "missing") setTimeout(loadMap, 4000);
  if (state.page === "map" || state.page === "now") render();
}

/** Every line and stop in map units, once. */
function projectMap() {
  if (mapStore.projected) return mapStore.projected;
  const map = mapStore.data;
  mapStore.projected = {
    lines: map.lines.map((line) => ({ ...line, m: line.paths.map((path) => path.map(([lon, lat]) => mercator(lon, lat))) })),
    stations: map.stations.map((s) => ({ ...s, m: mercator(s.lon, s.lat) })),
    stops: map.stops.map((s) => ({ ...s, m: mercator(s.lon, s.lat) })),
  };
  return mapStore.projected;
}

function levelOf(statusById, lineId) {
  const line = statusById.get(lineId);
  return line ? line.level : "none";
}

function worstLevel(levels) {
  return levels.reduce((worst, level) => (LEVEL_RANK[level] > LEVEL_RANK[worst] ? level : worst), "none");
}

function drawMap(main, data) {
  if (!mapStore.data) {
    const text = { loading: "Getting the shapes of the lines from TfL (about a minute, only the first time)…",
                   failed: mapStore.message || "The map couldn't load." }[mapStore.status] || "Loading the map…";
    main.appendChild(emptyMessage(text));
    return;
  }
  const hq = data.hq;
  const now = data.now;
  const project = projectMap();
  const statusById = new Map((now ? now.lines : []).map((line) => [line.id, line]));
  const watchedIds = new Set(project.lines.filter((l) => l.watched).map((l) => l.id));

  const layout = el("div", "map-layout");
  const mapCard = el("div", "card map-card");
  const side = el("aside", "map-side");
  add(layout, mapCard, side);
  main.appendChild(layout);
  const H = Math.max(480, window.innerHeight - 230);
  side.style.maxHeight = H + "px";
  // Starts close in round HQ (D-45); zoom out with − or the mouse wheel for the wider area
  const map = createMap(mapCard, { height: H, store: mapView, home: { lon: hq.lon, lat: hq.lat, zoom: 14 } });
  const { layers, overlay, motion } = map;
  const applyLayers = () => {
    for (const [name, on] of Object.entries(mapLayers)) {
      overlay.classList.toggle("hide-" + name, !on);
      motion.classList.toggle("hide-" + name, !on);
    }
  };
  applyLayers();

  // ---- Lines: grey for the rest of the network, status colours for the ones you watch ----
  // The still parts go in the main layer; the moving dots and the "severe" pulse go in the moving layer.
  const routeParts = [];                                // [map points, path elements that share its shape]
  const lineGroups = new Map();                         // line id -> [still group, moving group]
  const ordered = [...project.lines].sort((a, b) => (a.watched - b.watched) || ((b.mode === "bus") - (a.mode === "bus")));
  for (const line of ordered) {
    const level = line.watched ? levelOf(statusById, line.id) : "context";
    const kind = line.mode === "bus" ? "bus" : "rail";
    const cls = `map-line ${line.watched ? "watched" : "context"} ${kind} lvl-${level}`;
    const group = svg("g", { class: cls });
    const moving = svg("g", { class: cls });
    const animated = line.watched ? (level === "critical" ? "pulse" : level === "none" ? null : "flow") : null;
    for (const points of line.m) {
      const paths = line.watched ? [svg("path", { class: "casing" }), svg("path", { class: "route" })]
                                 : [svg("path", { class: "route" }), svg("path", { class: "route-hit" })];
      for (const path of paths) group.appendChild(path);
      if (animated) paths.push(moving.appendChild(svg("path", { class: animated })));
      routeParts.push([points, paths, line.watched ? (kind === "bus" ? "bus" : null) : "context"]);
    }
    const info = statusById.get(line.id);
    withTip(group, line.mode === "bus" ? `Bus ${line.name}` : line.name, line.watched
      ? [["Status", info ? info.status : "Not in the latest check"], ["Type", MODE_NAMES[line.mode] || line.mode]]
          .concat(info && info.reason ? [["Why", info.reason.length > 140 ? info.reason.slice(0, 137) + "…" : info.reason]] : [])
      : [["Type", MODE_NAMES[line.mode] || line.mode], ["Status", "Not one you watch, so not checked"]]);
    lineGroups.set(line.id, [group, moving]);
    layers.lines.appendChild(group);
    if (animated) motion.appendChild(moving);
  }
  map.onDraw(() => {
    for (const [points, paths, switchedBy] of routeParts) {
      if (switchedBy && !mapLayers[switchedBy]) continue;      // switched off: don't work out its shape
      const d = screenPath(points, map.toScreen, map.W, map.H);
      for (const path of paths) path.setAttribute("d", d);
    }
  });

  // ---- Radius, stations, works, stops, HQ ----
  groundCircle(map, layers.under, hq.lat, hq.lon, hq.radius_km, "radius-ring");
  const lineNames = new Map(project.lines.map((l) => [l.id, l.name]));
  for (const station of project.stations) {
    const dot = pin(map, layers.markers, station.lon, station.lat, svg("circle", { class: "station-dot", r: 3 }), () => mapLayers.stations);
    withTip(dot, station.name, () => [["Lines", station.lines.map((id) => lineNames.get(id) || id).join(", ")]]);
  }
  for (const work of (now ? now.works : []).filter((w) => w.lat !== null && w.lon !== null)) {
    const node = pin(map, layers.markers, work.lon, work.lat, worksMarker(work), () => mapLayers.works);
    node.classList.add("works-layer");
    worksPing(map, work, () => mapLayers.works);
    const [title, rows] = worksTip(work);
    withTip(node, title, rows);
  }
  const departuresById = new Map((now ? now.stops : []).map((s) => [s.id, s]));
  for (const stop of project.stops) {
    const level = worstLevel(stop.lines.filter((id) => watchedIds.has(id)).map((id) => levelOf(statusById, id)));
    const group = svg("g", { class: `stop-mark ${stop.type === "bus stop" ? "bus" : "station"} lvl-${level}` });
    if (stop.type === "bus stop") add(group, svg("rect", { x: -5, y: -5, width: 10, height: 10, rx: 2.5 }));
    else add(group, svg("circle", { r: 7 }));
    if (LEVEL_RANK[level] >= 1) {
      add(group, svg("circle", { class: "badge", cx: 8, cy: -8, r: 6.5 }), svg("text", { class: "badge-icon", x: 8, y: -4.5, "text-anchor": "middle" }, "!"));
    }
    pin(map, layers.markers, stop.lon, stop.lat, group);
    withTip(group, stop.name, () => {
      const rows = stop.lines.filter((id) => watchedIds.has(id)).map((id) => {
        const info = statusById.get(id);
        return [/^\d/.test(id) ? `Bus ${id}` : (info ? info.name : id), info ? info.status : "–"];
      });
      const deps = dueDepartures(departuresById.get(stop.id) || { departures: [] }, 4);
      for (const { dep, minutes } of deps) rows.push([`${dep.line} to ${dep.destination}`, dueText(minutes)]);
      if (!deps.length) rows.push(["Next departures", "none in the latest check"]);
      return rows;
    });
  }
  const hqNode = hqMarker(map, hq);
  withTip(hqNode, hq.name, [["Postcode", hq.postcode], ["Dashed circle", `${hq.radius_km} km: road works inside it are counted`]]);

  // ---- Line names, placed where they don't overlap ----
  const tags = project.lines.filter((l) => l.watched);
  map.onDraw(() => {
    layers.labels.replaceChildren();
    const W = map.W, H = map.H;
    const boxes = [[W / 2 - 30, H / 2 - 30, 60, 60]];          // keep HQ clear
    const fits = (x, y, w, h) => x > 50 && y > 8 && x + w < W - 8 && y + h < H - 30 &&
      !boxes.some(([bx, by, bw, bh]) => x < bx + bw && x + w > bx && y < by + bh && y + h > by);
    const target = Math.min(W, H) * 0.3;
    for (const line of tags) {
      if (line.mode === "bus" && !mapLayers.bus) continue;
      const text = line.name;
      const w = text.length * 6.8 + 12, h = 17;
      // Every fourth point is plenty to find a spot, and a quarter of the work.
      const points = line.m.flat().filter((_, i) => i % 4 === 0).map(map.toScreen).filter(([x, y]) => x > 0 && y > 0 && x < W && y < H);
      const dist = ([x, y]) => Math.abs(Math.hypot(x - W / 2, y - H / 2) - target);
      points.sort((a, b) => dist(a) - dist(b));
      const spot = points.slice(0, 60).find(([x, y]) => fits(x - w / 2, y - h / 2, w, h));
      if (!spot) continue;
      const [x, y] = [spot[0] - w / 2, spot[1] - h / 2];
      boxes.push([x, y, w, h]);
      const level = levelOf(statusById, line.id);
      add(layers.labels, svg("rect", { class: `line-tag lvl-${level}`, x, y, width: w, height: h, rx: 8.5 }),
          svg("text", { class: "line-tag-text", x: x + w / 2, y: y + 12, "text-anchor": "middle" }, text));
    }
  });

  // ---- On-map boxes: live pill and main roads ----
  mapCard.appendChild(add(el("div", "map-live"), el("span", "live-dot"), now ? `Latest check ${hhmm(now.started)}` : "No checks yet"));
  if (now && now.roads.length) {
    const roads = add(el("div", "map-roads"), el("div", "map-roads-title", "Main roads (TfL rates the whole road)"));
    for (const road of now.roads) roads.appendChild(add(el("div", "side-row"), el("span", "side-name", road.name), statusChip(road.level, road.description || road.status)));
    mapCard.appendChild(roads);
  }

  // ---- Side panel ----
  const section = (title) => side.appendChild(add(el("section", "side-section"), el("h3", "", title)));
  const highlight = (id) => {
    overlay.classList.toggle("focus", Boolean(id));
    motion.classList.toggle("focus", Boolean(id));
    for (const [lineId, groups] of lineGroups) for (const group of groups) group.classList.toggle("focused", lineId === id);
  };
  const focusLine = (line) => map.fit(line.m.flat(), 50, 15);

  const watchedSection = section("Lines you watch");
  watchedSection.appendChild(el("p", "muted small", "Point at one to pick it out; click to zoom to it."));
  const watchedLines = project.lines.filter((l) => l.watched)
    .sort((a, b) => (LEVEL_RANK[levelOf(statusById, b.id)] - LEVEL_RANK[levelOf(statusById, a.id)]) || ((a.mode === "bus") - (b.mode === "bus")));
  for (const line of watchedLines) {
    const info = statusById.get(line.id);
    const level = levelOf(statusById, line.id);
    const row = button("", "side-line", () => focusLine(line), "Zoom to this line");
    add(row, el("span", "side-name", line.mode === "bus" ? `Bus ${line.name}` : line.name),
        level === "none" ? el("span", "muted small", "not checked") : statusChip(level, info.status));
    for (const [event, id] of [["mouseenter", line.id], ["focus", line.id], ["mouseleave", null], ["blur", null]]) {
      row.addEventListener(event, () => highlight(id));
    }
    watchedSection.appendChild(row);
  }

  const toggles = section("Show on the map");
  for (const [key, label] of [["bus", "Bus routes you watch"], ["context", "Other Tube, Overground and DLR lines (grey)"],
                              ["works", "Road works"], ["stations", "Every station (dots)"],
                              ["motion", "Moving dots and pulses (switch off to save power)"]]) {
    const box = el("input");
    box.type = "checkbox";
    box.checked = mapLayers[key];
    box.addEventListener("change", () => {
      mapLayers[key] = box.checked;
      if (key === "motion") localStorage.setItem("mapMotion", box.checked ? "on" : "off");
      applyLayers();
      map.redraw();
    });
    toggles.appendChild(add(el("label", "toggle"), box, label));
  }

  const rail = (now ? now.lines : []).filter((l) => l.mode === "national-rail");
  if (rail.length) {
    const box = section("National Rail (no map shape)");
    for (const l of rail) box.appendChild(add(el("div", "side-row"), el("span", "side-name", l.name), statusChip(l.level, l.status)));
  }

  const depList = el("div");
  section("Next departures (counting down)").appendChild(depList);
  const paintDepartures = () => {
    depList.replaceChildren();
    for (const stop of now ? now.stops : []) {
      const upcoming = dueDepartures(stop, 3);
      const box = add(el("div", "side-stop"), el("div", "side-name", stop.stop));
      if (!upcoming.length) box.appendChild(el("div", "muted small", "Nothing due from the latest check"));
      for (const item of upcoming) box.appendChild(departureRow(item));
      depList.appendChild(box);
    }
  };
  paintDepartures();
  every(15, paintDepartures);

  const legend = section("Key");
  add(legend,
    add(el("div", "side-row"), el("span", "key-line good"), el("span", "", "Good service (dots flow quickly)")),
    add(el("div", "side-row"), el("span", "key-line warning"), el("span", "", "Problems (dots crawl)")),
    add(el("div", "side-row"), el("span", "key-line critical"), el("span", "", "Severe problems (line flashes)")),
    add(el("div", "side-row"), el("span", "key-line context"), el("span", "", "Not one you watch")),
    add(el("div", "side-row"), el("span", "key-pin", "!"), el("span", "", "Road works (red: closes the road)")),
    add(el("div", "side-row"), el("span", "key-hq", "HQ"), el("span", "", `Bighams HQ; dashed circle ${hq.radius_km} km`)),
    el("p", "muted small", "Colours come from the latest check (every 15 minutes). The dots show a line is running; " +
      "they aren't real trains or buses. Drag to move, scroll or double-click to zoom."));

  if (state.mapFocus) {
    const line = project.lines.find((l) => l.id === state.mapFocus);
    state.mapFocus = null;
    if (line) { focusLine(line); highlight(line.id); setTimeout(() => highlight(null), 2500); }
  }
  map.drawFull();
}

// =====================================================================================
// Page 3: Lines. "Which lines let me down, and when?"
// =====================================================================================

/** A line's level for the period: severe at any point beats other problems. */
function periodLevel(line) {
  return !line.problems ? "good" : line.severe ? "critical" : "warning";
}

function drawLines(main, data) {
  const page = data.lines;
  const lines = page.lines;
  if (!lines.length) { main.appendChild(emptyMessage("No checks in this period. Try a longer date range.")); return; }
  const troubled = lines.filter((l) => l.problems);

  const headline = el("section", "card headline");
  headline.appendChild(el("h2", "", troubled.length
    ? `${troubled.length} of ${lines.length} lines and routes had problems`
    : `All ${lines.length} lines and routes ran without problems`));
  headline.appendChild(el("p", "muted", periodWords(data)));
  if (troubled.length) {
    const list = el("ul", "plain-list");
    for (const line of troubled.slice(0, 6)) {
      const stillNow = line.now && line.now.level !== "good";
      list.appendChild(add(el("li"), statusChip(periodLevel(line), lineName(line)),
        ` had problems for ${duration(line.problem_minutes)}, usually “${line.usual_problem}”`
        + (stillNow ? `, and still has: ${line.now.status} since ${sinceWords(line.now.since)}.`
                    : `. Good service again since ${sinceWords(line.now.since)}.`)));
    }
    headline.appendChild(list);
  }
  main.appendChild(headline);

  const strips = card("lines-strips", "Line by line, over time", "Worst first. Each bar is one spell of a status, with its times; point at one for more.",
    (body) => {
      body.appendChild(timeline(lines.map((line) => ({ ...line, name: lineName(line), sub: modeName(line) })),
                                page.window, data.peaks));
      body.appendChild(timelineKey());
    },
    { columns: [{ label: "Line" }, { label: "Type" }, { label: "Checks", num: true }, { label: "With problems", num: true },
                { label: "Usually" }, { label: "Severe", num: true }, { label: "Last problem" }],
      rows: lines.map((l) => [lineName(l), MODE_NAMES[l.mode] || l.mode, l.checks, l.problems, l.usual_problem || "–",
                             l.severe, l.last_problem ? dayTime(l.last_problem) : "–"]) });
  strips.classList.add("stack");
  main.appendChild(strips);

  const periods = ["AM peak", "off-peak", "PM peak", "weekend"].filter((p) => lines.some((l) => l.by_period[p]));
  const peaks = data.peaks || {};
  const periodTitle = (p) => peaks[p] ? `${p} (${peaks[p][0]}–${peaks[p][1]})` : p[0].toUpperCase() + p.slice(1);
  const whenCard = card("lines-when", "When do the problems happen?",
    "For each line that had problems: how many checks in each part of the day found a problem.",
    (body) => {
      if (!troubled.length) { body.appendChild(emptyMessage("No problems in this period.")); return; }
      body.appendChild(makeTable([{ label: "Line" }, ...periods.map((p) => ({ label: periodTitle(p) }))],
        troubled.map((line) => [lineName(line), ...periods.map((p) => {
          const [bad, checks] = line.by_period[p] || [0, 0];
          if (!checks) return el("span", "muted", "no checks");
          const cell = el("span", "share");
          const bar = el("span", "share-bar");
          const fill = el("span", "share-fill" + (bad ? "" : " none"));
          fill.style.width = (100 * bad / checks) + "%";
          add(cell, add(bar, fill), `${bad} of ${checks}`);
          return cell;
        })])));
      if (periods.length === 1) body.appendChild(el("p", "note-box", `So far every check was ${periods[0]}. The other parts of the day appear once the monitor has run through them.`));
    });
  whenCard.classList.add("stack");
  main.appendChild(whenCard);
  strips._paint();
  whenCard._paint();
}

// =====================================================================================
// Page 4: Buses and waits. "If I go to the stop now, how long will I wait?"
// =====================================================================================

function drawWaits(main, data) {
  const page = data.waits;
  if (!page.stops.length) { main.appendChild(emptyMessage("No departures in this period. Try a longer date range.")); return; }
  const all = page.stops.flatMap((stop) => stop.services.map((s) => ({ ...s, stop: stop.name })));
  const best = [...all].sort((a, b) => a.typical - b.typical)[0];
  const worstHour = [...page.by_hour].sort((a, b) => b.avg_wait - a.avg_wait)[0];

  const headline = add(el("section", "card headline"),
    el("h2", "", `Turn up at one of your stops and you'll typically wait ${minutesText(page.overall)}`),
    el("p", "muted", periodWords(data)),
    el("p", "", "“Typical wait” is how long until the next one leaves if you arrive at a random moment, averaged over the checks. " +
                "The bar shows the shortest to the longest wait seen; the dot is the typical wait."));
  main.appendChild(headline);
  add(main, add(el("div", "grid tiles stack"),
    tile("Quickest service", best ? minutesText(best.typical) : "–", "", best ? `${best.line} towards ${best.towards}, at ${best.stop}` : ""),
    tile("Worst time of day", worstHour ? hourLabel(worstHour.hour) : "–", "",
         worstHour ? `${minutesText(worstHour.avg_wait)} typical wait then` : ""),
    tile("Services watched", all.length, "", `at ${plural(page.stops.length, "stop")} and station${page.stops.length === 1 ? "" : "s"}`)));

  const scaleMax = Math.max(30, Math.ceil(Math.max(...all.map((s) => s.longest)) / 10) * 10);
  const grid = el("div", "stop-grid stack");
  for (const stop of page.stops) {
    const box = add(el("section", "card stop-card " + (stop.type === "bus stop" ? "bus" : "rail")),
      add(el("div", "card-head"), add(el("div"), el("h2", "", stop.name), el("p", "muted small", stop.type === "bus stop" ? "Bus stop" : "Station"))));
    const scale = add(el("div", "wait-row wait-scale"), el("span"), el("span"));
    const axis = add(el("span", "wait-axis"), el("span", "", "0"), el("span", "", `${scaleMax / 2}`), el("span", "", `${scaleMax} min`));
    add(scale, axis, el("span", "muted small", "Typical"));
    box.appendChild(scale);
    for (const s of stop.services) {
      const row = el("div", "wait-row");
      const range = el("span", "range");
      const spread = el("span", "range-span");
      spread.style.left = (100 * s.shortest / scaleMax) + "%";
      spread.style.width = Math.max(1, 100 * (s.longest - s.shortest) / scaleMax) + "%";
      const dot = el("span", "range-dot");
      dot.style.left = (100 * s.typical / scaleMax) + "%";
      add(range, spread, dot);
      add(row, el("span", "badge " + (stop.type === "bus stop" ? "bus" : "rail"), s.line),
          add(el("span", "towards"), el("span", "muted small", "to "), s.towards),
          range, el("span", "typical num", minutesText(s.typical)));
      withTip(row, `${s.line} towards ${s.towards}`, [["Typical wait", minutesText(s.typical)], ["Shortest seen", minutesText(s.shortest)],
        ["Longest seen", minutesText(s.longest)], ["Half the time under", minutesText(s.median)], ["Checks", s.samples]]);
      box.appendChild(row);
    }
    grid.appendChild(box);
  }
  main.appendChild(grid);

  const byHour = card("waits-hour", "Typical wait by time of day", "All your stops together, by the hour the check ran.",
    (body) => columnChart(body, page.by_hour.map((h) => ({
      label: String(h.hour).padStart(2, "0"), value: h.avg_wait,
      tip: [`${hourLabel(h.hour)}–${hourLabel(h.hour + 1)}`, [["Typical wait", minutesText(h.avg_wait)], ["Departures counted", h.samples]]],
    })), { yLabel: "minutes" }),
    { columns: [{ label: "Hour" }, { label: "Typical wait (min)", num: true }, { label: "Departures counted", num: true }],
      rows: page.by_hour.map((h) => [hourLabel(h.hour), fmt(h.avg_wait, 1), h.samples]) });
  byHour.classList.add("stack");
  main.appendChild(byHour);
  byHour._paint();
}

// =====================================================================================
// Page 5: Roads. "Is anything on the roads near HQ going to slow me down?"
// =====================================================================================

function drawRoads(main, data) {
  const page = data.roads;
  const hq = data.hq;
  const current = page.works.filter((w) => w.now);
  const closures = current.filter((w) => w.closes_road);

  const headline = add(el("section", "card headline"),
    el("h2", "", current.length
      ? `${plural(current.length, "set")} of road works within ${hq.radius_km} km of HQ${closures.length ? `, ${closures.length} closing a road` : ", none closing a road"}`
      : `No road works within ${hq.radius_km} km of HQ right now`),
    el("p", "muted", periodWords(data)));
  if (page.roads.length) {
    const chips = el("div", "chips");
    for (const road of page.roads) chips.appendChild(add(el("span", "road-chip"), el("strong", "", road.name + ": "), statusChip(road.latest_level, road.latest_description || road.latest_status)));
    add(headline, el("p", "", "Main roads, as TfL rates them now (for the whole road, not just near HQ):"), chips);
  }
  main.appendChild(headline);

  const layout = el("div", "grid two stack roads-layout");
  const mapCard = el("section", "card map-card roads-map");
  const listCard = add(el("section", "card"), add(el("div", "card-head"), add(el("div"),
    el("h2", "", "The works, nearest first"),
    el("p", "muted small", "Numbers match the map. Point at one to find it; click to zoom in."))));
  add(layout, mapCard, listCard);
  main.appendChild(layout);

  const H = 520;
  const startZoom = Math.log2((156543.03 * Math.cos(hq.lat * Math.PI / 180) * H) / (2.3 * hq.radius_km * 1000));
  const map = createMap(mapCard, { height: H, store: roadsView, home: { lon: hq.lon, lat: hq.lat, zoom: startZoom } });
  groundCircle(map, map.layers.under, hq.lat, hq.lon, hq.radius_km, "radius-ring");
  hqMarker(map, hq);
  map.motion.classList.toggle("hide-motion", !mapLayers.motion);     // the same switch as on the live map
  const pins = new Map();
  const list = el("ol", "works-list");
  page.works.forEach((work, i) => {
    const number = String(i + 1);
    const [title, rows] = worksTip(work);
    if (work.lat !== null && work.lon !== null) {
      const node = pin(map, map.layers.markers, work.lon, work.lat, worksMarker(work, number));
      worksPing(map, work);
      withTip(node, title, rows);
      pins.set(work.id, node);
    }
    const item = el("li", work.now ? "" : "old");
    const head = add(el("div", "work-head"), el("span", "work-number" + (work.closes_road ? " closure" : ""), number),
                     el("span", "name", `${work.road || "Road works"} · ${niceLocation(work.location)}`));
    add(item, head,
      el("div", "", `${fmt(work.distance_km, 1)} km ${work.direction} of HQ · ${work.sub_category || work.category} · impact: ${work.severity.toLowerCase()}`),
      el("div", "muted small", `${work.end ? "Until " + dayTime(work.end) : "No end date given"} · seen since ${dayTime(work.first_seen)}` +
                               (work.now ? "" : " · not in the latest check, so it may have finished")));
    if (work.closes_road) item.appendChild(statusChip("critical", "Closes the road"));
    const node = pins.get(work.id);
    if (node) {
      item.addEventListener("mouseenter", () => node.classList.add("picked"));
      item.addEventListener("mouseleave", () => node.classList.remove("picked"));
      item.addEventListener("click", () => map.centreOn(mercator(work.lon, work.lat), 15));
      item.tabIndex = 0;
    }
    list.appendChild(item);
  });
  if (!page.works.length) list.appendChild(el("li", "muted", "No road works near HQ in this period."));
  listCard.appendChild(list);
  map.drawFull();

  const roads = card("roads-strips", "Main roads over time", "TfL's rating for each whole road, as spells with their times.",
    (body) => {
      body.appendChild(timeline(page.roads.map((road) => ({ ...road, sub: "" })), page.window, data.peaks,
                                { quietLabel: "No problems all the time" }));
      body.appendChild(timelineKey());
      body.appendChild(el("p", "note-box", "“Serious” from TfL is about the whole road, which can be miles long. The works list above is what's actually near HQ."));
    },
    { columns: [{ label: "Road" }, { label: "Checks", num: true }, { label: "Not good", num: true }, { label: "Now" }],
      rows: page.roads.map((r) => [r.name, r.checks, r.problems, r.latest_description || r.latest_status]) });
  roads.classList.add("stack");
  main.appendChild(roads);
  roads._paint();
}

// =====================================================================================
// Page 6: Data health. "Is the automation working?"
// =====================================================================================

function drawHealth(main, data) {
  const h = data.health;
  const okPct = h.runs ? (100 * h.ok) / h.runs : null;
  add(main, add(el("div", "grid tiles"),
    tile("Checks in this period", h.runs, "", data.filters.first ? `${dayTime(data.filters.first)} to ${dayTime(data.filters.last)}` : "No checks"),
    tile("Fully ok", okPct === null ? "–" : fmt(okPct, 0), "%",
         h.failed ? statusChip("critical", plural(h.failed, "failed check")) : h.partial ? statusChip("warning", plural(h.partial, "partial check"))
                  : statusChip("good", "No problems")),
    tile("Average check time", fmt(h.avg_duration, 1), "s", "Each check makes about 16 calls to TfL"),
    tile("Most calls in one check", h.max_calls, "of 20", h.max_calls > 20 ? statusChip("critical", "Over the budget") : statusChip("good", "Within the limit")),
  ));

  const perHour = card("health-hour", "Checks per hour", `Should be ${EXPECTED_RUNS_PER_HOUR} an hour (every 15 minutes). Gaps mean the monitor wasn't running.`,
    (body) => columnChart(body, h.per_hour.map((b) => ({
      label: b.hour.slice(11, 13), value: b.runs,
      tip: [dayTime(b.hour + ":00:00"), [["Checks", b.runs], ["Expected", EXPECTED_RUNS_PER_HOUR]]],
    })), { max: EXPECTED_RUNS_PER_HOUR, reference: EXPECTED_RUNS_PER_HOUR, referenceLabel: "expected",
           tickEvery: Math.max(1, Math.ceil(h.per_hour.length / 16)) }),
    { columns: [{ label: "Hour" }, { label: "Checks", num: true }],
      rows: h.per_hour.map((b) => [dayTime(b.hour + ":00:00"), b.runs]) });

  const problems = card("health-problems", "Checks that weren't fully ok", "Partial: some TfL calls failed. Failed: TfL answered nothing.",
    (body) => body.appendChild(makeTable(
      [{ label: "Started" }, { label: "Status" }, { label: "Calls", num: true }, { label: "Failed", num: true },
       { label: "Warnings", num: true }, { label: "Seconds", num: true }],
      h.problems.map((p) => [dayTime(p.started), statusChip(p.status === "failed" ? "critical" : "warning", p.status),
                             p.calls, p.failed, p.warnings, fmt(p.duration, 1)]))));
  main.appendChild(add(el("div", "grid two stack"), perHour, problems));
  perHour._paint();
  problems._paint();
}

// =====================================================================================
// Loading, header and navigation
// =====================================================================================

async function load() {
  const query = new URLSearchParams({ range: state.range, period: state.period });
  try {
    const response = await fetch("/api/dashboard?" + query, { cache: "no-store" });
    if (!response.ok) throw new Error(await response.text());
    const data = await response.json();
    const signature = dataSignature(data);
    const unchanged = state.data && !state.error && signature === state.signature;
    state.data = data;
    state.signature = signature;
    state.error = null;
    if (unchanged) { renderHeader(); return; }      // same figures as before: just update "x min ago" (D-42)
  } catch (error) {
    state.error = error instanceof TypeError ? "Can't reach the dashboard server. Is it still running?"
                                             : (error.message || "Something went wrong.");
  }
  render();
}

/** The data without the parts that change every minute anyway (the clock), so a real change can be spotted. */
function dataSignature(data) {
  return JSON.stringify(data, (key, value) =>
    key === "minutes_since" ? undefined : key === "generated" ? String(value).slice(0, 10) : value);
}

function renderHeader() {
  const data = state.data;
  const fresh = document.getElementById("freshness");
  const refreshed = document.getElementById("refreshed");
  const kpis = document.getElementById("kpis");
  document.getElementById("title").textContent = PAGES[state.page].title;
  fresh.replaceChildren();
  refreshed.title = "";
  if (state.error) {
    fresh.appendChild(el("span", "live critical", "OFFLINE"));
    refreshed.textContent = state.error;
    return;
  }
  if (!data) return;
  const [, place] = data.hq.name.split(/,\s*/);
  document.getElementById("place").textContent = `${place || data.hq.name}, London · ${data.hq.postcode}`;

  const now = data.now;
  kpis.replaceChildren();
  if (now) {
    const c = now.counts;
    const firstSevere = now.lines.find((l) => l.severe);
    const toNow = (id) => () => { if (state.page !== "now") { location.hash = "#now"; setTimeout(() => goTo(id), 300); } else goTo(id); };
    add(kpis,
      kpi("train", c.disrupted ? "warning" : "", c.disrupted, `of ${c.lines}`, "Affected lines", c.disrupted ? toNow("now-lines") : null, "See what's wrong"),
      kpi("warning", c.severe ? "critical" : "", c.severe, "", "Severe disruptions",
          firstSevere ? toNow(`now-line-${firstSevere.id}`) : null, "Go to it"),
      kpi("cone", c.closures ? "critical" : c.works ? "warning" : "", c.works, "", `Roadworks (≤ ${data.hq.radius_km} km)`,
          () => { location.hash = "#roads"; }, "See them on a map"));
  }

  // Is this live? The pill says so; the words beside it say how old the latest check is.
  if (!now) {
    fresh.appendChild(el("span", "live warning", "NO CHECKS YET"));
    refreshed.textContent = "Start the monitor";
  } else if (now.minutes_since > STALE_MINUTES) {
    fresh.appendChild(el("span", "live critical", "STALE"));
    refreshed.textContent = `Last check ${hhmm(now.started)} · ${now.minutes_since} min ago. Is the monitor running?`;
  } else if (now.minutes_since > data.hq.every_minutes + LATE_GRACE_MINUTES) {
    // The next check should have come by now (D-45): amber, before it turns red at STALE_MINUTES
    fresh.appendChild(el("span", "live warning", "LATE"));
    refreshed.textContent = `Last check ${hhmm(now.started)} · ${now.minutes_since} min ago`;
    refreshed.title = `Checks are due every ${data.hq.every_minutes} minutes, so the next one is late.`;
  } else {
    const level = now.status === "ok" ? "" : now.status === "failed" ? " critical" : " warning";
    fresh.appendChild(el("span", "live" + level, now.status === "ok" ? "LIVE" : `LIVE · ${now.status.toUpperCase()}`));
    refreshed.textContent = `Last check ${hhmm(now.started)} · ${now.minutes_since} min ago`;
  }
}

function render() {
  if (state.dragging) { state.renderPending = true; return; }     // finish the drag first
  renderHeader();
  const page = PAGES[state.page];
  for (const link of document.querySelectorAll(".nav a")) {
    if (link.dataset.page === state.page) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  document.title = `${page.title} · Commute dashboard`;
  document.getElementById("filters").hidden = !page.filters;
  for (const b of document.querySelectorAll("#range button")) b.setAttribute("aria-pressed", String(b.dataset.value === state.range));
  document.getElementById("period").value = state.period;
  if (state.data) {
    const f = state.data.filters;
    document.getElementById("filter-note").textContent = f.runs ? plural(f.runs, "check") : "No checks in this period.";
  }

  const main = document.getElementById("page");
  const scrollY = window.scrollY;
  hideTip();
  for (const timer of state.tickers) clearInterval(timer);
  state.tickers = [];
  for (const box of main.querySelectorAll(".slippy")) if (box._release) box._release();
  main.replaceChildren();
  if (!state.data) {
    main.appendChild(emptyMessage(state.error ? "The dashboard couldn't load its data." : "Loading…"));
    return;
  }
  page.draw(main, state.data);
  window.scrollTo(0, scrollY);
}

function setupControls() {
  window.addEventListener("hashchange", () => {
    const name = location.hash.slice(1);
    state.page = PAGES[name] ? name : "now";
    render();
    window.scrollTo(0, 0);
  });
  for (const b of document.querySelectorAll("#range button")) {
    b.addEventListener("click", () => { state.range = b.dataset.value; localStorage.setItem("range", state.range); load(); });
  }
  document.getElementById("period").addEventListener("change", (event) => {
    state.period = event.target.value;
    localStorage.setItem("period", state.period);
    load();
  });

  // Theme: dark unless you choose light; the choice is remembered in this browser.
  const saved = localStorage.getItem("theme");
  if (saved) document.documentElement.dataset.theme = saved;
  const themeLabel = () => { document.getElementById("theme-label").textContent = isDark() ? "Light mode" : "Dark mode"; };
  themeLabel();
  document.getElementById("theme").addEventListener("click", () => {
    const next = isDark() ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    themeLabel();
  });

  // Sidebar: full or icons only (D-45), remembered in this browser. The maps are drawn to the width they
  // had, so the page is drawn again once the sidebar has finished sliding.
  const shell = document.querySelector(".shell");
  const collapse = document.getElementById("collapse");
  const setCollapsed = (on) => {
    shell.classList.toggle("collapsed", on);
    collapse.setAttribute("aria-expanded", String(!on));
    collapse.title = on ? "Make the sidebar wider" : "Make the sidebar narrower";
    collapse.querySelector(".nav-label").textContent = on ? "Expand" : "Collapse";
  };
  setCollapsed(localStorage.getItem("sidebar") === "collapsed");
  collapse.addEventListener("click", () => {
    const on = !shell.classList.contains("collapsed");
    setCollapsed(on);
    localStorage.setItem("sidebar", on ? "collapsed" : "open");
    setTimeout(render, 280);
  });

  let resizeTimer;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(render, 200); });
  const name = location.hash.slice(1);
  state.page = PAGES[name] ? name : "now";
}

document.addEventListener("DOMContentLoaded", () => {
  setupControls();
  render();
  load();
  loadMap();
  setInterval(load, REFRESH_SECONDS * 1000);
});
