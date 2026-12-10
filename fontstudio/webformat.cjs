// Local browser probe for the delivered WOFF2 and its sibling SFNT.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

async function main() {
  let playwright;
  try {
    playwright = require(require.resolve("playwright", { paths: [__dirname, path.join(__dirname, "../tests")] }));
  } catch {
    return {status: "unavailable", detail: "Local Playwright is required"};
  }
  const spec = JSON.parse(fs.readFileSync(0, "utf8"));
  const engine = process.env.STUDIO_WEB_ENGINE || "chromium";
  if (!["chromium", "webkit", "firefox"].includes(engine)) return {status: "unavailable", detail: "Unknown browser"};
  let browser;
  try {
    browser = await playwright[engine].launch({executablePath: process.env.STUDIO_BROWSER || undefined,
      args: engine === "chromium" ? ["--disable-background-networking"] : []});
  } catch (error) {
    if (/executable doesn't exist|ENOENT/i.test(error.message)) return {status: "unavailable", detail: "Missing " + engine};
    throw error;
  }
  try {
    const context = await browser.newContext({offline: true, deviceScaleFactor: 1});
    const page = await context.newPage();
    await page.route("**/*", route => route.abort());
    const rows = await page.evaluate(async ({fonts, words, sizes, weights}) => {
      const aliases = ["Delivery", "Control"];
      for (let i = 0; i < 2; ++i) {
        const bytes = Uint8Array.from(atob(fonts[i]), ch => ch.charCodeAt(0));
        const face = new FontFace(aliases[i], bytes, {weight: weights.length > 1 ? "1 1000" : String(weights[0])});
        document.fonts.add(await face.load());
      }
      function paint(family, word, size, weight) {
        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext("2d", {willReadFrequently: true});
        const style = weight + " " + size + "px " + family;
        ctx.direction = "rtl"; ctx.font = style;
        const m = ctx.measureText(word);
        const right = Math.ceil(Math.max(0, m.actualBoundingBoxRight));
        const left = Math.ceil(Math.max(m.width, m.actualBoundingBoxLeft));
        const top = Math.ceil(Math.max(0, m.actualBoundingBoxAscent));
        canvas.width = left + right + 4;
        canvas.height = top + Math.ceil(Math.max(0, m.actualBoundingBoxDescent)) + 4;
        ctx.direction = "rtl"; ctx.textAlign = "right"; ctx.font = style;
        ctx.fillText(word, left + 2, top + 2);
        const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
        return {width: m.width, w: canvas.width, h: canvas.height, pixels};
      }
      const rows = [];
      for (const word of words) for (const size of sizes) for (const weight of weights) {
        const a = paint(aliases[0], word, size, weight), b = paint(aliases[1], word, size, weight);
        const ink = a.pixels.some((n, i) => i % 4 === 3 && n > 0);
        const equal = a.width === b.width && a.w === b.w && a.h === b.h && a.pixels.every((n, i) => n === b.pixels[i]);
        rows.push({word, size, weight, ink, equal, width: a.width, dimensions: [a.w, a.h]});
      }
      return rows;
    }, spec);
    return {status: rows.length && rows.every(r => r.ink && r.equal) ? "pass" : "fail",
      engine, version: browser.version(), rows, device_scale_factor: 1, direction: "rtl", probes: rows.length,
      reference_hash: crypto.createHash("sha256").update(Buffer.from(spec.fonts[1], "base64")).digest("hex")};
  } finally {
    await browser.close();
  }
}
main().then(report => console.log(JSON.stringify(report))).catch(error => {
  console.log(JSON.stringify({status: "fail", detail: String(error.message).slice(0, 1200)}));
});
