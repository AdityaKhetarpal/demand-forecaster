const D = JSON.parse(document.getElementById("data").textContent);
const $ = (id) => document.getElementById(id);
const fmt = (n, d = 0) => n.toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
const NS = "http://www.w3.org/2000/svg";
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const dayAt = (from, n) => new Date(Date.parse(from) + n * 864e5);
const short = (d) => `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
const long = (d) => `${DAYS[d.getUTCDay()]} ${short(d)}`;
const cost = (which) => +$(which).value / 100;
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
function lineChart(host, { days, series, cut, truck, tall = 0.42, decimals = 0, describe }) {
  host.textContent = "";
  const W = Math.max(280, host.clientWidth), H = Math.round(Math.min(320, Math.max(tall < 0.4 ? 165 : 220, W * tall)));
  const max = niceTop(Math.max(1, ...series.flatMap((s) => s.values.filter((v) => v !== null))));
  const big = max >= 10000, tick = (v) => (big ? `${fmt(v / 1000)}K` : fmt(v, max < 4 && v % 1 ? 1 : 0));
  const L = 12 + 8 * tick(max).length, R = 8, T = 22, B = 26, n = days.length;
  const x = (i) => L + ((W - L - R) * i) / (n - 1), y = (v) => T + (H - T - B) * (1 - v / max);
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": describe, tabindex: 0 }, host);
  const between = (i) => (x(i) + x(i - 1)) / 2;
  if (truck) el("rect", { x: between(cut), y: T, width: W - R - between(cut), height: H - T - B, fill: "#fff7d1" }, svg);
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
    el("line", { x1: between(cut), x2: between(cut), y1: T - 6, y2: H - B, stroke: "#15211c" }, svg);
    el("text", { x: between(cut) - 6, y: T - 8, "text-anchor": "end" }, svg, "order placed");
    el("line", { x1: between(truck), x2: between(truck), y1: T - 6, y2: H - B, stroke: "#15211c", "stroke-dasharray": "3 3" }, svg);
    el("text", { x: between(truck) + 6, y: T - 8 }, svg, W < 480 ? "truck" : "truck arrives");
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
const LEAD = 3, COVER = 10; // the truck arrives before opening on the fourth day, and the next one a week later
const add = (a) => a.reduce((x, y) => x + y, 0);

/* The shelf day by day, as in forecaster/orders.py: sales that find it empty are lost, not saved for later. */
function shelfDays(shelf, order, sales) {
  return sales.map((wanted, i) => {
    if (i === LEAD) shelf += order;
    const sold = Math.min(shelf, wanted);
    shelf -= sold;
    return { left: shelf, lost: wanted - sold };
  });
}

function story(days, run) {
  const wanted = add(days.map((d) => d.wanted)), lost = add(run.map((d) => d.lost));
  const start = `In the 10 days after this order, customers wanted ${units(wanted)}. `;
  if (!lost) return `${start}You would have had enough, with ${fmt(run.at(-1).left)} left when the next truck came.`;
  const early = add(run.slice(0, LEAD).map((d) => d.lost)), first = run.findIndex((d) => d.lost);
  const sales = (n) => `${fmt(n)} ${n === 1 ? "sale" : "sales"}`;
  const out = `The shelf would have run out on ${long(days[first].date)}`;
  if (early === lost) return `${start}${out}, before the truck came, and lost you ${sales(lost)}. No order placed now could arrive in time.`;
  if (early) return `${start}${out}, before the truck came. You would have lost ${sales(lost)}, ${fmt(early)} of them before the truck.`;
  return `${start}${out} and lost you ${sales(lost)}.`;
}

/* One bar a day: what was left at closing or, if the shelf ran empty, the sales it lost. */
function stockChart(host, days, run, describe) {
  host.textContent = "";
  const W = Math.max(250, host.clientWidth), H = 134, T = 34, B = 22, slot = W / run.length;
  const max = Math.max(1, ...run.map((d) => Math.max(d.left, d.lost)));
  const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": describe }, host);
  run.forEach((d, i) => {
    const v = d.lost || d.left, h = ((H - T - B) * v) / max, w = Math.min(44, slot * 0.66), mid = slot * (i + 0.5);
    if (v) el("path", { d: bar(mid - w / 2, H - B - h, w, h), fill: d.lost ? "#d9540b" : "#00754f" }, svg);
    el("text", { x: mid, y: H - B - h - 5, "text-anchor": "middle", class: "value" }, svg, d.lost ? `\u2212${fmt(d.lost)}` : fmt(v));
    el("text", { x: mid, y: H - 5, "text-anchor": "middle" }, svg, W < 300 ? DAYS[days[i].date.getUTCDay()][0] : DAYS[days[i].date.getUTCDay()]);
  });
  el("line", { x1: 0, x2: W, y1: H - B, y2: H - B, stroke: "#aab5af" }, svg);
  el("line", { x1: slot * LEAD, x2: slot * LEAD, y1: 2, y2: H - B, stroke: "#15211c", "stroke-dasharray": "3 3" }, svg);
  el("text", { x: slot * LEAD + 6, y: 11 }, svg, "truck arrives");
}
function bar(x, y, w, h) {
  const r = Math.min(4, h);
  return `M${x} ${y + h}V${y + r}Q${x} ${y} ${x + r} ${y}H${x + w - r}Q${x + w} ${y} ${x + w} ${y + r}V${y + h}Z`;
}

const nul = (n) => Array(n).fill(null);
function salesChart(e) {
  lineChart($("itemplot"), {
    days: Array.from({ length: 28 + COVER }, (_, i) => dayAt(D.test_dates[0], i - 28)),
    cut: 28,
    truck: 28 + LEAD,
    tall: 0.235,
    decimals: 1,
    describe: `Daily sales of ${name(e)}: 28 days before the order, then the forecast and what was sold in the 10 days the order covers.`,
    series: [
      { name: "Sold", color: "#6f7d76", values: [...e.before, ...e.actual.slice(0, COVER)], dots: true },
      { name: "Forecast", color: "#00754f", values: [...nul(28), ...e.forecast.slice(0, COVER)], width: 2.5 },
    ],
  });
}

/* Whole units from 0 to 999, or null. A blank box is a question, not a zero. */
function shelfNow() {
  const text = $("shelf").value.trim();
  return /^\d{1,3}$/.test(text) ? +text : null;
}

function desk() {
  const e = D.examples[+$("item").value], shelf = shelfNow(), bad = shelf === null;
  const at = dial("model", cost("margin"), cost("holding")), aim = e.model_targets[at];
  const wrong = bad ? "Enter a whole number from 0 to 999." : "";
  if ($("shelf-error").textContent !== wrong) $("shelf-error").textContent = wrong;
  $("shelf").setAttribute("aria-invalid", bad);
  $("stock").hidden = bad;
  if (bad) {
    $("order").textContent = "?";
    $("sum").textContent = "The order depends on what is already on the shelf.";
    $("after").textContent = "Enter the units on the shelf to see what would have happened.";
    return;
  }
  const order = Math.max(0, aim - shelf);
  $("order").textContent = fmt(order);
  $("sum").textContent = shelf >= aim
    ? `The shelf already holds the target of ${fmt(aim)}.`
    : `Target of ${fmt(aim)}, minus ${fmt(shelf)} on the shelf. It aims to last until the next truck ${fmt(D.stock.dials.model[at] * 100)}% of the time.`;
  const days = e.actual.slice(0, COVER).map((wanted, i) => ({ wanted, date: dayAt(D.test_dates[0], i) }));
  const run = shelfDays(shelf, order, days.map((d) => d.wanted));
  $("after").textContent = story(days, run);
  stockChart($("stockplot"), days, run, `Units left at closing on each of the 10 days: ${run.map((d) => d.left).join(", ")}. Sales lost each day: ${run.map((d) => d.lost).join(", ")}.`);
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
/* Start with what a shop that keeps to the target would have left after last week's sales. */
const pick = () => {
  const e = D.examples[+$("item").value];
  $("shelf").value = Math.max(0, e.targets.model - add(e.before.slice(-7)));
  salesChart(e);
  desk();
};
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
function price(period, policy, i, margin, holding) {
  const g = D.stock[period][policy];
  return [margin * add(g.lost[i]), holding * add(g.stock[i])];
}
/* Every method's safety dial is set on the 12 weeks before the test, never on the test itself. */
function dial(policy, margin, holding) {
  const totals = D.stock.tune[policy].lost.map((_, i) => add(price("tune", policy, i, margin, holding)));
  return totals.indexOf(Math.min(...totals));
}
function worth() {
  const margin = cost("margin"), holding = cost("holding");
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

/* Both costs can be set beside the order or beside the results. The two pairs of sliders move together. */
const sliders = [...document.querySelectorAll("[data-cost]")];
function showCosts() {
  const text = { margin: `${fmt(cost("margin") * 100)}%`, holding: `${fmt(cost("holding") * 100, 2).replace(/0$/, "")}%` };
  for (const o of document.querySelectorAll("[data-out]")) o.textContent = text[o.dataset.out];
}
for (const s of sliders) {
  s.addEventListener("input", () => {
    for (const twin of sliders) if (twin.dataset.cost === s.dataset.cost) twin.value = s.value;
    showCosts();
    desk();
    worth();
  });
}

const draw = () => { salesChart(D.examples[+$("item").value]); desk(); total(); };
showCosts();
pick();
total();
worth();
let width = innerWidth;
addEventListener("resize", () => { if (innerWidth !== width) { width = innerWidth; draw(); } });
document.fonts?.ready.then(draw);

// The demo opens over the page. Without JavaScript the link opens the video file.
const demo = $("demo"), video = demo.querySelector("video");
$("watch").addEventListener("click", (e) => {
  e.preventDefault();
  demo.showModal();
  video.play().catch(() => {});
});
$("demo-x").addEventListener("click", () => demo.close());
demo.addEventListener("click", (e) => { if (e.target === demo) demo.close(); });
demo.addEventListener("close", () => video.pause());
