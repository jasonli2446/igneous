// The explorer's frame rate and expansion latency, measured in a browser.
//
//   make api, make web (the development server: it gives browser checks the graph, window.__fg), then from api/:
//   node eval/explorer_eval.mjs --web http://localhost:3000 [--seed NODE_ID] [--runs 3] [--database NAME] [--out FILE]
//
// Each run opens the centre's view (you, or --seed) in a new headless Chromium page, 1440x900, counts frames for 5 s
// at rest and 5 s while the camera turns about the view, as dragging it does, and times how long a frame takes to draw
// (frames are shown at the 60 Hz refresh, so a rate alone jumps between 60 and 30). Then it clicks every node of the
// opening view, in the order the API lists them (a fixed list), each at its place on the screen, and times each click
// from the press to the first frame that draws what it revealed; it waits for the layout to settle before the next.
// With every node of the opening view expanded, the view is the largest the list reaches, and its frames are counted
// the same way. A node another hides is clicked through the graph's click handler instead (`via`), and a click that
// opened another node is counted (`misses`).
//
// Headless Chromium has no GPU here: WebGL runs on the CPU (SwiftShader), so the frame rate is a floor for a machine
// that draws on a GPU, and it falls as other work loads the CPU. Each run starts once the 1-minute load average is
// under --max-load (1.5), and records it before and after. Writes results/<date>-explorer.json unless --out, with the
// commit of this checkout and the database the API reads, as --database names it.
import { execSync } from "node:child_process";
import fs from "node:fs";
import { createRequire } from "node:module";
import os from "node:os";
import { parseArgs } from "node:util";

const require = createRequire(new URL("../../web/package.json", import.meta.url));
const { chromium } = require("playwright");
const { values: opt } = parseArgs({ options: {
  web: { type: "string", default: "http://localhost:3000" }, seed: { type: "string", default: "" },
  runs: { type: "string", default: "3" }, out: { type: "string", default: "" }, database: { type: "string", default: "" },
  "max-load": { type: "string", default: "1.5" } } });
const OUT = opt.out || new URL(`results/${new Date().toISOString().slice(0, 10)}-explorer.json`, import.meta.url);
const VIEWPORT = { width: 1440, height: 900 };
const load = () => os.loadavg().map((x) => Math.round(x * 100) / 100);
const git = (args) => {
  try {
    return execSync(`git ${args}`, { cwd: new URL(".", import.meta.url), encoding: "utf8" }).trim();
  } catch {
    return null;
  }
};

// In the page before the app: when each /graph/expand was asked and answered, what it held, and each press.
function instrument() {
  window.__m = { expands: [], downs: [] };
  const fetch0 = window.fetch.bind(window);
  window.fetch = async (input, init) => {
    const url = String(input instanceof Request ? input.url : input);
    if (!url.includes("/graph/expand")) return fetch0(input, init);
    const rec = { node: Number(new URL(url).searchParams.get("node")), start: performance.now() };
    window.__m.expands.push(rec);
    const res = await fetch0(input, init);
    const body = await res.clone().json().catch(() => null);
    Object.assign(rec, { end: performance.now(), status: res.status, nodes: body?.nodes?.length ?? null,
                         edges: body?.edges?.length ?? null });
    return res;
  };
  window.addEventListener("pointerdown", () => window.__m.downs.push(performance.now()), true);
}

