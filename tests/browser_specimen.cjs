// Run against pages created by python -m tests.browser_fixture, with no network access.
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const {pathToFileURL} = require("node:url");
const playwright = require("playwright");

async function open(page, folder, name) {
  await page.goto(pathToFileURL(path.join(folder, name + ".html")).href, {waitUntil: "domcontentloaded"});
  await page.waitForFunction(() => document.fonts.status === "loaded", null, {timeout: 20000});
  if (await page.locator("article .sample").count()) await page.waitForFunction(() =>
    [...document.querySelectorAll("article")].every(a => ["error","loaded"].includes(a.dataset.fontState)));
}

async function geometry(page, folder) {
  await open(page, folder, "comparison");
  assert.equal(await page.locator("article:visible").count(), 3);
  const heights = await page.locator(".sample").evaluateAll(nodes => nodes.map(el => el.getBoundingClientRect().height));
  assert.deepEqual(heights, Array(3).fill(heights[0]));
  // Known calibration outline with a flat terminal. Check interior and exterior pixels of the actual
  // browser-rasterized font, independent of the specimen's SVG geometry.
  const mask = await page.evaluate(() => {
    const cv = document.createElement("canvas");
    cv.width = 100; cv.height = 100;
    const ctx = cv.getContext("2d");
    ctx.direction = "ltr"; ctx.textAlign = "left"; ctx.font = "100px fA";
    ctx.fillText("ס", 10, 85);
    return [[42,74], [20,30], [49,82], [57,84]].map(([x,y]) => ctx.getImageData(x,y,1,1).data[3] > 127);
  });
  assert.deepEqual(mask, [true, false, true, false]);

  await page.locator("#reviewTools summary").click();
  await page.locator("#guides").check();
  assert.equal(await page.locator(".curve-panel:visible .metric-line").count(), 15);
  await page.locator("#bezier").check();
  assert(await page.locator(".curve-control").count() > 0);
  await page.locator("#parameters").check();
  const panel = page.locator(".parameter-panel:visible").first();
  const original = await panel.locator("svg").screenshot();
  const values = panel.locator("select").nth(2);
  await values.selectOption("460");
  const changed = await panel.locator("svg").screenshot();
  assert(!changed.equals(original), "editing a live design parameter must move the drawn contour");
  await values.selectOption("430");
  assert((await panel.locator("svg").screenshot()).equals(original), "returning to the same coordinate must restore the raster");
  const source = await panel.locator("svg path").getAttribute("d");
  assert(source.includes("430"), source);
  await page.locator("#trait input[value=counter]").check();
  await page.locator("#letters input").first().check();
  const payload = JSON.parse(await page.locator("#payload").inputValue());
  assert.equal(payload.changes[0].trait, "counter");
  assert.equal(payload.selection.length, 1);
  assert.equal(payload.context.text, "סדר");
  await page.setViewportSize({width:360,height:740});
  await page.evaluate(() => document.documentElement.style.fontSize = "200%");
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), "mobile overflow");
}

async function mixedText(page, folder, engine) {
  await open(page, folder, "woff");
  await page.locator("#reviewTools summary").click();
  const sample = page.locator(".sample");
  const text = "שער \u2066B12\u2069 (3)";
  await page.locator("#word").fill(text);
  assert.equal(await page.locator("#missing").textContent(), "");
  assert.equal(await sample.textContent(), text);
  const positions = await sample.evaluate(el => [...el.textContent].map((_,i) => {
    const range = document.createRange();
    range.setStart(el.firstChild,i); range.setEnd(el.firstChild,i+1);
    return [...range.getClientRects()].find(box => box.width > 0)?.left;
  }));
  assert(positions[0] > positions[1] && positions[1] > positions[2]);
  assert(positions[5] < positions[6] && positions[6] < positions[7]);
  assert(positions[5] < positions[0]);
  await page.locator("#word").fill("B12 שער (3)");
  assert.equal(await sample.evaluate(el => getComputedStyle(el).direction), "ltr");
  await page.locator("#kern").uncheck();
  assert.equal(await sample.evaluate(el => getComputedStyle(el).fontKerning), "none");
  await page.locator("#layout").check();
  await page.locator("#layoutCase").selectOption("בְֱ");
  assert.equal(await page.locator(".mark-box").count(), 2);
  assert.equal(await page.locator(".overlap-box").count(), 1);
  assert.equal(await page.locator(".layout-panel .placed-ink").count(), 3);
  await page.locator(".layout-panel button").click();
  const marked = JSON.parse(await page.locator("#payload").inputValue());
  assert.deepEqual(marked.selection.sort(), ["ְ","ֱ"].sort());
  assert.equal(marked.context.text, "בְֱ");
  assert.equal(marked.context.kerning, false);
  assert.equal(marked.changes[0].trait, "mark_clearance");
  await page.locator("#reading").selectOption("סדר");
  await page.locator("#bezier").check();
  const regular = await page.locator(".curve-ink").getAttribute("d");
  await page.locator("#weight").fill("550");
  assert.notEqual(await page.locator(".curve-ink").getAttribute("d"), regular);
  assert.equal(await sample.evaluate(el => getComputedStyle(el).fontWeight), "550");
  assert.equal(JSON.parse(await page.locator("#payload").inputValue()).context.weight,550);
  await page.locator("#receiptTools summary").click();
  await page.locator("#capture").click();
  await page.waitForFunction(() => !document.querySelector("#receipt").hidden);
  const live = JSON.parse(await page.locator("#receipt").inputValue());
  fs.writeFileSync(path.join(folder, engine + "-display-receipt.json"), JSON.stringify(live,null,2));
  assert.equal(live.format,"woff2"); assert.equal(live.weight,550); assert.equal(live.kerning,"none");
  assert.equal(live.text,"סדר"); assert.match(live.pixel_sha256,/^[0-9a-f]{64}$/);
  assert(live.pixel_dimensions.every(x=>x>0));
  if (engine === "chromium") {
    const client = await page.context().newCDPSession(page);
    await client.send("DOM.enable"); await client.send("CSS.enable");
    const {root} = await client.send("DOM.getDocument");
    const {nodeId} = await client.send("DOM.querySelector",{nodeId:root.nodeId,selector:".sample"});
    const {fonts} = await client.send("CSS.getPlatformFontsForNode",{nodeId});
    assert(fonts.length > 0 && fonts.every(f=>f.isCustomFont && f.glyphCount > 0));
    await client.detach();
  }
  await page.locator("#weight").fill("551");
  assert.equal(await page.locator("#receipt").inputValue(),"");
  assert.equal(await page.locator(".placed-ink").count(),0);
  assert.equal(await page.locator(".curve-panel:visible").count(),0);
  assert.match(await page.locator(".layout-panel").textContent(), /אין מדידה תואמת/);
  await page.locator("#weight").fill("550");
  const measurement = JSON.parse(await page.locator(".layout-panel").getAttribute("data-measurement"));
  assert.equal(measurement.weight,550); assert.equal(measurement.text,"סדר");
  assert.equal(measurement.artifact,live.artifact_sha256);
  assert.equal(measurement.css_size_px,live.css_size_px);
  await page.locator("#size").fill("18");
  assert.equal(JSON.parse(await page.locator(".layout-panel").getAttribute("data-measurement")).css_size_px,18);
  await page.locator("#word").fill("🦦");
  assert.match(await page.locator("#missing").textContent(), /🦦/);
  assert.equal(await sample.textContent(), "");
}

