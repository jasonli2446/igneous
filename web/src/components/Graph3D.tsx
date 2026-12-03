"use client";

import ForceGraph3D, { type ForceGraph3DInstance } from "3d-force-graph";
import { useEffect, useEffectEvent, useMemo, useRef, useState } from "react";
import {
  DoubleSide, Fog, Group, Mesh, MeshBasicMaterial, type Object3D, type PerspectiveCamera, RingGeometry, Vector3,
} from "three";
import SpriteText from "three-spritetext";
import { useTheme } from "@/components/ThemeToggle";
import type { GEdge, GNode, Subgraph } from "@/lib/api";
import { labelTexts, sectionHue, sectionOf, themeColors, type ThemeColors } from "@/lib/graph-style";

type N = GNode & { val: number; seed: boolean; x?: number; y?: number; z?: number; __threeObj?: Object3D };
type L = { source: number | N; target: number | N; type: string; weight: number; spoke: boolean };
type Point = { x: number; y: number; z: number };
type Graph = ForceGraph3DInstance<N, L>;

/** One renderer and what belongs to it. A new one is made whenever the component mounts or its page is shown again. */
type Scene = {
  g: Graph;
  seed: number | null; // the centre whose layout is on screen
  framed: boolean; // the camera has framed this centre's layout once; after that it is yours
  flownTo: number | null; // the selection the camera last flew to
  focus: number[] | null; // the selection and what it lights up, which the camera frames once they settle
  moved: boolean; // you turned or zoomed the camera since the last selection: the camera is yours
  fresh: Map<number, number>; // nodes that just appeared, with when: they get a brief halo
  later: (ms: number, run: () => void) => void; // a timer that is cleared with the renderer or a new centre
  cancelTimers: () => void;
};

/** Where things were when the page was hidden, so showing it again redraws the same picture. */
type Snapshot = {
  seed: number; nodes: Map<number, Point>; camera: Point; target: Point; fog: { near: number; far: number } | null;
  flownTo: number | null;
};

/** How much of the canvas the page covers, in px from each edge: what a framing keeps the graph clear of. */
type Clear = { top: number; right: number; bottom: number; left: number };

const REL = 3; // node radius = cbrt(val) * REL
const HALO_MS = 2400;
const GAP = 1.5; // world units between a sphere and its label
const PAD = 3; // px kept free around a label
// What the Explorer draws over the canvas: the top row (whose graph, search) and the hint along the bottom; on a wide
// screen the details panel covers PANEL px on the right while it is open.
const TOP_ROW = 60, HINT = 36, EDGE = 16, PANEL = 384, WIDE = 768;
// Where a label may sit around its node, best first: below, above, right, left. (dx, dy) points from the node to the
// label along the camera's right and up; (cx, cy) is the sprite's anchor (three.js Sprite.center).
const SIDES = [
  { dx: 0, dy: -1, cx: 0.5, cy: 1 }, { dx: 0, dy: 1, cx: 0.5, cy: 0 },
  { dx: 1, dy: 0, cx: 0, cy: 0.5 }, { dx: -1, dy: 0, cx: 1, cy: 0.5 },
] as const;

function clearance(width: number, panelOpen: boolean): Clear {
  return { top: TOP_ROW, bottom: HINT, left: EDGE, right: EDGE + (panelOpen && width >= WIDE ? PANEL : 0) };
}

type Props = {
  data: Subgraph;
  /** The centre: drawn largest. A new centre starts a fresh layout. */
  seed: number;
  selected: number | null;
  /** The details panel is open: on a wide screen it covers the canvas's right edge, which a framing keeps clear of. */
  panelOpen: boolean;
  onSelectAction: (id: number | null) => void;
  /** "open" reveals connections if hidden (never hides); "toggle" also hides them when shown. */
  onExpandAction: (id: number, mode?: "open" | "toggle") => void;
  onLinkAction: (a: GNode, b: GNode) => void;
};

