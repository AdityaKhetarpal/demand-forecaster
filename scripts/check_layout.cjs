// Fails if any part of the page is off screen or scrolls sideways, at phone to desktop widths, or if the order tool
// tells a different story from a shop worked out here, unit by unit.
const { chromium } = require("playwright");
const path = require("path");

const sizes = [
  [320, 640], [360, 740], [390, 844], [430, 932], [600, 960], [768, 1024],
  [800, 1000], [801, 1000], [844, 390], [1024, 768], [1440, 900],
];

const wide = () => {
  const w = document.documentElement.clientWidth;
  const bad = [];
  if (document.documentElement.scrollWidth > w) bad.push("page scrolls sideways");
  for (const e of document.querySelectorAll("body *")) {
    if (!e.getClientRects().length || e.closest(".skip, thead, .scroll")) continue;
    const r = e.getBoundingClientRect();
    if (r.right > w + 1 || r.left < -1) bad.push(`${e.tagName} "${e.textContent.trim().slice(0, 30)}" is off screen`);
  }
  return [...new Set(bad)];
};

/* Sell one unit at a time. The truck arrives before the fourth day opens. */
function shop(shelf, order, sales) {
  let early = 0, late = 0;
  sales.forEach((wanted, day) => {
    if (day === 3) shelf += order;
    for (let u = 0; u < wanted; u++) {
      if (shelf > 0) shelf--;
      else if (day < 3) early++;
      else late++;
    }
  });
  return { early, late, left: shelf };
}

async function checkStory(browser, problems) {
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await page.goto("file://" + path.join(__dirname, "..", "web", "index.html"));
  const data = JSON.parse(await page.textContent("#data"));
  let stories = 0;
  const seen = async () => ({ order: await page.textContent("#order"), after: await page.textContent("#after") });
  for (const [i, e] of data.examples.entries()) {
    await page.selectOption("#item", String(i));
    for (const shelf of [0, Math.round(e.targets.model * 0.3), e.targets.model, 999]) {
      await page.fill("#shelf", String(shelf));
      const { order, after } = await seen();
      const want = Math.max(0, e.targets.model - shelf), r = shop(shelf, want, e.actual.slice(0, 10)), lost = r.early + r.late;
      const right = lost
        ? after.includes("would have run out") && new RegExp(`lost(?: you)? ${lost} sale`).test(after) && after.includes("before the truck") === r.early > 0
        : after.includes(`enough, with ${r.left} left`);
      if (+order !== want || !right) problems.push(`item ${i}, shelf ${shelf}: order ${order}, "${after}", wanted ${want} ${JSON.stringify(r)}`);
      stories++;
    }
  }
  await page.selectOption("#item", String(data.first));
  for (const text of ["", "-5", "3.7", "1000"]) {
    await page.fill("#shelf", text);
    const { order } = await seen();
    if (order !== "?" || !(await page.isVisible("#shelf-error"))) problems.push(`shelf "${text}" gave the order ${order}`);
  }
  await page.fill("#shelf", "0");
  const orders = [];
  for (const margin of ["10", "25", "50"]) {
    await page.fill("#desk-margin", margin);
    if ((await page.inputValue("#margin")) !== margin) problems.push("the two profit sliders disagree");
    orders.push(+(await page.textContent("#order")));
  }
  if (!(orders[0] < orders[1] && orders[1] < orders[2])) problems.push(`a dearer empty shelf should mean a bigger order: ${orders}`);
  console.log(`${stories} orders checked against a shop worked out by hand; orders at 10%, 25% and 50% profit: ${orders.join(", ")}`);
  await page.close();
}

async function checkSize(browser, [width, height], problems) {
  const page = await browser.newPage({ viewport: { width, height } });
  page.on("pageerror", (e) => problems.push(`${width}: ${e.message}`));
  await page.goto("file://" + path.join(__dirname, "..", "web", "index.html"));
  const check = async (what) => {
    for (const b of await page.evaluate(wide)) problems.push(`${width} ${what}: ${b}`);
  };
  for (const s of await page.$$("summary")) await s.click();
  const items = await page.$$eval("#item option", (o) => o.map((e) => e.value));
  for (const item of items) {
    await page.selectOption("#item", item);
    await check(`item ${item}`);
  }
  await page.fill("#shelf", "999");
  await check("a full shelf");
  for (const [margin, holding] of [["10", "0.1"], ["50", "0.6"], ["25", "0.3"]]) {
    await page.fill("#margin", margin);
    await page.fill("#holding", holding);
    await check(`costs ${margin} and ${holding}`);
  }
  for (const id of ["itemplot", "totalplot"]) {
    await page.$eval(`#${id}`, (e) => e.scrollIntoView({ block: "center" }));
    const box = await (await page.$(`#${id} svg`)).boundingBox();
    for (const at of [0.02, 0.5, 0.98]) {
      await page.mouse.move(box.x + box.width * at, box.y + box.height / 2);
      if (!(await page.isVisible(`#${id} .tip`))) problems.push(`${width} ${id}: no tooltip at ${at}`);
      await check(`${id} tooltip at ${at}`);
    }
  }
  if (process.env.SHOTS) {
    await page.reload();
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(150);
    await page.screenshot({ path: `${process.env.SHOTS}/${width}.png`, fullPage: true });
  }
}

(async () => {
  const browser = await chromium.launch(process.env.CI ? { channel: "chrome" } : {});
  const problems = [];
  await Promise.all(sizes.map((size) => checkSize(browser, size, problems)));
  await checkStory(browser, problems);
  await browser.close();
  problems.forEach((p) => console.error(p));
  console.log(`${sizes.length} screen sizes checked, ${problems.length} problems`);
  process.exitCode = problems.length ? 1 : 0;
})();
