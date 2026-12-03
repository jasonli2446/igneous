"""Where the school's classes and classmates go on the hero map: a seeded annealing search that keeps lines short and
crossings few, with every class still joined to its university (the placement lines).

`layout(...)` takes the fixed points (you, people placed elsewhere, the chapters they also link to), the classes with
their square sizes, the person -> class links, and returns positions for the university, the classes and the
classmates. Deterministic for a given seed."""
import math
import random

import numpy as np


def _cross_count(segs: np.ndarray, share: np.ndarray) -> int:
    """Proper crossings among segments (n x 4: x0 y0 x1 y1); pairs that share an endpoint (share[i, j]) are skipped."""
    p, r = segs[:, :2], segs[:, 2:] - segs[:, :2]
    qp = p[None, :, :] - p[:, None, :]                          # q_j - p_i
    rxs = r[:, None, 0] * r[None, :, 1] - r[:, None, 1] * r[None, :, 0]
    with np.errstate(divide="ignore", invalid="ignore"):
        t = (qp[..., 0] * r[None, :, 1] - qp[..., 1] * r[None, :, 0]) / rxs
        u = (qp[..., 0] * r[:, None, 1] - qp[..., 1] * r[:, None, 0]) / rxs
    hit = (np.abs(rxs) > 1e-9) & (t > 0.02) & (t < 0.98) & (u > 0.02) & (u < 0.98) & ~share
    return int(np.triu(hit, 1).sum())


def _point_seg_dist(pts: np.ndarray, segs: np.ndarray) -> np.ndarray:
    """Distance from each point (m x 2) to each segment (n x 4): m x n."""
    a, b = segs[None, :, :2], segs[None, :, 2:]
    ab = b - a
    ap = pts[:, None, :] - a
    t = np.clip((ap * ab).sum(-1) / np.maximum((ab * ab).sum(-1), 1e-9), 0, 1)
    proj = a + t[..., None] * ab
    return np.linalg.norm(pts[:, None, :] - proj, axis=-1)


def layout(fixed: dict, classes: dict, people: list, links: list, hub: str, hub_link: str, region, hub_box,
           start: dict, seed: int = 7, iters: int = 40000, step0: float = 140.0, temp0: float = 400.0,
           anchor: float = 0.0, boxes: dict | None = None):
    """fixed: {name: (x, y)}; classes: {name: side}; people: [names to place]; links: [(a, b)] among any names;
    hub: the university (placed in hub_box); hub_link: the fixed node the hub is joined to (you);
    region: (x0, y0, x1, y1) for classes and classmates; start: initial positions."""
    rng = random.Random(seed)
    movable = [hub] + list(classes) + list(people)
    idx = {n: i for i, n in enumerate(movable)}
    pos = np.array([start[n] for n in movable], dtype=float)
    fixed_names = list(fixed)
    fpos = np.array([fixed[n] for n in fixed_names], dtype=float) if fixed_names else np.zeros((0, 2))
    allnames = movable + fixed_names
    edges = [(hub, c) for c in classes] + [(hub_link, hub)] + list(links)
    ei = np.array([[allnames.index(a), allnames.index(b)] for a, b in edges])
    share = (ei[:, None, 0] == ei[None, :, 0]) | (ei[:, None, 0] == ei[None, :, 1]) | \
            (ei[:, None, 1] == ei[None, :, 0]) | (ei[:, None, 1] == ei[None, :, 1])
    kind = {hub: "hub", **{c: "class" for c in classes}, **{p: "person" for p in people}}
    radius = np.array([28.0 if kind[n] == "hub" else classes[n] / 2 if kind[n] == "class" else 11.0 for n in movable])
    w_len = np.array([0.35] * len(classes) + [0.0] + [1.0] * len(links))   # hub spokes count less than people lines
    need = np.zeros((len(movable), len(movable)))
    for i, a in enumerate(movable):
        for j, b in enumerate(movable):
            if i < j:
                ka, kb = kind[a], kind[b]
                if ka == kb == "class":
                    need[i, j] = radius[i] + radius[j] + 105.0       # room for two class labels
                elif "person" in (ka, kb):
                    need[i, j] = radius[i] + radius[j] + (34.0 if ka != kb else 26.0)
                else:
                    need[i, j] = radius[i] + radius[j] + 90.0
    mask = np.ones((len(movable), len(ei)), dtype=bool)                 # node k is not an end of edge j
    for j, (a, b) in enumerate(ei):
        if a < len(movable):
            mask[a, j] = False
        if b < len(movable):
            mask[b, j] = False
    boxes = np.array([hub_box if n == hub else (boxes or {}).get(n, region) for n in movable], dtype=float)
    home = pos.copy()

    def energy(P):
        allp = np.vstack([P, fpos])
        segs = np.hstack([allp[ei[:, 0]], allp[ei[:, 1]]])
        e = 900.0 * _cross_count(segs, share)
        lens = np.linalg.norm(segs[:, 2:] - segs[:, :2], axis=1)
        e += float((lens * w_len).sum())
        d = np.linalg.norm(P[:, None, :] - P[None, :, :], axis=-1)
        short = np.triu(np.clip(need - d, 0, None), 1)
        e += 8.0 * float((short ** 2).sum())
        dist = _point_seg_dist(P, segs)
        clear = np.clip(radius[:, None] + 16.0 - dist, 0, None) * mask
        e += 6.0 * float((clear ** 2).sum())
        lo = np.clip(boxes[:, :2] + radius[:, None] - P, 0, None)
        hi = np.clip(P - boxes[:, 2:] + radius[:, None], 0, None)
        e += 50.0 * float((lo ** 2).sum() + (hi ** 2).sum())
        e += anchor * float(((P - home) ** 2).sum())          # stay near the designed place
        return e

    cur = energy(pos)
    best, best_e = pos.copy(), cur
    for k in range(iters):
        temp = temp0 * (1 - k / iters) ** 2 + 1.0
        step = step0 * (1 - k / iters) + 4.0
        i = rng.randrange(len(movable))
        old = pos[i].copy()
        pos[i] += (rng.gauss(0, step), rng.gauss(0, step))
        e = energy(pos)
        if e <= cur or rng.random() < math.exp((cur - e) / temp):
            cur = e
            if e < best_e:
                best, best_e = pos.copy(), e
        else:
            pos[i] = old
    allp = np.vstack([best, fpos])
    segs = np.hstack([allp[ei[:, 0]], allp[ei[:, 1]]])
    return {n: (float(best[i, 0]), float(best[i, 1])) for n, i in idx.items()}, _cross_count(segs, share), best_e
