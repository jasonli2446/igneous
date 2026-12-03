// Render one figure (SVG) on a white page with the poster's fonts, to PNG:
//   node src/preview.cjs figures/x.svg out/x.png [scale]
const { chromium } = require("playwright");
const fs = require("node:fs");
const path = require("node:path");

(async () => {
  const [svgPath, pngPath, scale = "1"] = process.argv.slice(2);
  const root = path.resolve(__dirname, "..");
  const svg = fs.readFileSync(svgPath, "utf8");
  const html = `<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="file://${root}/src/fonts.css">
<style>html,body{margin:0;background:#fff}</style></head><body>${svg}</body></html>`;
  fs.mkdirSync(path.join(root, "out"), { recursive: true });
  const tmp = path.join(root, "out", "_preview.html");
  fs.writeFileSync(tmp, html);
  const browser = await chromium.launch();
  const page = await browser.newPage({ deviceScaleFactor: Number(scale), viewport: { width: 4000, height: 4000 } });
  await page.goto("file://" + tmp);
  await page.evaluate(() => document.fonts.ready);
  const missing = await page.evaluate(() => [...document.fonts].filter(f => f.status !== "loaded").map(f => f.family + " " + f.weight));
  await page.locator("svg").screenshot({ path: pngPath });
  const box = await page.locator("svg").boundingBox();
  await browser.close();
  console.log("wrote", pngPath, Math.round(box.width), "x", Math.round(box.height), "css px", missing.length ? "fonts not loaded: " + missing.join(", ") : "");
})();
