const D = JSON.parse(document.getElementById("data").textContent);
const $ = (id) => document.getElementById(id);
const fmt = (n, d = 0) => n.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
const NS = "http://www.w3.org/2000/svg";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const dayAt = (from, n) => new Date(Date.parse(from) + n * 864e5);
const short = (d) => `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
const long = (d) => `${DAYS[d.getUTCDay()]} ${short(d)}`;
const units = (n) => `${fmt(n)} ${Math.abs(n) === 1 ? "unit" : "units"}`;

function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text !== undefined) e.textContent = text;
  parent.append(e);
  return e;
}

function niceTop(max) {
  const step = 10 ** Math.floor(Math.log10(max));
  for (const m of [1, 2, 3, 4, 5, 6, 8, 10]) if (m * step >= max) return m * step;
}

/* One line chart. series: {name, color, values, dots, width}; values line up with days and may hold nulls. */
function lineChart(host, { days, series, cut, decimals = 0, describe }) {
  host.textContent = "";
  const W = Math.max(280, host.clientWidth), H = Math.round(Math.min(320, Math.max(220, W * 0.42)));
  const max = niceTop(Math.max(1, ...series.flatMap((s) => s.values.filter((v) => v !== null))));
  const big = max >= 10000, tick = (v) => (big ? `${fmt(v / 1000)}K` : fmt(v, max < 4 && v % 1 ? 1 : 0));
  const L = 12 + 8 * tick(max).length, R = 8, T = 22, B = 26, n = days.length;
  const x = (i) => L + ((W - L - R) * i) / (n - 1), y = (v) => T + (H - T - B) * (1 - v / max);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": describe, tabindex: 0 }, host);
  const lead = max / 10 ** Math.floor(Math.log10(max) + 1e-9), parts = max === 1 ? 1 : max === 2 ? 2 : { 1: 5, 3: 3, 5: 5, 6: 3 }[Math.round(lead)] || 4;
  for (let k = 0; k <= parts; k++) {
    const v = (max * k) / parts;
    el("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), stroke: k ? "#e3e8e5" : "#aab5af" }, svg);
    el("text", { x: L - 7, y: y(v) + 4, "text-anchor": "end" }, svg, tick(v));
  }
  const every = W < 480 ? 14 : 7;
  for (let i = 0; i < n; i += every) {
    const edge = x(i) > W - 30;
    el("text", { x: x(i), y: H - 6, "text-anchor": i === 0 ? "start" : edge ? "end" : "middle" }, svg, short(days[i]));
  }
  if (cut) {
    const at = (x(cut) + x(cut - 1)) / 2;
    el("line", { x1: at, x2: at, y1: T - 6, y2: H - B, stroke: "#52605a", "stroke-width": 1 }, svg);
    el("text", { x: at + 6, y: T - 8 }, svg, "forecast starts");
  }
  for (const s of series) {
    if (s.dots) {
      s.values.forEach((v, i) => v !== null && el("circle", { cx: x(i), cy: y(v), r: W < 480 ? 2.6 : 3.2, fill: s.color, stroke: "#fff", "stroke-width": 1 }, svg));
      continue;
    }
    let d = "", pen = false;
    s.values.forEach((v, i) => {
      if (v === null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`;
      pen = true;
    });
    el("path", { d, fill: "none", stroke: s.color, "stroke-width": s.width || 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
  }
  const guide = el("line", { y1: T, y2: H - B, stroke: "#15211c", visibility: "hidden" }, svg);
  const tip = document.createElement("div");
  tip.className = "tip";
  tip.hidden = true;
  host.append(tip);
  let at = cut || 0;
  const show = (i) => {
    at = Math.max(0, Math.min(n - 1, i));
    guide.setAttribute("x1", x(at));
    guide.setAttribute("x2", x(at));
    guide.setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.textContent = "";
    for (const line of [long(days[at]), ...series.filter((s) => s.values[at] !== null).map((s) => `${s.name}: ${fmt(s.values[at], s.dots ? 0 : decimals)}`)]) {
      const p = document.createElement("div");
      p.textContent = line;
      tip.append(p);
    }
    const px = (x(at) / W) * host.clientWidth, w = tip.offsetWidth;
    tip.style.left = `${Math.max(0, px + 12 + w > host.clientWidth ? px - w - 12 : px + 12)}px`;
  };
  const hide = () => { tip.hidden = true; guide.setAttribute("visibility", "hidden"); };
  svg.addEventListener("pointermove", (e) => {
    const r = svg.getBoundingClientRect();
    show(Math.round((((e.clientX - r.left) / r.width) * W - L) / ((W - L - R) / (n - 1))));
  });
  svg.addEventListener("pointerleave", hide);
  svg.addEventListener("focus", () => show(at));
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (e) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (step) { e.preventDefault(); show(at + step); }
  });
}