export default function Graph3D({ data, seed, selected, panelOpen, onSelectAction, onExpandAction, onLinkAction }: Props) {
  const dark = useTheme();
  const host = useRef<HTMLDivElement>(null);
  const scene = useRef<Scene | null>(null);
  const snapshot = useRef<Snapshot | null>(null);
  const covered = useRef(panelOpen); // for framings that run outside a render (timers, the engine stopping)
  // Bumped when the newest halos have faded, so the labels redraw without them.
  const [haloTick, setHaloTick] = useState(0);
  // Each node's label: its whole name (on up to two lines, three for the centre and the selection), and what it is
  // when another node on screen has the same one.
  const texts = useMemo(() => ({ small: labelTexts(data.nodes, 2), big: labelTexts(data.nodes, 3) }), [data]);

  const nodeClicked = useEffectEvent((n: N) => {
    // Clicking opens a node: select it and reveal its connections. Coming back to it later (after clicking
    // elsewhere) keeps them; only clicking it again while it's the selected one hides them.
    const again = selected === n.id;
    onSelectAction(n.id);
    if (n.expandable) onExpandAction(n.id, again ? "toggle" : "open");
  });
  const linkClicked = useEffectEvent((l: L) => {
    if (typeof l.source === "object" && typeof l.target === "object") onLinkAction(l.source, l.target);
  });
  const backgroundClicked = useEffectEvent(() => onSelectAction(null));

  useEffect(() => { covered.current = panelOpen; }, [panelOpen]);

  // The renderer: made once per mount, and released with its WebGL context when the component unmounts or Next hides
  // the page (both run this cleanup). Browsers allow only a few live contexts, so dispose() alone is not enough.
  useEffect(() => {
    const el = host.current!;
    const g = new ForceGraph3D(el, { controlType: "orbit" }) as unknown as Graph;
    const timers = new Set<number>();
    const s: Scene = {
      g, seed: null, framed: false, flownTo: null, focus: null, moved: false, fresh: new Map(),
      later: (ms, run) => {
        const t = window.setTimeout(() => { timers.delete(t); run(); }, ms);
        timers.add(t);
      },
      cancelTimers: () => {
        timers.forEach((t) => window.clearTimeout(t));
        timers.clear();
      },
    };
    const clear = () => clearance(el.clientWidth, covered.current);
    // Development only: lets browser checks find a node's screen position (graph2ScreenCoords) and click it.
    if (process.env.NODE_ENV === "development") (window as unknown as { __fg?: Graph }).__fg = g;
    g.width(el.clientWidth).height(el.clientHeight)
      .showNavInfo(false)
      .nodeId("id")
      .nodeVal("val")
      .nodeRelSize(REL)
      .nodeResolution(16)
      .linkOpacity(0.35)
      .linkCurvature(0.08)
      .linkDirectionalParticleWidth(1.4)
      .enableNodeDrag(false) // a click is only a click: dragging pinned and nudged nodes
      // Every node may carry its name beside it (placeLabels gives each label its room); one without room names
      // itself on hover.
      .nodeThreeObjectExtend(true)
      .nodeLabel((n) => `<div class="g3-tip"><b>${escapeHtml(n.name)}</b><span>${describe(n)}</span></div>`)
      .linkLabel((l) => `<div class="g3-tip"><span>${linkReason(l)}</span><em>Click to see why</em></div>`)
      .onNodeClick((n) => nodeClicked(n))
      .onLinkClick((l) => linkClicked(l))
      .onBackgroundClick(() => backgroundClicked())
      .onNodeHover((n) => { el.style.cursor = n ? "pointer" : ""; })
      .onLinkHover((l) => { el.style.cursor = l ? "pointer" : ""; })
      .d3AlphaDecay(0.03) // settle sooner, so the framing below frames where nodes actually end up
      .d3VelocityDecay(0.35)
      .onEngineStop(() => {
        // Frame the whole graph once the layout settles (only the first time for a centre, so it doesn't fight you),
        // and fit the fog to the graph's real size: nodes far behind fade, the near side stays crisp. Once a node you
        // opened has its connections in place, frame it with them, unless you have moved the camera since.
        if (s.framed) {
          if (s.focus && !s.moved) frameAll(g, 700, clear(), false, s.focus);
          return;
        }
        s.framed = true;
        const radius = Math.max(60, ...g.graphData().nodes.map((n) => Math.hypot(n.x ?? 0, n.y ?? 0, n.z ?? 0)));
        const dist = frameAll(g, 700, clear(), true);
        // The layout keeps drifting a little after the engine "stops"; re-frame once it's truly still.
        s.later(900, () => frameAll(g, 600, clear()));
        // Fog only on the far side of the graph, measured from the camera's fit distance so it never washes out
        // the front: the back half recedes, which is what makes it read as depth.
        const fog = g.scene().fog as Fog | null;
        if (fog) { fog.near = dist + radius * 0.8; fog.far = dist + radius * 4; }
      });
    // Spread groups apart; let strongly linked people sit close, but never inside each other.
    g.d3Force("charge")?.strength?.(-45);
    g.d3Force("link")?.distance?.((l: L) => Math.max(apart(l),
      l.spoke ? 60 : l.type === "PART_OF" ? 18 : 26 / Math.sqrt(l.weight || 1)));
    const resize = new ResizeObserver(() => g.width(el.clientWidth).height(el.clientHeight));
    resize.observe(el);
    // Turning or zooming (the orbit controls start moving) makes the camera yours until the next selection.
    const controls = g.controls() as { addEventListener(t: "start", f: () => void): void;
      removeEventListener(t: "start", f: () => void): void };
    const yours = () => { s.moved = true; };
    controls.addEventListener("start", yours);
    // The labels take their places again whenever the picture changed: the camera turned or zoomed, the layout moved,
    // the canvas changed size, or the nodes were drawn anew (a new selection, theme or halo makes new objects).
    let frame = 0;
    let drawn = "";
    const place = () => {
      frame = window.requestAnimationFrame(place);
      const nodes = g.graphData().nodes;
      let at = 0, objects = 0;
      for (const n of nodes) {
        at += (n.x ?? 0) + 2 * (n.y ?? 0) + 3 * (n.z ?? 0);
        objects += n.__threeObj?.id ?? 0;
      }
      const now = `${g.camera().matrixWorld.elements.join()}|${at}|${objects}|${el.clientWidth}x${el.clientHeight}|${covered.current}`;
      if (now === drawn) return;
      drawn = now;
      placeLabels(g, clear());
    };
    frame = window.requestAnimationFrame(place);
    scene.current = s;

    return () => {
      window.cancelAnimationFrame(frame);
      // Only a picture that has settled is worth keeping (React's development remount comes before any layout), and
      // only nodes the layout has placed.
      if (s.seed !== null && s.framed) {
        const fog = g.scene().fog as Fog | null;
        const placed = g.graphData().nodes.filter((n) => n.x !== undefined && n.y !== undefined && n.z !== undefined);
        snapshot.current = {
          seed: s.seed,
          nodes: new Map(placed.map((n) => [n.id, { x: n.x!, y: n.y!, z: n.z! }])),
          camera: { ...g.camera().position },
          target: { ...(g.controls() as { target: Point }).target },
          fog: fog ? { near: fog.near, far: fog.far } : null,
          flownTo: s.flownTo,
        };
      } else {
        snapshot.current = null;
      }
      resize.disconnect();
      controls.removeEventListener("start", yours);
      s.cancelTimers();
      const renderer = g.renderer();
      g._destructor();
      renderer.forceContextLoss();
      el.replaceChildren();
      scene.current = null;
      const w = window as unknown as { __fg?: Graph };
      if (w.__fg === g) delete w.__fg;
    };
  }, []);

  // Theme: the background and the fog's color.
  useEffect(() => {
    const g = scene.current?.g;
    if (!g) return;
    const { bg } = themeColors();
    g.backgroundColor(bg);
    const prev = g.scene().fog as Fog | null;
    // No visible fog (near/far huge) until the layout settles and onEngineStop sizes it.
    g.scene().fog = new Fog(bg, prev?.near ?? 1e5, prev?.far ?? 2e5);
  }, [dark]);

  // Data: keep the positions of nodes already shown, so expanding grows the graph instead of reshuffling it. A new
  // centre is a new picture, laid out and framed from scratch.
  useEffect(() => {
    const s = scene.current;
    if (!s) return;
    const g = s.g;
    const restore = snapshot.current?.seed === seed ? snapshot.current : null;
    snapshot.current = null;
    const sameCentre = s.seed === seed;
    if (!sameCentre) {
      s.seed = seed;
      s.framed = false;
      s.fresh.clear();
      s.cancelTimers(); // framing and halos meant for the previous centre
    }
    const old = new Map(sameCentre ? g.graphData().nodes.map((n) => [n.id, n]) : []);
    const now = performance.now();
    const nodes: N[] = data.nodes.map((n) => {
      const node: N = {
        ...n, seed: n.id === seed,
        // Biggest = strongest relationship to the centre.
        val: n.id === seed ? 14 : 1.2 + 10 * n.strength ** 1.6,
      };
      const prev = old.get(n.id);
      if (prev) return Object.assign(prev, node);
      const at = restore?.nodes.get(n.id);
      if (old.size) s.fresh.set(n.id, now);
      return at ? { ...node, ...at } : node;
    });
    for (const [id, born] of s.fresh) if (now - born >= HALO_MS) s.fresh.delete(id);
    if (s.fresh.size) s.later(HALO_MS + 50, () => setHaloTick((t) => t + 1));

    const ids = new Set(nodes.map((n) => n.id));
    const links: L[] = data.edges.filter((e) => ids.has(e.src) && ids.has(e.dst)).map((e: GEdge) => ({
      source: e.src, target: e.dst, type: e.type, weight: e.weight, spoke: e.src === seed || e.dst === seed,
    }));
    // Shown again with nothing new: every node goes back where it was and the layout stays still.
    const still = restore !== null && nodes.every((n) => restore.nodes.has(n.id));
    g.cooldownTicks(still ? 0 : 250).graphData({ nodes, links });

    if (restore) {
      g.cameraPosition(restore.camera, restore.target);
      if (restore.fog) {
        const fog = g.scene().fog as Fog | null;
        if (fog) { fog.near = restore.fog.near; fog.far = restore.fog.far; }
      }
      s.framed = true;
      s.flownTo = restore.flownTo; // the camera already shows the selection it flew to before
    } else if (!s.framed) {
      // Frame early (the layout is mostly in place within a second), then again when it fully settles.
      s.later(1200, () => {
        if (!s.framed) frameAll(g, 500, clearance(g.renderer().domElement.clientWidth, covered.current), true);
      });
    }
  }, [data, seed]);

  // The one place labels and highlights are drawn. Selection lights up what the click is about: the node (ringed,
  // full name), everything it connects to (full color), the lines between them (accent, thicker, moving), and the
  // chain of nodes back to the centre when it isn't directly connected. The rest dims but stays visible so you keep
  // your bearings. Every node gets its label, ranked for the room there is (placeLabels): the centre, the selection,
  // what it lights up, then the bigger nodes. Runs again when the data, the selection, the theme or a fading halo
  // changes.
  useEffect(() => {
    const s = scene.current;
    if (!s) return;
    const g = s.g;
    const colors = themeColors();
    const { nodes, links } = g.graphData();
    const centre = nodes.find((n) => n.seed)?.id;
    const adj = new Map<number, number[]>();
    for (const l of links) {
      const a = endId(l.source), b = endId(l.target);
      if (a === undefined || b === undefined) continue;
      adj.set(a, [...(adj.get(a) ?? []), b]);
      adj.set(b, [...(adj.get(b) ?? []), a]);
    }
    const near = new Set<number>(selected === null ? [] : [selected, ...(adj.get(selected) ?? [])]);
    s.focus = selected === null ? null : [...near];
    const path = selected === null || centre === undefined ? [] : shortestPath(adj, selected, centre);
    const onPath = new Set(path);
    const pathEdge = new Set(path.slice(1).map((x, i) => edgeKey(path[i], x)));
    const lit = (id: number) => selected === null || near.has(id) || onPath.has(id);
    const isHot = (l: L) => {
      const a = endId(l.source), b = endId(l.target);
      return selected !== null && a !== undefined && b !== undefined
        && (a === selected || b === selected || pathEdge.has(edgeKey(a, b)));
    };
    const color = (n: N) => (n.seed ? colors.ink : sectionHue(sectionOf(n)) ?? colors.muted);
    const lineColor = (l: L) => (l.spoke ? colors.spoke : l.type === "PART_OF" ? colors.structure : colors.tie);
    const lineWidth = (l: L) => (l.spoke ? 0.2 : l.type === "PART_OF" ? 0.4 : Math.min(3, 0.6 + Math.log2(l.weight || 1) * 0.5));
    // Which labels place first: the centre, the selection, what it lights up, then the rest, bigger nodes first.
    const tier = (n: N) => (n.seed ? 0 : n.id === selected ? 1 : selected !== null && lit(n.id) ? 2 : 3);
    const order = [...nodes].sort((a, b) => tier(a) - tier(b) || b.val - a.val || a.id - b.id);
    const rank = new Map(order.map((n, i) => [n.id, i]));

    g.nodeThreeObject(labelFor(texts, rank, selected, lit, colors, s.fresh, color))
      .nodeOpacity(selected === null ? 0.95 : 0.92)
      .nodeColor((n: N) => (lit(n.id) ? color(n) : colors.line))
      .linkVisibility((l: L) => {
        const a = endId(l.source), b = endId(l.target);
        if (a === undefined || b === undefined) return false;
        return lit(a) && lit(b);
      })
      .linkColor((l: L) => (isHot(l) ? colors.accent : lineColor(l)))
      .linkWidth((l: L) => (isHot(l) ? 1.6 : lineWidth(l)))
      // A little movement along strong ties shows which connections carry the most traffic.
      .linkDirectionalParticles((l: L) => (isHot(l) ? 3 : !l.spoke && l.weight >= 5 ? 2 : 0))
      .linkDirectionalParticleSpeed((l: L) => (isHot(l) ? 0.008 : 0.004))
      .linkDirectionalParticleColor((l: L) => (isHot(l) ? colors.accent : colors.flow));
  }, [data, seed, selected, dark, haloTick, texts]);

  // Selecting a node (by click or from the panel) brings it into view, never closer than a comfortable distance.
  useEffect(() => {
    const s = scene.current;
    if (!s || selected === null || s.flownTo === selected) return;
    s.flownTo = selected;
    s.moved = false;
    const n = s.g.graphData().nodes.find((m) => m.id === selected);
    if (n) flyTo(s.g, n, clearance(s.g.renderer().domElement.clientWidth, covered.current));
  }, [selected]);

  return <div ref={host} className="absolute inset-0 cursor-grab active:cursor-grabbing" />;
}

