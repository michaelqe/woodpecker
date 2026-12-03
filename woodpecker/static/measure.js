// Tape measure maths for the viewer: clear gaps between parts and snapping to part corners,
// edges and faces. Pure functions (no DOM, no three.js) so node can run them too.
// The same numbers come out of woodpecker/measure.py (wp_measure).

const AXES = ["x", "y", "z"];
const WORDS = { x: "left to right", y: "front to back", z: "up" };

/** Empty space between two parts' bounding boxes along each axis (0 where they overlap). */
export function gapBetween(a, b) {
  const gap = {};
  for (let i = 0; i < 3; i++) {
    const g = Math.max(a.at[i], b.at[i]) - Math.min(a.max[i], b.max[i]);
    gap[AXES[i]] = g > 1e-6 ? Math.round(g * 10) / 10 : 0;
  }
  const apart = AXES.filter((k) => gap[k] > 0);
  const straight = Math.hypot(gap.x, gap.y, gap.z);
  return { gap, apart, straight, clear: apart.length === 1 ? gap[apart[0]] : straight };
}

/** The line to draw for that gap: across the one empty axis, in the middle of the overlap. */
export function gapSegment(a, b) {
  const { gap, apart } = gapBetween(a, b);
  if (apart.length !== 1) return null;
  const i = AXES.indexOf(apart[0]);
  const p = [0, 0, 0], q = [0, 0, 0];
  for (let k = 0; k < 3; k++) {
    if (k === i) {
      const aFirst = a.max[i] <= b.at[i];
      p[k] = aFirst ? a.max[i] : b.max[i];
      q[k] = aFirst ? b.at[i] : a.at[i];
    } else {
      const lo = Math.max(a.at[k], b.at[k]), hi = Math.min(a.max[k], b.max[k]);
      p[k] = q[k] = (lo + hi) / 2;
    }
  }
  return { a: p, b: q, mm: gap[apart[0]] };
}

export function cornersOf(part) {
  const out = [];
  for (const x of [part.at[0], part.max[0]]) for (const y of [part.at[1], part.max[1]]) for (const z of [part.at[2], part.max[2]]) out.push([x, y, z]);
  return out;
}

export function edgesOfBox(part) {
  const c = cornersOf(part), out = [];
  for (let i = 0; i < 8; i++) for (const bit of [1, 2, 4]) if (!(i & bit)) out.push([c[i], c[i | bit]]);
  return out;
}

function nearestOnSegment2(p, a, b) {  // screen space: closest point's parameter t on a-b
  const dx = b[0] - a[0], dy = b[1] - a[1], l2 = dx * dx + dy * dy;
  const t = l2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2)) : 0;
  return { t, d: Math.hypot(p[0] - (a[0] + dx * t), p[1] - (a[1] + dy * t)) };
}

/**
 * Snap a click. `hit` = {point:[x,y,z]} where the ray first met a part; `parts` = the parts that
 * show; `screen` = [px, py] of the click; `toScreen(p3)` -> [px, py]; `depth(p3)` = distance from
 * the camera (a corner more than `behind` mm farther than the hit is hidden, so it is skipped).
 * Corners win within `cornerPx`, then edges within `edgePx`, otherwise the point on the face.
 * Returns {point, kind}.
 */
export function snapTo(hit, parts, screen, toScreen, depth, { cornerPx = 18, edgePx = 12, behind = 150 } = {}) {
  const limit = depth(hit.point) + behind;
  let corner = null, edge = null;
  for (const part of parts) {
    for (const c of cornersOf(part)) {
      const d = Math.hypot(...toScreen(c).map((v, i) => v - screen[i]));
      if (d >= cornerPx || depth(c) > limit) continue;
      const dz = depth(c);  // looking straight down, a top and a bottom corner share a pixel: take the near one
      if (!corner || d < corner.d - 1.5 || (d < corner.d + 1.5 && dz < corner.dz)) corner = { d, dz, point: c };
    }
  }
  if (corner) return { point: corner.point, kind: "corner" };
  for (const part of parts) {
    for (const [a, b] of edgesOfBox(part)) {
      const A = toScreen(a), B = toScreen(b), { t, d } = nearestOnSegment2(screen, A, B);
      if (d >= edgePx || (edge && d >= edge.d)) continue;
      const point = a.map((v, i) => v + (b[i] - v) * t);
      if (depth(point) <= limit) edge = { d, point };
    }
  }
  if (edge) return { point: edge.point, kind: "edge" };
  return { point: hit.point, kind: "face" };
}

export const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);
