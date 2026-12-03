// What a frame of the explorer's largest view costs to draw, part by part (a diagnostic, not a measurement the README
// rests on): open the centre, open every node of its opening view, then time a frame's draw as the explorer draws
// it, with the links' moving particles off, with the links hidden too, and with the labels hidden too.
//   node drawparts.mjs <web url> <seed>
import { createRequire } from "node:module";

const require = createRequire(new URL("../../../../web/package.json", import.meta.url));
const { chromium } = require("playwright");
const [, , WEB, SEED] = process.argv;
const browser = await chromium.launch();
const page = await (await browser.newContext({ viewport: { width: 1440, height: 900 } })).newPage();
await page.goto(`${WEB}/?seed=${SEED}`);
await page.waitForFunction(() => window.__fg && window.__fg.graphData().nodes.length > 1, null, { timeout: 120000 });
const still = () => page.evaluate(() => new Promise((resolve) => {
  const g = window.__fg;
  let last = null, quiet = 0;
  const t0 = performance.now();
  const tick = (now) => {
    let sig = 0;
    for (const n of g.graphData().nodes) sig += (n.x ?? 0) + 2 * (n.y ?? 0) + 3 * (n.z ?? 0);
    quiet = last !== null && Math.abs(sig - last) < 1e-6 ? quiet + 1 : 0;
    last = sig;
    if (quiet >= 20 || now - t0 > 60000) return resolve();
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}));
await still();
const ids = await page.evaluate(() => window.__fg.graphData().nodes.filter((n) => n.expandable).map((n) => n.id));
for (const id of ids) {
  const before = await page.evaluate(() => window.__fg.graphData().links.length);
  await page.evaluate((id) => {
    const g = window.__fg;
    g.onNodeClick()(g.graphData().nodes.find((x) => x.id === id));
  }, id);
  await page.waitForFunction((b) => window.__fg.graphData().links.length !== b, before, { timeout: 15000 }).catch(() => {});
  await still();
}
await page.keyboard.press("Escape");
await page.evaluate(() => window.__fg.zoomToFit(0, 40));
await still();
const draw = () => page.evaluate(() => new Promise((resolve) => {
  const r = window.__fg.renderer(), gl = r.getContext(), render = r.render, px = new Uint8Array(4), took = [];
  r.render = function (...a) {
    const t = performance.now();
    render.apply(this, a);
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px);
    took.push(performance.now() - t);
  };
  setTimeout(() => {
    r.render = render;
    took.sort((a, b) => a - b);
    resolve({ frames: took.length, draw_ms_p50: Math.round(took[took.length >> 1] * 10) / 10 });
  }, 4000);
}));
const counts = await page.evaluate(() => {
  const g = window.__fg, d = g.graphData();
  const particles = d.links.reduce((sum, l) => sum + (Number(g.linkDirectionalParticles()(l)) || 0), 0);
  return { nodes: d.nodes.length, links: d.links.length, particles };
});
const out = { ...counts, as_drawn: await draw() };
await page.evaluate(() => window.__fg.linkDirectionalParticles(0));
out.no_particles = await draw();
await page.evaluate(() => window.__fg.linkVisibility(false));
out.no_particles_no_links = await draw();
await page.evaluate(() => window.__fg.scene().traverse((o) => { if (o.userData?.label) o.visible = false; }));
out.spheres_only = await draw();
console.log(JSON.stringify(out));
await browser.close();