/** Each node's group: its label (every node has one; placeLabels decides where it goes, and whether there is room),
 *  a ring on the selected node and a brief halo on nodes that just appeared. The centre's and the selection's labels
 *  are larger; a dimmed node's is muted. */
function labelFor(texts: { small: Map<number, string>; big: Map<number, string> }, rank: Map<number, number>,
  selected: number | null,
  lit: (id: number) => boolean, colors: ThemeColors, fresh: Map<number, number>, color: (n: N) => string) {
  const now = performance.now();
  return (n: N) => {
    const r = Math.cbrt(n.val) * REL;
    const group = new Group();
    const big = n.seed || n.id === selected;
    const t = new SpriteText((big ? texts.big : texts.small).get(n.id) ?? n.name, big ? 6 : 4,
      lit(n.id) ? colors.ink : colors.muted);
    t.fontFace = "ui-sans-serif, system-ui";
    // Drawn over the spheres: where it goes keeps it off any sphere in front of it (placeLabels), so no edge of one
    // ever cuts it.
    t.material.depthTest = false;
    t.renderOrder = 1;
    t.visible = false; // until placeLabels gives it a place
    t.userData = { label: true, rank: rank.get(n.id) ?? Infinity, r, big };
    group.add(t);
    if (n.id === selected) group.add(ring(r * 1.6, colors.accent, 0.9));
    const born = fresh.get(n.id);
    if (born !== undefined && now - born < HALO_MS) group.add(ring(r * 2.2, color(n), 0.35));
    return group;
  };
}

