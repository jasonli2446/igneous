// Print out/poster.html to a vector PDF at its page size, and a PNG preview.
//   node src/render.cjs [pdf name] [preview scale]
const { chromium } = require("playwright");
const path = require("node:path");

(async () => {
  const root = path.resolve(__dirname, "..");
  const name = process.argv[2] || "poster";
  const scale = Number(process.argv[3] || "0.5");
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 5760, height: 3840 }, deviceScaleFactor: scale });
  await page.goto("file://" + path.join(root, "out", "poster.html"));
  await page.evaluate(() => document.fonts.ready);
  const failed = await page.evaluate(() => [...document.fonts].filter(f => f.status === "error").map(f => f.family));
  if (failed.length) throw new Error("fonts failed to load: " + failed.join(", "));
  await page.pdf({ path: path.join(root, "out", name + ".pdf"), width: "60in", height: "40in", printBackground: true,
                   preferCSSPageSize: true });
  await page.screenshot({ path: path.join(root, "out", name + ".png"), fullPage: false });
  await browser.close();
  console.log("wrote", name + ".pdf and", name + ".png");
})();