// Until no node moves and the camera holds still for 30 frames (or `timeout` ms): the frames and the time it took.
const settle = (page, timeout = 30000) => page.evaluate((timeout) => new Promise((resolve) => {
  const g = window.__fg;
  const t0 = performance.now();
  let still = 0, frames = 0, last = null;
  const tick = (now) => {
    frames++;
    const p = g.camera().position;
    let sig = 1.1 * p.x + 2.3 * p.y + 3.7 * p.z;
    for (const n of g.graphData().nodes) sig += (n.x ?? 0) + 2 * (n.y ?? 0) + 3 * (n.z ?? 0);
    still = last !== null && Math.abs(sig - last) < 1e-6 ? still + 1 : 0;
    last = sig;
    if (still >= 30 || now - t0 > timeout) return resolve({ frames, ms: Math.round(now - t0), settled: still >= 30 });
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}), timeout);

// Frames over `ms`, at rest or while the camera turns about the view's centre.
const frameRate = (page, turn, ms = 5000) => page.evaluate(({ turn, ms }) => new Promise((resolve) => {
  const g = window.__fg;
  const cam = g.camera(), target = g.controls().target;
  const r = Math.hypot(cam.position.x - target.x, cam.position.z - target.z);
  let a = Math.atan2(cam.position.z - target.z, cam.position.x - target.x);
  const y = cam.position.y;
  const times = [];
  const tick = (now) => {
    times.push(now);
    if (turn) {
      a += (2 * Math.PI) / 600;
      cam.position.set(target.x + r * Math.cos(a), y, target.z + r * Math.sin(a));
      cam.lookAt(target);
    }
    if (now - times[0] >= ms) {
      const gaps = times.slice(1).map((t, i) => t - times[i]).sort((p, q) => p - q);
      const at = (q) => Math.round(gaps[Math.min(gaps.length - 1, Math.floor(q * gaps.length))] * 10) / 10;
      return resolve({ fps: Math.round(((times.length - 1) / ((now - times[0]) / 1000)) * 10) / 10,
                       frame_ms_p50: at(0.5), frame_ms_p95: at(0.95), frames: times.length - 1 });
    }
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}), { turn, ms });

// How long drawing one frame takes, at rest, over `ms`: each render until it is rasterized, which reading one of its
// pixels back waits for (WebGL's finish() doesn't wait in Chromium). Frames are shown at the screen's refresh, 60 Hz,
// so a frame that takes a little more than 16.7 ms shows at 30 fps and one a little less at 60: the time to draw one
// is the measure without that step.
const drawTime = (page, ms = 3000) => page.evaluate((ms) => new Promise((resolve) => {
  const renderer = window.__fg.renderer();
  const gl = renderer.getContext();
  const render = renderer.render;
  const pixel = new Uint8Array(4);
  const took = [];
  renderer.render = function (...args) {
    const t = performance.now();
    render.apply(this, args);
    gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
    took.push(performance.now() - t);
  };
  setTimeout(() => {
    renderer.render = render;
    took.sort((a, b) => a - b);
    const at = (q) => Math.round(took[Math.min(took.length - 1, Math.floor(q * took.length))] * 10) / 10;
    resolve({ draws: took.length, draw_ms_p50: at(0.5), draw_ms_p95: at(0.95) });
  }, ms);
}), ms);

const counts = (page) => page.evaluate(() => {
  const d = window.__fg.graphData();
  return { nodes: d.nodes.length, links: d.links.length };
});

async function frames(page) {
  return { ...(await counts(page)), rest: await frameRate(page, false), turning: await frameRate(page, true),
           draw: await drawTime(page) };
}

// Where a node is on the page, and whether a press there reaches the canvas.
const spot = (page, id) => page.evaluate((id) => {
  const g = window.__fg;
  const n = g.graphData().nodes.find((x) => x.id === id);
  if (!n) return null;
  const c = g.graph2ScreenCoords(n.x, n.y, n.z);
  const rect = g.renderer().domElement.getBoundingClientRect();
  const x = rect.left + c.x, y = rect.top + c.y;
  const inside = x > rect.left + 4 && x < rect.right - 4 && y > rect.top + 4 && y < rect.bottom - 4;
  return { x, y, reachable: inside && document.elementFromPoint(x, y) === g.renderer().domElement,
           name: n.name, type: n.type };
}, id);

async function click(page, id) {
  await page.keyboard.press("Escape"); // the panel closed, so the whole canvas is clear
  await settle(page, 10000);
  let pt = await spot(page, id);
  if (pt && !pt.reachable) { // out of view: zoom out to everything, as you would
    await page.evaluate(() => window.__fg.zoomToFit(0, 40));
    await settle(page, 10000);
    pt = await spot(page, id);
  }
  if (!pt) return { id, missing: true, ms: null, api_ms: null, hit: false };
  const before = await counts(page);
  const pressed = await page.evaluate(() => window.__m.downs.length);
  let via = "click", hovered = null;
  if (pt.reachable) {
    // As you would: point at it, and press once its name shows beside the pointer. The graph finds what is under the
    // pointer on its frames, at most every 50 ms, and a press goes to what it last found there.
    await page.mouse.move(pt.x, pt.y);
    hovered = await page.waitForFunction((name) => [...document.querySelectorAll(".float-tooltip-kap")].some(
      (tip) => tip.style.display !== "none" && tip.querySelector(".g3-tip b")?.textContent === name),
    pt.name, { timeout: 5000 }).then(() => true, () => false);
  }
  if (hovered) {
    await page.mouse.down();
    await page.mouse.up();
  } else { // out of reach, or another node in front of it: the click handler itself, as a press on it would call
    via = "handler";
    await page.evaluate((id) => {
      const g = window.__fg;
      window.__m.downs.push(performance.now());
      g.onNodeClick()(g.graphData().nodes.find((x) => x.id === id));
    }, id);
  }
  const shown = await page.evaluate(({ id, before, pressed }) => new Promise((resolve) => {
    const g = window.__fg;
    const t0 = performance.now();
    const tick = (now) => {
      const d = g.graphData();
      const asked = window.__m.expands.filter((e) => e.start >= window.__m.downs[pressed] - 1);
      const mine = asked.find((e) => e.node === id);
      const done = (drawn) => resolve({ pressed: window.__m.downs[pressed], drawn, asked: asked.map((e) => e.node),
                                        mine });
      if (d.nodes.length !== before.nodes || d.links.length !== before.links) return done(now);
      if (mine?.end && !mine.nodes && !mine.edges) return done(mine.end); // nothing new to draw
      if (now - t0 > 30000) return done(null);
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }), { id, before, pressed });
  const layout = await settle(page);
  const after = await counts(page);
  const e = shown.mine;
  return {
    id, name: pt.name, type: pt.type, via, hovered, hit: Boolean(e), asked_for: shown.asked,
    ms: shown.drawn && shown.pressed ? Math.round(shown.drawn - shown.pressed) : null,
    api_ms: e?.end ? Math.round(e.end - e.start) : null, status: e?.status ?? null,
    new_nodes: after.nodes - before.nodes, new_links: after.links - before.links,
    layout_ms: layout.ms, layout_fps: Math.round((layout.frames / (layout.ms / 1000)) * 10) / 10,
  };
}

const pct = (xs, q) => {
  const s = xs.filter((x) => x !== null && x !== undefined).sort((a, b) => a - b);
  return s.length ? s[Math.min(s.length - 1, Math.round(q * (s.length - 1)))] : null;
};
const median = (xs) => pct(xs, 0.5);

const browser = await chromium.launch();
const report = { date: new Date().toISOString().slice(0, 10), commit: git("rev-parse HEAD"),
                 uncommitted_changes: Boolean(git("status --porcelain")), database: opt.database || null,
                 web: opt.web, seed: opt.seed || null,
                 viewport: VIEWPORT, browser: `Chromium ${browser.version()} headless`, cpus: os.cpus().length,
                 runs: [] };
for (let run = 1; run <= Number(opt.runs); run++) {
  const waitFrom = Date.now();
  while (load()[0] >= Number(opt["max-load"]) && Date.now() - waitFrom < 15 * 60000) {
    await new Promise((r) => setTimeout(r, 15000));
  }
  const before = load();
  const context = await browser.newContext({ viewport: VIEWPORT, deviceScaleFactor: 1 });
  await context.addInitScript(instrument);
  const page = await context.newPage();
  const problems = [];
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/GL Driver Message/.test(m.text())) problems.push(m.text()); });
  const t0 = Date.now();
  await page.goto(opt.seed ? `${opt.web}/?seed=${opt.seed}` : `${opt.web}/`, { waitUntil: "domcontentloaded" });
  await page.waitForFunction(() => window.__fg && window.__fg.graphData().nodes.length > 1, null, { timeout: 120000 });
  const firstView = Date.now() - t0;
  await settle(page);
  await page.waitForTimeout(1500); // the opening view frames itself once more when it is still
  await settle(page);
  const renderer = await page.evaluate(() => {
    const gl = document.createElement("canvas").getContext("webgl");
    const info = gl?.getExtension("WEBGL_debug_renderer_info");
    return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl?.getParameter(gl.RENDERER) ?? null;
  });
  const opening = await frames(page);
  const list = await page.evaluate(() => window.__fg.graphData().nodes.filter((n) => n.expandable).map((n) => n.id));
  const clicks = [];
  for (const id of list) clicks.push(await click(page, id));
  await page.keyboard.press("Escape");
  await page.evaluate(() => window.__fg.zoomToFit(0, 40));
  await settle(page);
  const largest = await frames(page);
  const ms = clicks.map((c) => c.ms);
  const result = {
    run, load_before: before, load_after: load(), waited_s: Math.round((t0 - waitFrom) / 1000),
    load_settled: before[0] < Number(opt["max-load"]), renderer, first_view_ms: firstView, opening, largest,
    expansion_ms: { clicks: clicks.length, timed: ms.filter((x) => x !== null).length, p50: median(ms),
                    p95: pct(ms, 0.95), max: pct(ms, 1) },
    api_ms: { p50: median(clicks.map((c) => c.api_ms)), p95: pct(clicks.map((c) => c.api_ms), 0.95) },
    misses: clicks.filter((c) => !c.hit).length, via_handler: clicks.filter((c) => c.via === "handler").length,
    clicks, problems,
  };
  report.runs.push(result);
  console.log(JSON.stringify({ run, load_before: before, load_after: result.load_after, renderer,
    opening: { nodes: opening.nodes, links: opening.links, rest: opening.rest.fps, turning: opening.turning.fps,
               draw_ms: opening.draw.draw_ms_p50 },
    largest: { nodes: largest.nodes, links: largest.links, rest: largest.rest.fps, turning: largest.turning.fps,
               draw_ms: largest.draw.draw_ms_p50, draw_ms_p95: largest.draw.draw_ms_p95 },
    expansion_ms: result.expansion_ms, api_ms: result.api_ms, misses: result.misses, via_handler: result.via_handler,
    problems: problems.length }));
  await context.close();
}
await browser.close();
const runs = report.runs;
report.median = {
  opening_nodes: median(runs.map((r) => r.opening.nodes)), largest_nodes: median(runs.map((r) => r.largest.nodes)),
  largest_links: median(runs.map((r) => r.largest.links)),
  opening_fps_rest: median(runs.map((r) => r.opening.rest.fps)),
  opening_fps_turning: median(runs.map((r) => r.opening.turning.fps)),
  largest_fps_rest: median(runs.map((r) => r.largest.rest.fps)),
  largest_fps_turning: median(runs.map((r) => r.largest.turning.fps)),
  largest_turning_frame_ms_p95: median(runs.map((r) => r.largest.turning.frame_ms_p95)),
  opening_draw_ms_p50: median(runs.map((r) => r.opening.draw.draw_ms_p50)),
  largest_draw_ms_p50: median(runs.map((r) => r.largest.draw.draw_ms_p50)),
  largest_draw_ms_p95: median(runs.map((r) => r.largest.draw.draw_ms_p95)),
  expansion_ms_p50: median(runs.map((r) => r.expansion_ms.p50)),
  expansion_ms_p95: median(runs.map((r) => r.expansion_ms.p95)),
  api_ms_p95: median(runs.map((r) => r.api_ms.p95)),
  layout_fps: median(runs.flatMap((r) => r.clicks.map((c) => c.layout_fps))),
};
fs.writeFileSync(OUT, JSON.stringify(report, null, 2) + "\n");
console.log(JSON.stringify({ median: report.median }));
console.log(`-> ${OUT instanceof URL ? OUT.pathname : OUT}`);