type Box = { x0: number; y0: number; x1: number; y1: number };

/** Give every label its place, most important first (`userData.rank`): beside its node, on a side where it covers no
 *  label already placed, isn't hidden behind a sphere in front of it and isn't cut by an edge of the part of the canvas
 *  the page leaves clear (`clear`: the top row, the open panel, the hint), the one that covers the least of the other
 *  spheres. A label with no such side waits, hidden, until zooming or turning makes room; the centre's and the
 *  selection's are always shown. A label keeps its side while that side is about as good, so labels don't hop as the
 *  layout moves. */
function placeLabels(g: Graph, clear: Clear) {
  const cam = g.camera() as PerspectiveCamera;
  const canvas = g.renderer().domElement;
  const W = canvas.clientWidth, H = canvas.clientHeight;
  if (!W || !H) return;
  cam.updateMatrixWorld();
  const right = new Vector3().setFromMatrixColumn(cam.matrixWorld, 0).normalize();
  const up = new Vector3().setFromMatrixColumn(cam.matrixWorld, 1).normalize();
  const ahead = cam.getWorldDirection(new Vector3());
  const tan = Math.tan((cam.fov * Math.PI) / 360);
  const p = new Vector3();
  const labels: { sprite: SpriteText; x: number; y: number; k: number; r: number; id: number; depth: number }[] = [];
  // Each sphere on screen, with how near its front is: a label behind that is hidden by it.
  const discs: { x: number; y: number; rad: number; id: number; front: number }[] = [];
  for (const n of g.graphData().nodes) {
    const sprite = labelOf(n.__threeObj);
    if (n.x === undefined || n.y === undefined || n.z === undefined) continue;
    p.set(n.x, n.y, n.z);
    const depth = p.clone().sub(cam.position).dot(ahead);
    if (depth <= cam.near) {
      if (sprite) sprite.visible = false;
      continue;
    }
    const k = H / 2 / (depth * tan); // px per world unit at the node's depth
    p.project(cam);
    const x = ((p.x + 1) / 2) * W, y = ((1 - p.y) / 2) * H;
    const r = Math.cbrt(n.val) * REL;
    discs.push({ x, y, rad: r * k, id: n.id, front: depth - r });
    if (sprite) labels.push({ sprite, x, y, k, r, id: n.id, depth });
  }
  labels.sort((a, b) => a.sprite.userData.rank - b.sprite.userData.rank);
  const placed: Box[] = [];
  for (const { sprite, x, y, k, r, id, depth } of labels) {
    const w = sprite.scale.x * k, h = sprite.scale.y * k, off = (r + GAP) * k;
    const boxes = SIDES.map((side) => {
      const ax = x + side.dx * off, ay = y - side.dy * off;
      const x0 = ax - side.cx * w, y0 = ay - (1 - side.cy) * h;
      return { x0, y0, x1: x0 + w, y1: y0 + h };
    });
    let best = -1, cost = Infinity;
    const area = w * h || 1;
    const open = { x0: clear.left, y0: clear.top, x1: W - clear.right, y1: H - clear.bottom };
    boxes.forEach((box, i) => {
      if (placed.some((b) => overlap(b, box, PAD) > 0)) return;
      const out = (area - overlap(box, open, 0)) / area; // off screen, or under the top row, the panel or the hint
      if (out > 0.05) return; // cut by an edge or the panel: better unshown
      let c = i * 0.05 - (sprite.userData.side === i ? 0.08 : 0) + 4 * out;
      for (const d of discs) {
        if (d.id === id) continue;
        const covered = overlap(box, { x0: d.x - d.rad, y0: d.y - d.rad, x1: d.x + d.rad, y1: d.y + d.rad }, 0) / area;
        if (d.front < depth && covered > 0.15) return; // a sphere in front of it hides it
        c += 2 * covered;
      }
      if (c < cost) { best = i; cost = c; }
    });
    if (best < 0) {
      if (!sprite.userData.big) {
        sprite.visible = false;
        continue;
      }
      best = 0;
    }
    const side = SIDES[best];
    sprite.center.set(side.cx, side.cy);
    sprite.position.copy(right).multiplyScalar(side.dx * (r + GAP)).addScaledVector(up, side.dy * (r + GAP));
    sprite.userData.side = best;
    sprite.visible = true;
    placed.push(boxes[best]);
  }
}