/* ---------- the order desk ---------- */
const nul = (n) => Array(n).fill(null);
function desk() {
  const e = D.examples[+$("item").value];
  const shelf = Math.max(0, Math.round(+$("shelf").value || 0));
  const aim = e.targets.model, order = Math.max(0, aim - shelf);
  $("order").textContent = fmt(order);
  $("sum").textContent = shelf >= aim
    ? `There is already enough on the shelf to reach the target of ${fmt(aim)}.`
    : `Target of ${fmt(aim)} for the next 10 days, minus ${fmt(shelf)} on the shelf.`;
  const have = shelf + order, left = have - e.ten_days;
  $("after").textContent = `What happened next: customers bought ${units(e.ten_days)} in those 10 days. ` +
    (left >= 0 ? `You would have had enough, with ${fmt(left)} left.` : `You would have run short by ${fmt(-left)}.`);
  const start = D.test_dates[0];
  lineChart($("itemplot"), {
    days: Array.from({ length: 56 }, (_, i) => dayAt(start, i - 28)),
    cut: 28,
    decimals: 1,
    describe: `Daily sales of ${name(e)}: 28 days before the order, then the forecast and what was sold in the 28 days after.`,
    series: [
      { name: "Sold", color: "#8c9a93", values: [...e.before, ...e.actual], dots: true },
      { name: "Forecast", color: "#00754f", values: [...nul(28), ...e.forecast], width: 2.5 },
    ],
  });
}
const STATES = { CA: "California", TX: "Texas", WI: "Wisconsin" };
const KINDS = { FOODS: "Food", HOBBIES: "Hobby", HOUSEHOLD: "Household" };
const name = (e) => {
  const [kind, dept, no] = e.item.split("_"), [state, shop] = e.store.split("_");
  return `${KINDS[kind]} item ${dept}-${no}, ${STATES[state]} shop ${shop}`;
};
for (const kind in KINDS) {
  const group = document.createElement("optgroup");
  group.label = { FOODS: "Food", HOBBIES: "Hobbies", HOUSEHOLD: "Household" }[kind];
  D.examples.forEach((e, i) => e.category === kind && group.append(new Option(`${name(e).replace(" item", "").replace(" shop", "")} (${e.speed})`, i)));
  $("item").append(group);
}
$("item").value = D.first;
const pick = () => { $("shelf").value = Math.round(D.examples[+$("item").value].targets.model * 0.3); desk(); };
$("item").addEventListener("change", pick);
$("shelf").addEventListener("input", desk);

/* ---------- all shops together ---------- */
function total() {
  const start = D.test_dates[0];
  lineChart($("totalplot"), {
    days: Array.from({ length: 28 }, (_, i) => dayAt(start, i)),
    describe: "Units sold per day in all ten shops over the 28 test days, against the forecast and last week repeated.",
    series: [
      { name: "Last week repeated", color: "#8c9a93", values: D.total.last_week },
      { name: "Forecast", color: "#00754f", values: D.total.model, width: 2.5 },
      { name: "Sold", color: "#15211c", values: D.total.actual, dots: true },
    ],
  });
}

/* ---------- what it is worth ---------- */
const LABELS = { last_week_plain: "Same as last week", last_week: "Last week plus a margin", textbook: "Textbook safety stock", model: "This model" };
const sum = (a) => a.reduce((x, y) => x + y, 0);
function price(period, policy, i, margin, holding) {
  const g = D.stock[period][policy];
  return [margin * sum(g.lost[i]), holding * sum(g.stock[i])];
}
/* Every method's safety dial is set on the 12 weeks before the test, never on the test itself. */
function dial(policy, margin, holding) {
  const totals = D.stock.tune[policy].lost.map((_, i) => sum(price("tune", policy, i, margin, holding)));
  return totals.indexOf(Math.min(...totals));
}
function worth() {
  const margin = +$("margin").value / 100, holding = +$("holding").value / 100;
  $("marginout").textContent = `${fmt(margin * 100)}%`;
  $("holdingout").textContent = `${fmt(holding * 100, 1)}%`;
  const plain = D.stock.dials.last_week.indexOf(1);
  const rows = Object.keys(LABELS).map((k) => {
    const policy = k === "last_week_plain" ? "last_week" : k;
    const [lost, hold] = price("test", policy, k === "last_week_plain" ? plain : dial(policy, margin, holding), margin, holding);
    return { k, lost, hold, cost: lost + hold };
  });
  const top = Math.max(...rows.map((r) => r.cost));
  $("costbars").textContent = "";
  for (const r of rows) {
    const li = document.createElement("li");
    if (r.k === "model") li.className = "mine";
    const head = document.createElement("div"), track = document.createElement("div"), amount = document.createElement("b");
    head.className = "row";
    amount.textContent = `$${fmt(r.cost / 1000)}K`;
    head.append(LABELS[r.k], amount);
    track.className = "track";
    for (const [cls, v, what] of [["lost", r.lost, "Profit lost to empty shelves"], ["hold", r.hold, "Cost of holding stock"]]) {
      const s = document.createElement("span");
      s.className = cls;
      s.style.width = `${(100 * v) / top}%`;
      s.title = `${what}: $${fmt(v / 1000)}K`;
      track.append(s);
    }
    li.append(head, track);
    $("costbars").append(li);
  }
  const [first, , book, mine] = rows;
  const gap = 1 - mine.cost / book.cost, big = 1 - mine.cost / first.cost;
  const pct = (v) => `${fmt(Math.abs(v) * 100, Math.abs(v) < 0.1 ? 1 : 0)}%`;
  $("verdict").textContent = `At these costs, the model is ${pct(big)} ${big >= 0 ? "cheaper" : "dearer"} than ordering the same as last week, and ${pct(gap)} ${gap >= 0 ? "cheaper" : "dearer"} than textbook safety stock.`;
}
for (const id of ["margin", "holding"]) $(id).addEventListener("input", worth);

pick();
total();
worth();
let width = innerWidth;
addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; desk(); total(); } });
document.fonts?.ready.then(() => { desk(); total(); });
