// Fails if any part of the page is off screen or scrolls sideways, at phone to desktop widths.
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
  await page.fill("#shelf", "99999");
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
  await browser.close();
  problems.forEach((p) => console.error(p));
  console.log(`${sizes.length} screen sizes checked, ${problems.length} problems`);
  process.exitCode = problems.length ? 1 : 0;
})();