function labelOf(obj: Object3D | undefined): SpriteText | undefined {
  let found: SpriteText | undefined;
  obj?.traverse((o) => { if (!found && o.userData.label) found = o as SpriteText; });
  return found;
}

/** The area two boxes share, each grown by `pad` px. */
function overlap(a: Box, b: Box, pad: number): number {
  const w = Math.min(a.x1, b.x1) - Math.max(a.x0, b.x0) + 2 * pad;
  const h = Math.min(a.y1, b.y1) - Math.max(a.y0, b.y0) + 2 * pad;
  return w > 0 && h > 0 ? w * h : 0;
}

function ring(radius: number, color: string, opacity: number) {
  const m = new Mesh(new RingGeometry(radius, radius * 1.12, 48),
    new MeshBasicMaterial({ color, transparent: true, opacity, side: DoubleSide, depthWrite: false }));
  m.onBeforeRender = (_r, _s, camera) => m.quaternion.copy(camera.quaternion); // always face the viewer
  return m;
}

function edgeKey(a: number, b: number) {
  return a < b ? `${a}-${b}` : `${b}-${a}`;
}

/** Breadth-first: the chain of visible nodes linking `from` to `to` (empty if none or already adjacent). */
function shortestPath(adj: Map<number, number[]>, from: number, to: number): number[] {
  if (from === to) return [];
  const prev = new Map<number, number>([[from, from]]);
  const queue = [from];
  while (queue.length) {
    const x = queue.shift()!;
    if (x === to) break;
    for (const y of adj.get(x) ?? []) if (!prev.has(y)) { prev.set(y, x); queue.push(y); }
  }
  if (!prev.has(to)) return [];
  const out = [to];
  while (out[out.length - 1] !== from) out.push(prev.get(out[out.length - 1])!);
  return out.length > 2 ? out.reverse() : [];
}