async function safetyAndReading(page, folder) {
  await open(page, folder, "broken");
  await page.waitForFunction(() => document.querySelector("article").dataset.fontState === "error");
  assert.equal(await page.locator(".sample").textContent(),"");
  assert.match(await page.locator(".font-status").textContent(),/לא נטען/);
  assert.equal(await page.locator(".target span").first().textContent(),"");
  await open(page, folder, "mismatched");
  assert.equal(await page.locator('article[data-font-state="error"]').count(),1);
  assert.equal(await page.locator('article[data-font-state="loaded"]').count(),2);
  assert.equal(await page.locator('article[data-font-state="error"] .sample').textContent(),"");
  await open(page, folder, "diagnostic");
  assert(await page.locator("#diagnosticNotice").isVisible());
  assert(!(await page.locator("#feedback").isVisible()));
  assert.match(await page.locator(".font-status").textContent(), /MISSING_COVERAGE/);
  await open(page, folder, "reader");
  const key = JSON.parse(fs.readFileSync(path.join(folder,"reader-key.json"),"utf8"));
  const first = key.trials[0];
  if (first.task === "compare") await page.locator("#choose input").first().check();
  else await page.locator("#answer").fill("בדיקת תוכנה");
  await page.locator("#next").click();
  const download = page.waitForEvent("download");
  await page.locator("#export").click();
  const result = JSON.parse(fs.readFileSync(await (await download).path(),"utf8"));
  assert.equal(result.study_id,key.study_id);
  assert.equal(result.responses[0].id,first.id);
  assert(result.responses[0].outlines_css_px.every(([w,h]) => w>0 && h>0));
  assert.equal(result.responses.length,1);
}

async function comparePlates(page) {
  const file = path.join(__dirname, "../references/design/case-proofs.html");
  await page.goto(pathToFileURL(file).href);
  const plates = page.locator("figure:visible img");
  assert.equal(await plates.count(), 8);
  const links = page.locator("nav a");
  assert.equal(await links.count(), 4);
  for (const link of await links.all()) {
    await link.click();
    assert.equal(await plates.count(), 2);
    const pair = await plates.evaluateAll(images => images.map(image => ({
      width: image.naturalWidth, height: image.naturalHeight,
      displayed: image.getBoundingClientRect().width, src: image.currentSrc
    })));
    const [before, after] = pair;
    assert(before.width > 0 && before.height > 0);
    assert.equal(before.width, after.width);
    assert.equal(before.height, after.height);
    assert(pair.every(image => image.displayed === image.width));
    assert.notEqual(before.src, after.src);
  }
}

(async () => {
  const folder = path.resolve(process.argv[2]);
  const engine = process.argv[3] || "chromium";
  const browser = await playwright[engine].launch({executablePath: process.env.STUDIO_BROWSER || undefined});
  try {
    const page = await browser.newPage({serviceWorkers:"block", viewport:{width:1100,height:880}, reducedMotion:"reduce"});
    const external = [], errors = [];
    // Keep local file and embedded data loads intact. Refuse any external
    // request before transmission and fail the test if the page attempted one.
    await page.context().route(/^https?:/i, route => {
      external.push(route.request().url());
      return route.abort("internetdisconnected");
    });
    await page.context().routeWebSocket(/^wss?:/i, socket => {
      external.push(socket.url());
      socket.close();
    });
    page.on("pageerror", err => errors.push(String(err)));
    await geometry(page, folder);
    await page.setViewportSize({width:1100,height:880});
    await mixedText(page, folder, engine);
    await safetyAndReading(page, folder);
    await comparePlates(page);
    assert.deepEqual(errors, []);
    assert.deepEqual(external, []);
    console.log(engine, browser.version(), "raster, live coordinates, metrics, bidi, mark bounds, spacing, axes and feedback passed");
  } finally {await browser.close();}
})().catch(err => {console.error(err); process.exitCode = 1;});