/** How far apart a link holds its two ends at the least: their spheres' radii and a little air, so two people who
 *  write each other constantly sit close but never inside each other. */
function apart(l: L) {
  const radius = (e: number | N) => (typeof e === "object" ? Math.cbrt(e.val) * REL : REL * 2);
  return radius(l.source) + radius(l.target) + 4;
}

/** Frame every node (or `only` those) and its label in the part of the canvas the page leaves clear, from the camera's
 *  current direction: the nearest distance at which all of them fit, looking at the point that centres them in that
 *  part. Never closer than a comfortable distance, and with three nodes or fewer never closer than the user already
 *  is. Returns the distance. */
function frameAll(g: Graph, ms: number, clear: Clear, first = false, only: number[] | null = null): number {
  const nodes = g.graphData().nodes.filter((n) => n.x !== undefined && n.y !== undefined && n.z !== undefined
    && (only === null || only.includes(n.id)));
  if (!nodes.length) return 0;
  const cam = g.camera() as PerspectiveCamera;
  const canvas = g.renderer().domElement;
  const W = canvas.clientWidth || 1, H = canvas.clientHeight || 1;
  const c = new Vector3();
  for (const n of nodes) c.add(new Vector3(n.x, n.y, n.z));
  c.divideScalar(nodes.length);
  const toCam = cam.position.clone().sub(c);
  const u = toCam.length() > 1 ? toCam.clone().normalize() : new Vector3(0, 0, 1);
  const right = new Vector3().crossVectors(u.clone().negate(), cam.up);
  if (right.length() < 1e-6) right.set(1, 0, 0);
  right.normalize();
  const up = new Vector3().crossVectors(right, u.clone().negate()).normalize();
  const tanV = Math.tan((cam.fov * Math.PI) / 360), tanH = tanV * (W / H);
  // The clear part of the screen, in normalized coordinates (-1 left/bottom to 1 right/top).
  const xl = -1 + (2 * clear.left) / W, xr = 1 - (2 * clear.right) / W;
  const yb = -1 + (2 * clear.bottom) / H, yt = 1 - (2 * clear.top) / H;
  // Each node by its place across, up and towards the camera, with how far it and its label reach each way.
  const parts = nodes.map((n) => {
    const q = new Vector3(n.x, n.y, n.z).sub(c);
    const r = Math.cbrt(n.val) * REL;
    const label = labelOf(n.__threeObj);
    const lw = label ? label.scale.x : 0, lh = label ? label.scale.y : 0;
    return { x: q.dot(right), y: q.dot(up), z: q.dot(u), side: Math.max(r, lw / 2), top: r, low: r + GAP + lh };
  });
  // At distance d, the shifts across (sx) and up (sy) that keep every node in the clear part, as [lo, hi]; none fits
  // when lo > hi.
  const room = (d: number) => {
    let sxLo = -Infinity, sxHi = Infinity, syLo = -Infinity, syHi = Infinity;
    for (const p of parts) {
      const depth = d - p.z;
      sxLo = Math.max(sxLo, p.x + p.side - xr * tanH * depth);
      sxHi = Math.min(sxHi, p.x - p.side - xl * tanH * depth);
      syLo = Math.max(syLo, p.y + p.top - yt * tanV * depth);
      syHi = Math.min(syHi, p.y - p.low - yb * tanV * depth);
    }
    return { sxLo, sxHi, syLo, syHi, fits: sxLo <= sxHi && syLo <= syHi };
  };
  const floor = Math.max(nodes.length <= 3 ? 220 : 160, ...parts.map((p) => p.z + p.low + 10));
  let lo = floor, hi = floor;
  while (!room(hi).fits && hi < 1e6) hi *= 2;
  if (hi > floor) {
    lo = hi / 2;
    for (let i = 0; i < 30; i++) {
      const mid = (lo + hi) / 2;
      if (room(mid).fits) hi = mid; else lo = mid;
    }
  }
  const dist = Math.max(floor, hi);
  if (!first && nodes.length <= 3 && toCam.length() >= dist) return toCam.length(); // keep a zoom the user chose
  const fit = room(dist);
  const sx = Number.isFinite(fit.sxLo + fit.sxHi) ? (fit.sxLo + fit.sxHi) / 2 : 0;
  const sy = Number.isFinite(fit.syLo + fit.syHi) ? (fit.syLo + fit.syHi) / 2 : 0;
  const target = c.clone().addScaledVector(right, sx).addScaledVector(up, sy);
  const at = target.clone().addScaledVector(u, dist);
  g.cameraPosition({ x: at.x, y: at.y, z: at.z }, { x: target.x, y: target.y, z: target.z }, ms);
  return dist;
}

/** Re-centre the camera on a node, in the middle of the part of the canvas the page leaves clear, without ever ending
 *  inside it or right on top of it. It keeps the zoom the user chose (never pulling closer than they already are)
 *  but not nearer than the larger of 120, eight node radii, and the graph's own radius. With only a few nodes there
 *  is nothing to zoom into, so frame them all instead. */
function flyTo(g: Graph, n: N, clear: Clear) {
  const nodes = g.graphData().nodes;
  if (nodes.length <= 3) return void frameAll(g, 700, clear);
  const at = new Vector3(n.x ?? 0, n.y ?? 0, n.z ?? 0);
  const radius = Math.max(60, ...nodes.map((m) => Math.hypot(m.x ?? 0, m.y ?? 0, m.z ?? 0)));
  const floor = Math.max(120, Math.cbrt(n.val) * REL * 8, radius);
  const cam = g.camera() as PerspectiveCamera;
  const v = cam.position.clone().sub(at);
  const len = v.length();
  const dist = Math.max(floor, len);
  const u = len > 1 ? v.normalize() : new Vector3(0, 0, 1);
  // Look a little to the side so the node sits in the middle of what the panel and the overlays leave clear.
  const canvas = g.renderer().domElement;
  const k = (canvas.clientHeight || 1) / 2 / (dist * Math.tan((cam.fov * Math.PI) / 360)); // px per world unit there
  const right = new Vector3().crossVectors(u.clone().negate(), cam.up);
  if (right.length() < 1e-6) right.set(1, 0, 0);
  right.normalize();
  const up = new Vector3().crossVectors(right, u.clone().negate()).normalize();
  const target = at.clone()
    .addScaledVector(right, (clear.right - clear.left) / 2 / k)
    .addScaledVector(up, (clear.top - clear.bottom) / 2 / k);
  const pos = target.clone().addScaledVector(u, dist);
  g.cameraPosition({ x: pos.x, y: pos.y, z: pos.z }, { x: target.x, y: target.y, z: target.z }, 900);
}

// The force engine replaces link endpoints (numeric ids) with node objects only on its next tick. Code that reads
// links in between (selection, hover, a click mid-expansion) must accept either form, and must never touch .x on an
// endpoint that is still an id, which is the "reading 'x' of undefined" crash.
function endId(e: number | N | undefined): number | undefined {
  return typeof e === "object" && e !== null ? e.id : e;
}

function describe(n: N) {
  // The section (what the color means) leads, with a dot in that color.
  const section = sectionOf(n);
  const swatch = section
    ? `<i style="display:inline-block;width:7px;height:7px;border-radius:9px;margin-right:5px;background:${sectionHue(section)}"></i>${escapeHtml(section)}`
    : "";
  // Then what it is beyond that: the centre, a conversation as the API names it (a group chat, an email thread), an event.
  const detail = n.seed ? "the centre of this graph" : n.type === "Thread" ? escapeHtml(n.conversation ?? "conversation")
    : n.type === "Event" ? "event" : "";
  return [swatch, detail].filter(Boolean).join(" · ") || escapeHtml(n.type);
}

/** What a line means, naming both ends in full. Only a tie between people carries a count (the messages they share);
 *  the others' weights are drawing strengths, not counts. */
function linkReason(l: L) {
  if (typeof l.source !== "object" || typeof l.target !== "object") return "";
  const a = escapeHtml(l.source.name), b = escapeHtml(l.target.name);
  if (l.type === "PART_OF") return `${a} is part of ${b}`;
  if (l.type === "CORRESPONDS") return `${a} and ${b} · ${l.weight} shared message${l.weight === 1 ? "" : "s"}`;
  return `${a} and ${b}`;
}

function escapeHtml(s: string) {
  return s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]!);
}
