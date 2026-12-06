// Woodpecker viewer. Z is up, millimetres throughout (1 unit = 1 mm).
import * as THREE from "three";
import { OrbitControls } from "/static/vendor/OrbitControls.js";
import { TransformControls } from "/static/vendor/TransformControls.js";
import { ACCENT, buildMeshes, disposeMeshes, edgeColor, loadManifold, makeLights, orthoFor } from "./scene.js";
import { drawDims, overallDims, partDims } from "./dims.js";
import { boardSvg, sheetSvg } from "./layouts.js";
import * as U from "./units.js";
import { dist, gapBetween, gapSegment, snapTo } from "./measure.js";
import { initOptions, refreshOptions } from "./options.js";

const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const num = (n, d = 1) => (Math.round(n * 10 ** d) / 10 ** d).toLocaleString("en-US", { maximumFractionDigits: d });
const sortDesc = (a) => [...a].sort((x, y) => y - x);
const qs = new URLSearchParams(location.search);

const state = {
  name: null, data: null, mtime: 0, wasm: null,
  selected: new Set(), view: qs.get("view") || "persp", showRef: true, showDims: true, fitted: false,
  tool: "select", snap: 10, busy: false,
  layers: { groups: {}, mats: {} },  // layer name -> false when hidden
  room: null,                        // a design.rooms entry while the room view is on
  measures: [], mPending: null, mHover: null,  // tape measure: finished [{a, b}], first point, snapped hover
};

// ------------------------------------------------------------------ three setup
const canvas = $("#canvas");
const overlay = $("#overlay");
const octx = overlay.getContext("2d");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x0b0b0b);
makeLights(scene);

function makeGrid(size, div, color) {
  const g = new THREE.GridHelper(size, div, color, color);
  g.rotation.x = Math.PI / 2;
  g.material.transparent = true;
  g.material.opacity = 0.6;
  return g;
}
const gridFine = makeGrid(20000, 200, 0x1c1c1c);
const gridMajor = makeGrid(20000, 20, 0x333333);
gridMajor.position.z = 0.5;
scene.add(gridFine, gridMajor);

const persp = new THREE.PerspectiveCamera(35, 1, 10, 200000);
persp.up.set(0, 0, 1);
const ortho = new THREE.OrthographicCamera();
let camera = persp;
let controls = null;

const partsGroup = new THREE.Group();
scene.add(partsGroup);
let meshes = new Map(); // part id -> {mesh, edges, part}

const tcontrols = new TransformControls(persp, canvas);
tcontrols.setSize(0.8);
scene.add(tcontrols.getHelper());
const proxy = new THREE.Object3D();
scene.add(proxy);

const preview = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1),
  new THREE.MeshBasicMaterial({ color: ACCENT, transparent: true, opacity: 0.35, depthTest: false }));
preview.visible = false;
scene.add(preview);

// ------------------------------------------------------------------ build
function buildScene() {
  disposeMeshes(meshes, partsGroup);
  meshes = buildMeshes(state.data.design, partsGroup, state.wasm);
  for (const id of [...state.selected]) if (!meshes.has(id)) state.selected.delete(id);
  applyVisibility();
  applySelection();
  attachHandles();
}

function applyVisibility() {
  for (const { mesh, edges, part } of meshes.values()) {
    const v = partVisible(part);
    mesh.visible = v; edges.visible = v;
  }
}

// ------------------------------------------------------------------ layers
// Every part group and every material is a layer. A part shows when its group and its
// material are both on (and the "reference" switch allows it). Remembered per design.
const isGhost = (p) => p.kind === "reference" || p.kind === "zone";  // see-through: clicks and snapping go past it
const groupOf = (p) => p.group || "Parts";
const matOf = (p) => (p.component ? "Products" : p.material || "Other");
function partVisible(p) {
  if (state.room && !inRoom(p, state.room)) return false;
  if (!state.showRef && p.kind === "reference") return false;
  return state.layers.groups[groupOf(p)] !== false && state.layers.mats[matOf(p)] !== false;
}
function saveLayers() {
  try { localStorage.setItem(`wp.layers.${state.name}`, JSON.stringify(state.layers)); } catch { /* private mode */ }
}
function loadLayers() {
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(`wp.layers.${state.name}`) || "null"); } catch { /* private mode */ }
  state.layers = { groups: saved?.groups || {}, mats: saved?.mats || {} };
  if (!saved) for (const g of state.data.design.hidden_groups || []) state.layers.groups[g] = false;  // design's own defaults
}
function layerList() {
  const d = state.data.design, groups = new Map(), mats = new Map();
  for (const p of d.parts) {
    groups.set(groupOf(p), (groups.get(groupOf(p)) || 0) + 1);
    mats.set(matOf(p), (mats.get(matOf(p)) || 0) + 1);
  }
  const matName = (m) => (m === "Products" ? "Bought products" : d.materials?.[m]?.name || m);
  return {
    groups: [...groups].map(([k, n]) => ({ k, n, label: k })),
    mats: [...mats].map(([k, n]) => ({ k, n, label: matName(k).replace(/ \(reference\)$/, "") }))
      .sort((a, b) => a.label.localeCompare(b.label)),
  };
}
function renderLayers() {
  if (!state.data) return;
  const { groups, mats } = layerList();
  const section = (title, kind, rows) => `
    <h3>${title}</h3>
    ${rows.map((r) => `<label class="lrow">
      <input type="checkbox" data-layer="${kind}" data-key="${esc(r.k)}" ${state.layers[kind][r.k] !== false ? "checked" : ""}>
      <span class="lname" data-solo="${kind}" data-key="${esc(r.k)}" title="Show only this">${esc(r.label)}</span>
      <span class="muted small">${r.n}</span></label>`).join("")}`;
  $("#layersBody").innerHTML = `
    <div class="row2"><button data-all="1">All</button><button data-all="0">None</button></div>
    ${section("Groups", "groups", groups)}
    ${mats.length > 1 ? section("Materials", "mats", mats) : ""}
    <p class="muted small">Click a name to show only that layer; click it again to show them all.</p>`;
  const off = groups.filter((g) => state.layers.groups[g.k] === false).length
    + mats.filter((m) => state.layers.mats[m.k] === false).length;
  $("#layersBtn").textContent = off ? `Layers · ${off} off` : "Layers";
  $("#layersBtn").classList.toggle("on", off > 0);
}
function layersChanged() { saveLayers(); applyVisibility(); renderLayers(); }
$("#layersBtn").addEventListener("click", () => {
  const b = $("#layersBody");
  b.hidden = !b.hidden;
  try { localStorage.setItem("wp.layersOpen", b.hidden ? "0" : "1"); } catch { /* private mode */ }
});
$("#layersBody").addEventListener("change", (e) => {
  const t = e.target.closest("[data-layer]");
  if (!t) return;
  if (t.checked) delete state.layers[t.dataset.layer][t.dataset.key];
  else state.layers[t.dataset.layer][t.dataset.key] = false;
  layersChanged();
});
$("#layersBody").addEventListener("click", (e) => {
  const all = e.target.closest("[data-all]");
  if (all) {
    state.layers = { groups: {}, mats: {} };
    if (all.dataset.all === "0") for (const g of layerList().groups) state.layers.groups[g.k] = false;
    return layersChanged();
  }
  const solo = e.target.closest("[data-solo]");
  if (!solo) return;
  e.preventDefault();  // a click on the name must not also toggle its checkbox
  const kind = solo.dataset.solo, k = solo.dataset.key, rows = layerList()[kind];
  const alone = rows.every((r) => (r.k === k) === (state.layers[kind][r.k] !== false));
  state.layers[kind] = {};
  if (!alone) for (const r of rows) if (r.k !== k) state.layers[kind][r.k] = false;
  layersChanged();
});

function applySelection() {
  for (const [id, { mesh, edges, part }] of meshes) {
    const on = state.selected.has(id);
    mesh.material.emissive.setHex(on ? ACCENT : 0x000000);
    mesh.material.emissiveIntensity = on ? 0.35 : 0;
    edges.material.color.setHex(on ? ACCENT : edgeColor(part));
  }
}

// ------------------------------------------------------------------ cameras / views
// ------------------------------------------------------------------ room view
// Same rule as woodpecker/rooms.py visible_parts: parts on the room's floor, near its rectangle,
// minus the groups it hides (wiring). The Top view is cropped to the room and its walls are named.
const ROOM_MARGIN = 300;
function inRoom(p, r) {
  const [x0, y0, x1, y1] = r.rect, [zlo, zhi] = r.z || [-1e9, 1e9];
  if ((r.hide_groups || []).includes(p.group)) return false;
  if (!(p.at[2] >= zlo - 1 && p.at[2] < zhi)) return false;
  return !(p.max[0] < x0 - ROOM_MARGIN || p.at[0] > x1 + ROOM_MARGIN || p.max[1] < y0 - ROOM_MARGIN || p.at[1] > y1 + ROOM_MARGIN);
}
function roomBounds(r) {
  const [x0, y0, x1, y1] = r.rect, [z0, z1] = r.z || [0, 2700];
  const FX = 1100, FY = 1000;  // room for the wall names and the size lines around the walls
  const min = [x0 - FX, y0 - FY, z0], max = [x1 + FX, y1 + FY, z1];
  return { min, max, size: max.map((v, i) => v - min[i]) };
}
const viewBounds = () => (state.room ? roomBounds(state.room) : state.data.design.bounds);
const cm = (mm) => `${num(mm / 10)} cm`;
const fmtM = (mm) => (U.getUnit() === "in" ? U.len(mm) : cm(mm));  // tape readings: cm unless inches
function roomOrientation(r) {
  const w = r.walls || {}, bits = [];
  for (const [side, word] of [["top", "at the top"], ["right", "at the right"], ["bottom", "at the bottom"], ["left", "at the left"]]) {
    if (w[side]) bits.push(`${w[side]} ${word}`);
  }
  return bits.length ? `Looking down from above: ${bits.join(", ")}.` : "Looking down from above.";
}
function fillRooms() {
  const sel = $("#room"), rooms = state.data.design.rooms || [];
  sel.hidden = !rooms.length;
  const floors = [...new Set(rooms.map((r) => r.floor || ""))];
  const opt = (r) => `<option value="${esc(r.id)}">${esc(r.label || r.name || r.id)}</option>`;
  sel.innerHTML = `<option value="">whole design</option>` + (floors.length > 1
    ? floors.map((f) => `<optgroup label="${esc(f)}">${rooms.filter((r) => (r.floor || "") === f).map(opt).join("")}</optgroup>`).join("")
    : rooms.map(opt).join(""));
  if (state.room && !rooms.some((r) => r.id === state.room.id)) state.room = null;
  state.room = state.room ? rooms.find((r) => r.id === state.room.id) : null;
  sel.value = state.room?.id || "";
  roomNote(); clipToRoom();
}
function roomNote() {
  const el = $("#roomNote"), r = state.room;
  el.hidden = !r;
  $("#overall").hidden = !!r;  // the whole design's size means nothing in a room
  if (!r) return;
  const [x0, y0, x1, y1] = r.rect;
  el.innerHTML = `<b>${esc(r.label || r.name)}</b> · ${cm(x1 - x0)} × ${cm(y1 - y0)}<br><span class="muted">${esc(roomOrientation(r))}</span>
    <a class="btn" target="_blank" rel="noopener" href="/api/designs/${esc(state.name)}/render/top?room=${encodeURIComponent(r.id)}" title="The same view as a picture, to keep or send">Picture</a>`;
}
// Parts reaching past the room (other rooms' floors) are cut off at its walls.
function clipToRoom() {
  const r = state.room;
  if (!r) { renderer.clippingPlanes = []; return; }
  const [x0, y0, x1, y1] = r.rect, m = ROOM_MARGIN;
  renderer.clippingPlanes = [
    new THREE.Plane(new THREE.Vector3(1, 0, 0), -(x0 - m)), new THREE.Plane(new THREE.Vector3(-1, 0, 0), x1 + m),
    new THREE.Plane(new THREE.Vector3(0, 1, 0), -(y0 - m)), new THREE.Plane(new THREE.Vector3(0, -1, 0), y1 + m),
  ];
}
function setRoom(id) {
  state.room = (state.data.design.rooms || []).find((r) => r.id === id) || null;
  $("#room").value = state.room?.id || "";
  roomNote();
  clipToRoom();
  applyVisibility();
  state.selected = new Set([...state.selected].filter((i) => !state.room || meshes.get(i)?.mesh.visible));
  setView(state.room ? "top" : state.view);
  status(state.room ? `${state.room.label || state.room.name}: Top view, walls named. Choose “whole design” to go back.` : "whole design");
}

function bounds() {
  const b = viewBounds();
  const c = b.min.map((v, i) => (v + b.max[i]) / 2);
  return { b, c, r: Math.max(...b.size, 300) };
}

function size() {
  const { clientWidth: w, clientHeight: h } = canvas.parentElement;
  return { w, h };
}

function resize() {
  const { w, h } = size();
  renderer.setSize(w, h, false);
  const dpr = Math.min(window.devicePixelRatio, 2);
  overlay.width = w * dpr; overlay.height = h * dpr;
  overlay.style.width = `${w}px`; overlay.style.height = `${h}px`;
  octx.setTransform(dpr, 0, 0, dpr, 0, 0);
  persp.aspect = w / h;
  persp.updateProjectionMatrix();
  if (state.data && camera === ortho) {
    const z = ortho.zoom, pos = ortho.position.clone(), t = controls?.target.clone();
    orthoFor(state.view, viewBounds(), w / h, ortho);
    ortho.zoom = z; ortho.position.copy(pos); ortho.updateProjectionMatrix();
    if (t) controls.target.copy(t);
  }
}

function setView(view) {
  state.view = view;
  document.querySelectorAll(".views button").forEach((b) => b.classList.toggle("on", b.dataset.view === view));
  const { c, r } = bounds();
  if (controls) controls.dispose();
  if (view === "persp") {
    camera = persp;
    camera.position.set(c[0] - r * 1.3, c[1] - r * 2.2, c[2] + r * 1.1);
  } else {
    const { w, h } = size();
    camera = orthoFor(view, viewBounds(), w / h, ortho);
  }
  controls = new OrbitControls(camera, canvas);
  controls.target.set(...c);
  controls.enableRotate = view === "persp";
  controls.screenSpacePanning = true;
  controls.zoomToCursor = true;
  controls.enableDamping = true;
  controls.dampingFactor = 0.15;
  if (view !== "persp") {
    // flat views cannot turn, so a plain drag moves the drawing instead of doing nothing
    controls.mouseButtons = { LEFT: THREE.MOUSE.PAN, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN };
    controls.touches = { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_PAN };
  }
  controls.addEventListener("start", () => { tween = null; });
  controls.update();
  tcontrols.camera = camera;
  document.querySelectorAll("#nav [data-turn], #nav [data-tilt]").forEach((b) => { b.disabled = view !== "persp"; });
  tween = null;
}

// ------------------------------------------------------------------ navigation
// Buttons, keys and double-click all move the camera and its target together, so OrbitControls
// keeps working from wherever they leave it. Steps are small and repeat while a button is held.
const Z = new THREE.Vector3(0, 0, 1);
let tween = null;  // {p0, t0, p1, t1, start, ms}: camera position and target, eased

function camOffset() { return camera.position.clone().sub(controls.target); }
function turn(deg) {
  if (camera !== persp) return;
  camera.position.copy(controls.target).add(camOffset().applyAxisAngle(Z, THREE.MathUtils.degToRad(deg)));
}
function tilt(deg) {
  if (camera !== persp) return;
  const off = camOffset(), axis = new THREE.Vector3().crossVectors(off, Z).normalize();
  const next = off.clone().applyAxisAngle(axis, THREE.MathUtils.degToRad(deg));
  const angle = next.angleTo(Z);
  if (angle < 0.05 || angle > Math.PI - 0.05 || axis.lengthSq() === 0) return;
  camera.position.copy(controls.target).add(next);
}
function viewHeight() {  // world units across the screen's height at the target
  if (camera === persp) return 2 * camOffset().length() * Math.tan(THREE.MathUtils.degToRad(persp.fov / 2));
  return (ortho.top - ortho.bottom) / ortho.zoom;
}
function pan(fx, fy) {  // fractions of the screen; +x right, +y up
  const h = viewHeight(), w = h * camera.aspect || h * (size().w / size().h);
  const right = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 0);
  const up = new THREE.Vector3().setFromMatrixColumn(camera.matrixWorld, 1);
  const d = right.multiplyScalar(fx * w).add(up.multiplyScalar(fy * h));
  camera.position.add(d); controls.target.add(d);
}
function zoom(f) {  // f < 1 closer
  if (camera === persp) {
    const off = camOffset();
    off.setLength(Math.max(off.length() * f, 50));
    camera.position.copy(controls.target).add(off);
  } else {
    ortho.zoom = Math.min(Math.max(ortho.zoom / f, 0.01), 500);
    ortho.updateProjectionMatrix();
  }
}
function visibleBox() {
  const box = new THREE.Box3(), ids = state.selected.size ? [...state.selected] : [...meshes.keys()];
  for (const id of ids) {
    const m = meshes.get(id);
    if (m && (m.mesh.visible || state.selected.size)) box.expandByObject(m.mesh);
  }
  return box.isEmpty() ? null : box;
}
// Frame the selection, or everything that is showing. Keeps the direction you look from.
function fit() {
  const box = visibleBox();
  if (!box) return;
  const c = box.getCenter(new THREE.Vector3()), r = Math.max(box.getSize(new THREE.Vector3()).length() / 2, 200);
  const dir = camOffset().normalize();
  if (camera === persp) {
    const dist = r / Math.sin(THREE.MathUtils.degToRad(persp.fov / 2)) * 1.05;
    flyTo(c.clone().add(dir.multiplyScalar(dist)), c);
  } else {
    flyTo(c.clone().add(dir.multiplyScalar(camOffset().length())), c);
    ortho.zoom = Math.min(ortho.right - ortho.left, ortho.top - ortho.bottom) / (2 * r) * 0.95;
    ortho.updateProjectionMatrix();
  }
}
function flyTo(pos, target, ms = 350) {
  tween = { p0: camera.position.clone(), t0: controls.target.clone(), p1: pos, t1: target, start: performance.now(), ms };
}
function stepTween(now) {
  if (!tween) return;
  const k = Math.min((now - tween.start) / tween.ms, 1), e = 1 - (1 - k) ** 3;
  camera.position.lerpVectors(tween.p0, tween.p1, e);
  controls.target.lerpVectors(tween.t0, tween.t1, e);
  if (k === 1) tween = null;
}
// Double-click a spot: turn to it and come closer, so you can look around one room.
canvas.addEventListener("dblclick", (e) => {
  const h = hits(e)[0];
  if (!h) return fit();
  const off = camOffset();
  if (camera === persp) off.setLength(Math.min(off.length(), 4000));
  flyTo(h.point.clone().add(off), h.point.clone());
});

const NAV = {
  "turn-l": () => turn(-4), "turn-r": () => turn(4), "tilt-u": () => tilt(-3), "tilt-d": () => tilt(3),
  "pan-l": () => pan(-0.03, 0), "pan-r": () => pan(0.03, 0), "pan-u": () => pan(0, 0.03), "pan-d": () => pan(0, -0.03),
  "zoom-i": () => zoom(0.94), "zoom-o": () => zoom(1 / 0.94),
};
let navRepeat = null;
function navStop() { clearInterval(navRepeat); clearTimeout(navRepeat); navRepeat = null; }
$("#nav").addEventListener("pointerdown", (e) => {
  const b = e.target.closest("button");
  if (!b || b.disabled) return;
  e.preventDefault();
  if (b.dataset.nav === "fit") return fit();
  if (b.dataset.nav === "home") return setView(state.view);
  const fn = NAV[b.dataset.nav];
  if (!fn) return;
  tween = null; fn();
  navStop();
  navRepeat = setTimeout(() => { navRepeat = setInterval(fn, 30); }, 250);
});
for (const ev of ["pointerup", "pointerleave", "pointercancel"]) $("#nav").addEventListener(ev, navStop);

// ------------------------------------------------------------------ picking
const ray = new THREE.Raycaster();
const ndc = new THREE.Vector2();
function setRay(ev) {
  const r = canvas.getBoundingClientRect();
  ndc.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
  ray.setFromCamera(ndc, camera);
}
function hits(ev) {
  setRay(ev);
  return ray.intersectObjects([...meshes.values()].filter((m) => m.mesh.visible).map((m) => m.mesh));
}
function pick(ev) {
  const hs = hits(ev);
  // clicks fall through a translucent reference (the TV) to what is behind it
  const solid = hs.find((h) => !isGhost(meshes.get(h.object.userData.id).part));
  return (solid || hs[0])?.object.userData.id ?? null;
}

let down = null;
canvas.addEventListener("pointerdown", (e) => { down = { x: e.clientX, y: e.clientY }; });
canvas.addEventListener("pointerup", (e) => {
  if (!down || Math.hypot(e.clientX - down.x, e.clientY - down.y) > 4) return;
  if (tcontrols.dragging || tcontrols.axis) return;
  if (state.tool === "board") return boardClick(e);
  if (state.tool === "measure") return measureClick(e);
  const id = pick(e);
  if (e.shiftKey || e.metaKey) {
    if (id) state.selected.has(id) ? state.selected.delete(id) : state.selected.add(id);
  } else {
    state.selected = new Set(id ? [id] : []);
  }
  selectionChanged();
});
canvas.addEventListener("pointermove", (e) => {
  if (state.tool === "board") return boardMove(e);
  if (state.tool === "measure") return measureMove(e);
  const h = $("#hover");
  if (e.buttons || tcontrols.dragging) { h.hidden = true; return; }
  const id = pick(e);
  if (!id) { h.hidden = true; canvas.style.cursor = ""; return; }
  const p = meshes.get(id).part;
  h.textContent = `${p.name} · ${U.dims(sortDesc(p.size))}`;
  const r = canvas.getBoundingClientRect();
  h.style.left = `${e.clientX - r.left + 14}px`;
  h.style.top = `${e.clientY - r.top + 10}px`;
  h.hidden = false;
  canvas.style.cursor = "pointer";
});
canvas.addEventListener("pointerleave", () => { $("#hover").hidden = true; });

function selectionChanged() {
  applySelection();
  if (!$("#tab-ask").hidden) loadChat();
  renderPart();
  attachHandles();
  fetch("/api/selection", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ design: state.name, parts: [...state.selected] }),
  });
}
function select(id) { state.selected = new Set([id]); selectionChanged(); showTab("part"); }

// ------------------------------------------------------------------ tape measure
// M: click two points, snapping to part corners, edges and faces. Readings stay on screen
// until Esc and are never saved in the design. With two parts selected, the clear gap between
// them is drawn and written in the Part tab.
function measurePoint(e) {
  const hs = hits(e);
  const h = hs.find((x) => !isGhost(meshes.get(x.object.userData.id).part)) || hs[0];  // see through glass and the like
  if (!h) return null;
  const r = canvas.getBoundingClientRect(), v = new THREE.Vector3();
  const toScreen = (p) => { v.set(...p).project(camera); return [(v.x + 1) / 2 * r.width, (1 - v.y) / 2 * r.height]; };
  const depth = (p) => camera.position.distanceTo(v.set(...p));
  const parts = [...meshes.values()].filter((m) => m.mesh.visible).map((m) => m.part);
  return snapTo({ point: h.point.toArray() }, parts, [e.clientX - r.left, e.clientY - r.top], toScreen, depth);
}
function measureClick(e) {
  const s = measurePoint(e);
  if (!s) return;
  if (!state.mPending) {
    state.mPending = s.point;
    status("Click the second point (Esc clears).");
  } else {
    state.measures.push({ a: state.mPending, b: s.point });
    state.mPending = null;
    const m = state.measures.at(-1), d = m.b.map((v, i) => Math.abs(v - m.a[i]));
    status(`${fmtM(dist(m.a, m.b))} (across ${fmtM(d[0])}, deep ${fmtM(d[1])}, up ${fmtM(d[2])}). Esc clears.`);
  }
}
function measureMove(e) {
  const s = measurePoint(e);
  state.mHover = s;
  const h = $("#hover");
  if (!s) { h.hidden = true; return; }
  const r = canvas.getBoundingClientRect();
  h.textContent = { corner: "corner", edge: "edge", face: "face" }[s.kind] + (state.mPending ? ` · ${fmtM(dist(state.mPending, s.point))}` : "");
  h.style.left = `${e.clientX - r.left + 14}px`; h.style.top = `${e.clientY - r.top + 10}px`;
  h.hidden = false;
}
function clearMeasures() { state.measures = []; state.mPending = null; state.mHover = null; }
function selectedPair() {
  if (state.selected.size !== 2) return null;
  const [a, b] = [...state.selected].map(partById);
  return a && b ? [a, b] : null;
}
function gapWords(a, b) {
  const g = gapBetween(a, b);
  if (!g.apart.length) return `${a.name} and ${b.name} touch or overlap.`;
  const way = { x: "left to right", y: "front to back", z: "up" };
  if (g.apart.length === 1) return `${fmtM(g.clear)} between ${a.name} and ${b.name} (${way[g.apart[0]]}); they overlap along the other directions.`;
  return `${a.name} and ${b.name} are ${fmtM(g.straight)} apart in a straight line (${g.apart.map((k) => `${fmtM(g.gap[k])} ${way[k]}`).join(", ")}).`;
}
function drawMeasures(w, h) {
  const v = new THREE.Vector3();
  const P = (p) => { v.set(...p).project(camera); return [(v.x + 1) / 2 * w, (1 - v.y) / 2 * h, v.z]; };
  const line = (a, b, label, color) => {
    const A = P(a), B = P(b);
    if (A[2] > 1 || B[2] > 1) return;
    octx.strokeStyle = color; octx.fillStyle = color; octx.lineWidth = 2;
    octx.beginPath(); octx.moveTo(A[0], A[1]); octx.lineTo(B[0], B[1]); octx.stroke();
    for (const p of [A, B]) { octx.beginPath(); octx.arc(p[0], p[1], 4, 0, 7); octx.fill(); }
    if (!label) return;
    octx.font = "13px Segoe UI, system-ui, sans-serif";
    const tw = octx.measureText(label).width, mx = (A[0] + B[0]) / 2, my = (A[1] + B[1]) / 2;
    octx.fillStyle = "rgba(11,11,11,.9)"; octx.fillRect(mx - tw / 2 - 5, my - 11, tw + 10, 22);
    octx.fillStyle = color; octx.textBaseline = "middle"; octx.fillText(label, mx - tw / 2, my + 1);
  };
  octx.save();
  for (const m of state.measures) line(m.a, m.b, fmtM(dist(m.a, m.b)), "#f0a30a");
  if (state.mPending) {
    const end = state.mHover?.point;
    line(state.mPending, end || state.mPending, end ? fmtM(dist(state.mPending, end)) : "", "#f0a30a");
  } else if (state.tool === "measure" && state.mHover) {
    const P0 = P(state.mHover.point);
    octx.fillStyle = "#f0a30a"; octx.beginPath(); octx.arc(P0[0], P0[1], 5, 0, 7); octx.fill();
  }
  const pair = selectedPair();
  const seg = pair && gapSegment(pair[0], pair[1]);
  if (seg) line(seg.a, seg.b, fmtM(seg.mm), "#1ba1e2");
  octx.restore();
}
// A room's walls named in plain words, drawn just outside each wall.
function drawRoomLabels(w, h) {
  const r = state.room;
  if (!r || state.view !== "top") return;
  const [x0, y0, x1, y1] = r.rect, z = r.z?.[0] ?? 0, mx = (x0 + x1) / 2, my = (y0 + y1) / 2, v = new THREE.Vector3();
  const P = (p) => { v.set(...p).project(camera); return [(v.x + 1) / 2 * w, (1 - v.y) / 2 * h]; };
  octx.save();
  octx.font = "600 13px Segoe UI, system-ui, sans-serif"; octx.textBaseline = "middle";
  const say = (txt, p, rot = 0, color = "#e6e6e6") => {  // rot: quarter turns, side walls read along the wall
    const tw = octx.measureText(txt).width;
    octx.save(); octx.translate(p[0], p[1]); octx.rotate(rot * Math.PI / 2);
    octx.fillStyle = "rgba(11,11,11,.88)"; octx.fillRect(-tw / 2 - 4, -11, tw + 8, 22);
    octx.fillStyle = color; octx.fillText(txt, -tw / 2, 0);
    octx.restore();
  };
  const W = r.walls || {};
  if (W.top) say(W.top, P([mx, y1 + 450, z]));
  if (W.bottom) say(W.bottom, P([mx, y0 - 450, z]));
  const upper = y1 - (y1 - y0) * 0.18;  // above the middle, where the size line has its number
  if (W.left) say(W.left, P([x0 - 550, upper, z]), -1);
  if (W.right) say(W.right, P([x1 + 550, upper, z]), 1);
  for (const m of r.marks || []) {
    const along = m.side === "top" || m.side === "bottom";
    const at = (t) => (along ? [t, m.side === "top" ? y1 : y0, z] : [m.side === "left" ? x0 : x1, t, z]);
    const A = P(at(m.from)), B = P(at(m.to));
    octx.strokeStyle = "#1ba1e2"; octx.lineWidth = 4;
    octx.beginPath(); octx.moveTo(A[0], A[1]); octx.lineTo(B[0], B[1]); octx.stroke();
    const mid = at((m.from + m.to) / 2);
    say(m.label, P([mid[0] + (m.side === "left" ? 280 : m.side === "right" ? -280 : 0), mid[1] + (m.side === "top" ? -280 : m.side === "bottom" ? 280 : 0), z]),
      along ? 0 : m.side === "left" ? -1 : 1, "#1ba1e2");
  }
  // small items: numbered front (bottom of the picture) to back, with how far from the front and how high
  const groups = new Map();
  for (const { part: p } of meshes.values()) {
    const isItem = p.kind === "item" || (p.component && state.data.design.components?.[p.component]?.category === "household");
    if (!isItem || !inRoom(p, r)) continue;
    const key = p.kind === "item" ? p.id : p.id.split("/")[0];
    const g = groups.get(key) || { name: p.kind === "item" ? p.name : p.name.split(":")[0], lo: [1e9, 1e9, 1e9], hi: [-1e9, -1e9, -1e9] };
    for (let k = 0; k < 3; k++) { g.lo[k] = Math.min(g.lo[k], p.at[k]); g.hi[k] = Math.max(g.hi[k], p.max[k]); }
    groups.set(key, g);
  }
  [...groups.values()].sort((a, b) => a.lo[1] - b.lo[1] || a.lo[0] - b.lo[0]).forEach((g, n) => {
    const cx = (g.lo[0] + g.hi[0]) / 2, top = g.hi[1];
    say(`${n + 1}. ${g.name}`, P([cx, top + 90, z]), 0, "#ffffff");
    say(`${num((g.lo[1] - y0) / 10)}–${num((g.hi[1] - y0) / 10)} cm from the front · ${cm(g.hi[2] - g.lo[2])} high`, P([cx, top + 230, z]), 0, "#a0a0a0");
  });
  octx.restore();
}

// ------------------------------------------------------------------ move / size handles
let drag = null;
function attachHandles() {
  tcontrols.detach();
  if (state.tool === "move" && state.selected.size > 1) {
    const ps = [...state.selected].map((i) => meshes.get(i)?.part).filter(Boolean);
    if (!ps.length) return;
    const lo = [0, 1, 2].map((k) => Math.min(...ps.map((p) => p.at[k])));
    const hi = [0, 1, 2].map((k) => Math.max(...ps.map((p) => p.max[k])));
    proxy.position.set(...lo.map((v, k) => (v + hi[k]) / 2));
    proxy.scale.set(1, 1, 1); proxy.rotation.set(0, 0, 0); proxy.updateMatrixWorld();
    tcontrols.setMode("translate"); tcontrols.setTranslationSnap(state.snap); tcontrols.attach(proxy);
    return;
  }
  if (!["move", "size"].includes(state.tool) || state.selected.size !== 1) return;
  const id = [...state.selected][0];
  const p = meshes.get(id)?.part;
  if (!p) return;
  if (state.tool === "size" && (!p.aligned || p.kind === "component" || p.mirrored)) {
    status(p.kind === "component" ? (p.component?.startsWith("design:") ? "A placed design has its own size: open it to change it." : "Catalog products have a fixed size.") : "Resize works on square-on parts only; ask the agent for tilted ones.");
    return;
  }
  const anchor = state.tool === "size" ? p.at : p.at.map((v, i) => (v + p.max[i]) / 2);
  proxy.position.set(...anchor);
  proxy.scale.set(1, 1, 1);
  proxy.rotation.set(0, 0, 0);
  proxy.updateMatrixWorld();
  tcontrols.setMode(state.tool === "size" ? "scale" : "translate");
  tcontrols.setTranslationSnap(state.snap);
  tcontrols.attach(proxy);
}

tcontrols.addEventListener("dragging-changed", (e) => {
  controls.enabled = !e.value;
  const id = [...state.selected][0];
  if (e.value) {
    const sources = new Set([...state.selected].map((i) => meshes.get(i)?.part.source));
    drag = { id, ids: [...state.selected], start: proxy.position.clone(), copies: [...meshes.values()].filter((m) => sources.has(m.part.source)) };
    return;
  }
  if (!drag) return;
  const d = drag; drag = null;
  const p = meshes.get(d.id).part;
  if (state.tool === "move") {
    const delta = proxy.position.clone().sub(d.start).toArray().map((v) => Math.round(v / state.snap) * state.snap);
    if (delta.some((v) => v)) {
      if (d.ids.length > 1) postDesign("move-parts", { ids: d.ids, delta }, `moved ${d.ids.length} parts together`);
      else postPart(d.id, "move", { delta }, `moved ${p.name}`);
    }
  } else {
    const bs = p.max.map((v, i) => v - p.at[i]);
    const s = proxy.scale.toArray();
    const worldDelta = bs.map((v, i) => Math.round((v * s[i] - v) / state.snap) * state.snap);
    const local = [0, 0, 0];
    (p.axis_map || [0, 1, 2]).forEach((w, i) => { local[i] = worldDelta[w]; });
    if (local.some((v) => v)) postPart(d.id, "resize", { delta: local }, `resized ${p.name}`);
    else attachHandles();
  }
});
tcontrols.addEventListener("objectChange", () => {
  if (!drag) return;
  if (state.tool === "move") {
    const off = proxy.position.clone().sub(drag.start);
    for (const m of drag.copies) { m.mesh.position.copy(off); m.edges.position.copy(off); }
  } else {
    const m = meshes.get(drag.id);
    const c = proxy.position;
    for (const o of [m.mesh, m.edges]) {
      o.scale.copy(proxy.scale);
      o.position.set(c.x - proxy.scale.x * c.x, c.y - proxy.scale.y * c.y, c.z - proxy.scale.z * c.z);
    }
  }
});

async function postDesign(action, body, msg) {
  try {
    const data = await api(`/api/designs/${state.name}/${action}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    accept(data, msg);
  } catch (err) {
    showError(err.message);
    buildScene();
  }
}
async function turnSelection(deg) {
  const ids = [...state.selected];
  if (!ids.length) { status("Select something to turn first."); return; }
  if (deg === "ask") {
    const a = prompt("Turn by how many degrees? (positive = anticlockwise seen from above)", "45");
    if (a === null) return;
    deg = parseFloat(a.replace(",", "."));
    if (!Number.isFinite(deg) || !deg) return;
  }
  await postDesign("rotate-parts", { ids, deg: +deg }, `turned ${ids.length > 1 ? `${ids.length} parts together` : partById(ids[0])?.name} ${Math.abs(deg)}° ${deg > 0 ? "anticlockwise" : "clockwise"}`);
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("#tab-part [data-turn]");
  if (b) turnSelection(b.dataset.turn === "ask" ? "ask" : +b.dataset.turn);
});
const selectGroup = (g) => {
  state.selected = new Set(state.data.design.parts.filter((p) => (p.group || "Parts") === g).map((p) => p.id));
  selectionChanged();
  status(`selected group “${g}” (${state.selected.size} parts): Move (G) moves them together`);
};
async function postPart(id, action, body, msg) {
  try {
    const data = await api(`/api/designs/${state.name}/parts/${encodeURIComponent(id)}/${action}`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    accept(data, msg);
  } catch (err) {
    showError(err.message);
    buildScene();
  }
}

// ------------------------------------------------------------------ board tool
let board = null; // {p0, z, el}
function snapVal(v, candidates) {
  let best = Math.round(v / state.snap) * state.snap;
  let bd = Math.abs(best - v) + 1e-9;
  for (const c of candidates) {
    const d = Math.abs(c - v);
    if (d < 15 && d < bd) { best = c; bd = d; }
  }
  return best;
}
function edgesOf(axis) {
  const out = [];
  for (const { part } of meshes.values()) if (!isGhost(part)) out.push(part.at[axis], part.max[axis]);
  return out;
}
function planePoint(e) {
  // a horizontal plane: the top face under the cursor, or the floor
  let z = board?.z;
  if (z == null) {
    const hs = hits(e).filter((h) => !isGhost(meshes.get(h.object.userData.id).part));
    const top = hs.find((h) => h.face && h.face.normal.z > 0.9);
    z = top ? top.point.z : 0;
  } else setRay(e);
  const plane = new THREE.Plane(new THREE.Vector3(0, 0, 1), -z);
  const p = new THREE.Vector3();
  if (!ray.ray.intersectPlane(plane, p)) return null;
  return { x: snapVal(p.x, edgesOf(0)), y: snapVal(p.y, edgesOf(1)), z };
}
function boardSpec(p0, p1) {
  const mat = state.data.design.materials[$("#boardMat").value];
  if (!mat) return null;
  const orient = $("#boardOrient").value;
  if (mat.kind === "sheet") {
    const t = mat.thickness || 18;
    if (orient === "upright") {
      const alongX = Math.abs(p1.x - p0.x) >= Math.abs(p1.y - p0.y);
      const L = Math.max(alongX ? Math.abs(p1.x - p0.x) : Math.abs(p1.y - p0.y), 10);
      const H = +$("#boardLen").value || 600;
      return alongX ? { size: [L, t, H], at: [Math.min(p0.x, p1.x), p0.y, p0.z] } : { size: [t, L, H], at: [p0.x, Math.min(p0.y, p1.y), p0.z] };
    }
    return { size: [Math.max(Math.abs(p1.x - p0.x), 10), Math.max(Math.abs(p1.y - p0.y), 10), t], at: [Math.min(p0.x, p1.x), Math.min(p0.y, p1.y), p0.z] };
  }
  const [a, b] = [...(mat.section || [45, 95])].sort((x, y) => x - y);
  if (orient === "upright") return { size: [b, a, +$("#boardLen").value || 1000], at: [p0.x, p0.y, p0.z] };
  const alongX = Math.abs(p1.x - p0.x) >= Math.abs(p1.y - p0.y);
  const L = Math.max(alongX ? Math.abs(p1.x - p0.x) : Math.abs(p1.y - p0.y), 10);
  const [w, h] = orient === "edge" ? [a, b] : [b, a];
  return alongX
    ? { size: [L, w, h], at: [Math.min(p0.x, p1.x), p0.y, p0.z] }
    : { size: [w, L, h], at: [p0.x, Math.min(p0.y, p1.y), p0.z] };
}
function showPreview(spec) {
  if (!spec) { preview.visible = false; return; }
  preview.scale.set(...spec.size);
  preview.position.set(spec.at[0] + spec.size[0] / 2, spec.at[1] + spec.size[1] / 2, spec.at[2] + spec.size[2] / 2);
  preview.visible = true;
  $("#hover").hidden = false;
  $("#hover").textContent = U.dims(spec.size);
}
function boardMove(e) {
  const p = planePoint(e);
  if (!p) return;
  const r = canvas.getBoundingClientRect();
  const h = $("#hover");
  h.style.left = `${e.clientX - r.left + 14}px`; h.style.top = `${e.clientY - r.top + 10}px`;
  if (!board) {
    h.hidden = false; h.textContent = `${U.len(p.x)}, ${U.len(p.y)} · click to start`;
    preview.visible = false;
    return;
  }
  showPreview(boardSpec(board.p0, p));
}
function boardClick(e) {
  const p = planePoint(e);
  if (!p) return;
  const upright = $("#boardOrient").value === "upright" && state.data.design.materials[$("#boardMat").value]?.kind === "lumber";
  if (!board && !upright) { board = { p0: p, z: p.z }; status("Click again to finish the board (Esc cancels)."); return; }
  const spec = boardSpec(board ? board.p0 : p, p);
  board = null; preview.visible = false;
  if (spec) askBoardName(spec);
}
function askBoardName(spec) {
  const n = state.data.design.parts.filter((p) => p.group === "Drawn").length + 1;
  const dlg = $("#boardDlg");
  $("#bdName").value = `Board ${n}`;
  $("#bdRole").value = "";
  $("#bdSize").textContent = U.dims(spec.size);
  dlg.showModal();
  dlg.onclose = async () => {
    if (dlg.returnValue !== "ok") return;
    const name = $("#bdName").value.trim() || `Board ${n}`;
    let id = name.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "") || "board";
    const ids = new Set(state.data.design.parts.map((p) => p.source));
    let k = 2; const base = id; while (ids.has(id)) id = `${base}_${k++}`;
    const part = {
      id, name, group: "Drawn", material: $("#boardMat").value,
      size: spec.size.map((v) => Math.round(v * 10) / 10), at: spec.at.map((v) => Math.round(v * 10) / 10),
      role: $("#bdRole").value.trim(),
    };
    try {
      const data = await api(`/api/designs/${state.name}/parts`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ part }),
      });
      accept(data, `added ${name}`);
      select(id);
    } catch (err) { showError(err.message); }
  };
}

// ------------------------------------------------------------------ zones and small items
// "Zones…" menu: an aisle between two selected parts, reach, a door swing, keep-clear, a person or
// stool. "+ Item": a name and W×D×H in cm becomes a plain box. Both are plain part specs that the
// server builds (store.add_zone / add_item), so the agent and the viewer add the same things.
const ZONES = {
  aisle: { title: "Aisle", help: "Select the two parts the aisle runs between (the island and the counter) first.", fields: ["People"] },
  reach: { title: "Reach", help: "A disc around where someone stands: in front of the selected part, or beside the design.", fields: ["Who"] },
  door_swing: { title: "Door swing", help: "Select the part the door belongs to (fridge, oven, dishwasher). The quarter circle starts at its front-right corner: use Move to place it.", fields: ["Width", "Height"] },
  keep_clear: { title: "Keep-clear", help: "Select the part to keep clear around (the hob). Left, right and front get the margin; the back is left alone.", fields: ["Margin"] },
  person: { title: "Person footprint", help: "Someone standing in front of the selected part (about 50 × 30 cm). Move it to test a spot.", fields: [] },
  stool: { title: "Stool footprint", help: "A stool in front of the selected part (about 35 cm across). Move it to test a spot.", fields: [] },
};
function zoneOptions(kind, dlg) {
  const sel = [...state.selected].map((i) => meshes.get(i)?.part).filter(Boolean);
  const first = sel[0], b = state.data.design.bounds;
  const front = first ? [(first.at[0] + first.max[0]) / 2, first.at[1] - 350] : [b.min[0], b.min[1] - 600];
  if (kind === "aisle") {
    if (sel.length !== 2) throw new Error("Select two parts the aisle runs between (click one, shift-click the other).");
    return { between: sel.map((p) => p.id), people: +dlg.people };
  }
  if (kind === "reach") return { at: front, who: dlg.who };
  if (kind === "person" || kind === "stool") return { at: front };
  if (!first) throw new Error("Select the part first.");
  if (kind === "keep_clear") return { of: first.id, margin_mm: dlg.margin * 10 };
  return { hinge: [first.max[0], first.at[1]], of: first.id, width_mm: dlg.width * 10, height_mm: dlg.height * 10, direction_deg: 180, sweep_deg: 90 };
}
function openZone(kind) {
  const z = ZONES[kind], dlg = $("#zoneDlg");
  $("#zdTitle").textContent = z.title; $("#zdHelp").textContent = z.help;
  for (const f of ["People", "Who", "Margin", "Width", "Height"]) $(`#zd${f}L`).hidden = !z.fields.includes(f);
  dlg.showModal();
  dlg.onclose = async () => {
    if (dlg.returnValue !== "ok") return;
    try {
      const body = { kind, ...zoneOptions(kind, { people: $("#zdPeople").value, who: $("#zdWho").value,
        margin: +$("#zdMargin").value, width: +$("#zdWidth").value, height: +$("#zdHeight").value }) };
      const data = await api(`/api/designs/${state.name}/zone`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
      });
      accept(data, `added ${z.title.toLowerCase()}: see the Check tab`);
      select(data.added);
      showTab("check");
    } catch (err) { showError(err.message); }
  };
}
async function openItem() {
  const dlg = $("#itemDlg"), preset = $("#itPreset");
  const typical = (await api("/api/catalog?q=household")).filter((c) => c.category === "household");
  preset.innerHTML = '<option value="">(your own)</option>' + typical.map((c) => `<option value="${esc(c.id)}">${esc(c.name)}</option>`).join("");
  for (const i of ["#itName", "#itW", "#itD", "#itH"]) $(i).value = "";
  preset.onchange = () => {
    const c = typical.find((t) => t.id === preset.value);
    if (!c) return;
    $("#itName").value = c.name;
    [$("#itW").value, $("#itD").value, $("#itH").value] = c.size_mm.map((v) => v / 10);
  };
  dlg.showModal();
  dlg.onclose = async () => {
    if (dlg.returnValue !== "ok") return;
    const size = [+$("#itW").value, +$("#itD").value, +$("#itH").value].map((v) => Math.round(v * 100) / 10);
    const c = typical.find((t) => t.id === preset.value);
    const typicalSize = !!c && c.size_mm.every((v, i) => v === size[i]);   // untouched preset: still a guess
    const sel = state.selected.size === 1 ? [...state.selected][0] : null;
    try {
      const data = await api(`/api/designs/${state.name}/item`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ label: $("#itName").value, size_mm: size, typical: typicalSize, ...(sel ? { on: sel } : {}) }),
      });
      accept(data, typicalSize ? "added: typical size, change it to the real one" : "added");
      select(data.added);
    } catch (err) { showError(err.message); }
  };
}

// ------------------------------------------------------------------ tools
function setTool(t) {
  state.tool = t;
  document.querySelectorAll(".tools button[data-tool]").forEach((b) => b.classList.toggle("on", b.dataset.tool === t));
  $("#boardOpts").hidden = t !== "board";
  board = null; preview.visible = false;
  canvas.style.cursor = t === "board" || t === "measure" ? "crosshair" : "";
  state.mPending = null;
  attachHandles();
  const hints = {
    select: "Click a part to inspect it.",
    move: "Select a part, then drag an arrow. Copies move together.",
    size: "Select a part, then drag a handle to make it longer, wider or thicker.",
    board: "Click on the floor or on a top face, then click again to finish.",
    measure: "Tape measure: click two points (they snap to corners, edges and faces). Esc clears.",
  };
  status(hints[t]);
}

function fillBoardMaterials() {
  const sel = $("#boardMat");
  const prev = sel.value;
  const mats = Object.entries(state.data.design.materials).filter(([, m]) => ["sheet", "lumber"].includes(m.kind));
  sel.innerHTML = mats.map(([id, m]) => `<option value="${esc(id)}">${esc(m.name || id)}</option>`).join("");
  if (mats.some(([id]) => id === prev)) sel.value = prev;
}

// ------------------------------------------------------------------ catalog picker
// Local catalog first (instant), then a live IKEA search below it (debounced). Picking an
// IKEA result imports it into the local catalog, then drops it into the design.
const loadText = (load) => load ? Object.entries(load).map(([k, v]) => `${k.replace(/_kg$/, "").replace(/_/g, " ")} ${v} kg`).join(", ") : "";
let ikeaTimer = null, ikeaSeq = 0;
async function openCatalog() {
  const dlg = $("#catDlg");
  const render = async () => {
    const q = $("#catQ").value;
    const items = await api(`/api/catalog?q=${encodeURIComponent(q)}`);
    $("#catList").innerHTML = items.length ? items.map((it) => `
      <div class="cat" data-cat="${esc(it.id)}">
        <div><b>${esc(it.name)}</b> <span class="muted small">${esc(it.brand)} ${esc(it.article || "")}</span></div>
        <div class="small muted">${U.dims(it.size_mm)} (W × D × H)${it.price ? ` · ${num(it.price.amount, 2)} ${esc(it.price.currency)}` : ""}${it.load ? " · " + loadText(it.load) : ""}</div>
      </div>`).join("") : '<p class="muted small">Nothing in your catalog matches.</p>';
    const terms = q.toLowerCase().split(/\W+/).filter(Boolean);
    const mine = (await api("/api/designs")).filter((d) => d.name !== state.name
      && terms.every((w) => `${d.name} ${d.title}`.toLowerCase().includes(w)));
    $("#dsgList").innerHTML = mine.length ? mine.map((d) => `
      <div class="cat" data-dsg="${esc(d.name)}"><div><b>${esc(d.title)}</b> <span class="muted small">${esc(d.name)}</span></div></div>`).join("")
      : '<p class="muted small">No other design matches.</p>';
    clearTimeout(ikeaTimer);
    const box = $("#ikeaList");
    if (q.trim().length < 2) { box.innerHTML = '<p class="muted small">Type at least 2 letters to search IKEA too.</p>'; return; }
    box.innerHTML = '<p class="muted small">Searching IKEA…</p>';
    const seq = ++ikeaSeq;
    ikeaTimer = setTimeout(async () => {
      try {
        const r = await api(`/api/ikea?q=${encodeURIComponent(q)}`);
        if (seq !== ikeaSeq) return;
        $("#ikeaHead").textContent = `From IKEA (${r.market.split("/")[0].toUpperCase()})`;
        box.innerHTML = r.results.length ? r.results.map((h) => `
          <div class="cat" ${h.in_catalog ? `data-cat="${esc(h.in_catalog)}"` : `data-ikea="${esc(h.item_no)}"`}>
            ${h.image ? `<img src="${esc(h.image)}" alt="" loading="lazy">` : ""}
            <div><b>${esc(h.name)}</b> ${esc(h.type || "")}${h.variant ? `, ${esc(h.variant)}` : ""} <span class="muted small">${esc(h.article)}${h.in_catalog ? " · in your catalog" : ""}</span></div>
            <div class="small muted">${esc(h.size_text || "")}${h.price ? ` · ${num(h.price.amount, 2)} ${esc(h.price.currency)}` : ""}${h.combination ? " · combination" : ""}</div>
          </div>`).join("") : '<p class="muted small">IKEA found nothing.</p>';
      } catch (err) {
        if (seq === ikeaSeq) box.innerHTML = `<p class="muted small">IKEA search failed: ${esc(err.message)}</p>`;
      }
    }, 350);
  };
  $("#catQ").oninput = render;
  await render();
  dlg.showModal();
}
async function placeProduct(itemId) {
  const item = await api(`/api/catalog/${itemId}`);
  const b = state.data.design.bounds;
  const base = item.name.split(/[ ,]/)[0].toLowerCase().replace(/[^a-z0-9]+/g, "_") || "product";
  const ids = new Set(state.data.design.parts.map((p) => p.source));
  let id = base, k = 2; while (ids.has(id)) id = `${base}_${k++}`;
  const part = {
    id, name: item.name.split(",")[0], group: "Bought", component: item.id,
    at: [Math.round((b.max[0] + 200) / 10) * 10, 0, 0], role: "",
  };
  const data = await api(`/api/designs/${state.name}/parts`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ part }),
  });
  const guessed = item.assumed?.length ? ` (guessed: ${item.assumed.join("; ")})` : "";
  accept(data, `added ${part.name} beside the design; use Move to place it${guessed}`);
  select(state.data.design.parts.find((p) => p.source === id)?.id);
}
async function placeDesign(name) {
  const b = state.data.design.bounds;
  const title = (await api("/api/designs")).find((d) => d.name === name)?.title || name;
  const base = name.replace(/[^a-z0-9]+/g, "_");
  const ids = new Set(state.data.design.parts.map((p) => p.source));
  let id = base, k = 2; while (ids.has(id)) id = `${base}_${k++}`;
  const part = {
    id, name: title, group: "Placed designs", design: name,
    at: [Math.round((b.max[0] + 200) / 10) * 10, 0, 0], role: "",
  };
  const data = await api(`/api/designs/${state.name}/parts`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ part }),
  });
  accept(data, `placed ${title} beside the design; use Move to put it where it goes. Edits to ${title} show up here.`);
  select(state.data.design.parts.find((p) => p.source === id)?.id);
}
$("#catDlg").addEventListener("click", async (e) => {
  const d = e.target.closest("[data-dsg]");
  if (d) {
    $("#catDlg").close();
    try { await placeDesign(d.dataset.dsg); } catch (err) { showError(err.message); }
    return;
  }
  const el = e.target.closest("[data-cat],[data-ikea]");
  if (!el) return;
  try {
    let itemId = el.dataset.cat;
    if (!itemId) {
      el.classList.add("busy");
      status("fetching the product from IKEA…");
      const r = await api("/api/ikea/import", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ref: el.dataset.ikea }),
      });
      itemId = r.id;
    }
    $("#catDlg").close();
    await placeProduct(itemId);
  } catch (err) {
    el.classList.remove("busy");
    $("#catDlg").close();
    showError(err.message);
  }
});

// ------------------------------------------------------------------ panels
const partById = (id) => state.data.design.parts.find((p) => p.id === id);
const refName = (ref) => {
  const ps = state.data.design.parts.filter((p) => p.id === ref || p.source === ref || p.id.startsWith(ref + "/"));
  if (!ps.length) return ref;
  if (ps.length === 1) return ps[0].name;
  return ps[0].name.replace(/ \d+$| \(mirrored\)$|:.*$/, "") + ` (${ps.length})`;
};

function renderPart() {
  const el = $("#tab-part");
  const d = state.data.design;
  if (state.selected.size === 1) {
    const p = partById([...state.selected][0]);
    const m = d.materials[p.material] || {};
    const comp = p.component ? d.components[p.component] : null;
    const keys = new Set([p.id, p.source, p.id.split("/")[0]]);
    const joints = d.joints.filter((j) => j.parts.some((x) => keys.has(x)));
    const copies = d.parts.filter((x) => x.source === p.source && !x.component).length;
    el.innerHTML = `
      <h2>${esc(p.name)}</h2>
      <p class="muted small">${esc(p.group)} · ${esc(p.id)}${copies > 1 ? ` · one of ${copies} copies` : ""}</p>
      <p>${esc(p.role) || '<span class="muted">No role written yet. Ask the agent to describe what it does.</span>'}</p>
      ${p.notes ? `<p class="muted">${esc(p.notes)}</p>` : ""}
      <dl class="kv">
        <dt>${comp?.design ? "Design" : comp ? "Product" : "Material"}</dt><dd>${comp ? `<a href="${esc(comp.url)}" target="_blank" rel="noopener">${esc(comp.name)}</a>` : esc(m.name || p.material)}</dd>
        <dt>${comp ? "Panel" : "Cut size"}</dt><dd>${U.dims(sortDesc(p.size))}${p.shape === "gusset" ? " (triangle)" : ""}</dd>
        ${p.ends ? `<dt>End cuts</dt><dd>${num(p.ends[0])}° / ${num(p.ends[1])}°</dd>` : ""}
        ${p.aligned ? "" : "<dt>Placed</dt><dd>at an angle</dd>"}
        <dt>Occupies</dt><dd>${U.dims(p.max.map((v, i) => v - p.at[i]))} (x·y·z)</dd>
        <dt>From</dt><dd>${U.dims(p.at)}</dd>
        ${(p.cut_notes || []).map((n) => `<dt>Cut</dt><dd>${esc(n)}</dd>`).join("")}
      </dl>
      ${comp ? `
        ${comp.design ? `<p class="small muted">Placed live from the design “${esc(comp.name)}”: open it to change it, and the change shows up here. Move it like a product.</p>` : ""}
        <h3>${esc(comp.brand)} ${esc(comp.article || "")}</h3>
        <dl class="kv">
          <dt>Size</dt><dd>${U.dims(comp.size_mm)} (W × D × H)</dd>
          ${comp.load ? Object.entries(comp.load).map(([k, v]) => `<dt>${esc(k.replace(/_kg$/, "").replace(/_/g, " "))}</dt><dd>${v} kg max</dd>`).join("") : ""}
          ${comp.price ? `<dt>Price</dt><dd>${num(comp.price.amount, 2)} ${esc(comp.price.currency)}</dd>` : ""}
        </dl>
        ${comp.construction ? `<p class="small">${esc(comp.construction)}</p>` : ""}
        ${(comp.assumed || []).length ? `<p class="small warnline">Assumed: ${comp.assumed.map(esc).join("; ")}</p>` : ""}` : ""}
      <h3>Joints</h3>
      ${joints.length ? joints.map((j) => `
        <div class="joint"><b>${esc(j.type)}</b> with
          ${j.parts.filter((x) => !keys.has(x)).map((x) => `<span class="chip" data-sel="${esc(partById(x)?.id || state.data.design.parts.find((q) => q.source === x || q.id.startsWith(x + "/"))?.id || x)}">${esc(refName(x))}</span>`).join("")}
          ${j.fasteners ? `<div class="small">${esc(j.fasteners)}</div>` : ""}
          ${j.notes ? `<div class="small muted">${esc(j.notes)}</div>` : ""}
        </div>`).join("") : '<p class="muted">None.</p>'}
      <div class="actions"><button class="turn" data-turn="90" title="Turn 90° anticlockwise, seen from above (R)">↺ 90°</button><button class="turn" data-turn="-90" title="Turn 90° clockwise (Shift+R)">↻ 90°</button><button class="turn" data-turn="ask" title="Turn by any angle">Turn…</button></div>
      <div class="actions"><button id="selGroup">Select group “${esc(p.group || "Parts")}”</button><button id="delPart">Delete ${copies > 1 ? "all copies" : comp ? "product" : "part"}</button></div>
      <p class="muted small">Ask tab: “explain this”.</p>`;
    $("#selGroup").onclick = () => selectGroup(p.group || "Parts");
    $("#delPart").onclick = async () => {
      if (!confirm(`Delete ${p.name}${copies > 1 ? ` and its ${copies - 1} copies` : ""}? (Undo brings it back.)`)) return;
      state.selected.clear();
      await postPart(p.id, "delete", {}, `deleted ${p.name}`);
    };
  } else {
    const groups = {};
    for (const p of d.parts) (groups[p.group || "Parts"] ||= []).push(p);
    const pair = selectedPair();
    el.innerHTML = `
      ${pair ? `<h3>Gap</h3><p id="gapWords">${esc(gapWords(pair[0], pair[1]))}</p>` : ""}
      <h2>${esc(d.title)}</h2>
      <p class="muted">${esc(d.description)}</p>
      ${state.selected.size > 1 ? `<p>${state.selected.size} parts selected. Move (G) moves them together.</p>
        <div class="actions"><button class="turn" data-turn="90" title="Turn 90° anticlockwise, seen from above (R)">↺ 90°</button><button class="turn" data-turn="-90" title="Turn 90° clockwise (Shift+R)">↻ 90°</button><button class="turn" data-turn="ask" title="Turn by any angle">Turn…</button><button id="groupSel">Group…</button></div>`
        : '<p class="muted small">Click a part to inspect it. Shift-click to select several. Click a group’s name to select all of it.</p>'}
      <div class="plist">${Object.entries(groups).map(([gname, ps]) => `
        <div class="grp"><h3 class="click" data-grp="${esc(gname)}" title="Select the whole group">${esc(gname)}</h3>${ps.map((p) => `
          <div class="row ${state.selected.has(p.id) ? "sel" : ""}" data-sel="${esc(p.id)}">
            <span>${esc(p.name)}</span><span class="muted small">${U.dims(sortDesc(p.size))}</span>
          </div>`).join("")}</div>`).join("")}
      </div>`;
    el.querySelectorAll("[data-grp]").forEach((h) => { h.onclick = () => selectGroup(h.dataset.grp); });
    const gb = $("#groupSel");
    if (gb) gb.onclick = () => {
      const sel = [...state.selected].map((i) => partById(i)).filter(Boolean);
      const name = prompt(`Name for a group of these ${sel.length} parts:`, sel[0]?.group || "");
      if (name && name.trim()) postDesign("group", { ids: sel.map((p) => p.id), group: name.trim() }, `grouped ${sel.length} parts as “${name.trim()}”`);
    };
  }
}

function paramValue(p) {
  if (p.unit !== "mm") return `${num(p.value, 2)} ${p.unit}`;
  return U.len(p.value);
}
function renderParams() {
  const el = $("#tab-params");
  const ps = state.data.design.params;
  const row = (p) => {
    const literal = typeof p.expr !== "string";
    const shown = literal ? (p.unit === "mm" ? U.len(p.expr, { bare: true }) : String(p.expr)) : p.expr;
    return `<div class="param ${p.label ? "" : "derived"}">
      <div><div>${esc(p.label || p.name)}${p.unit !== "mm" ? ` <span class="muted small">(${esc(p.unit)})</span>` : ""}</div>
        <div class="name">${esc(p.name)}${p.notes ? " · " + esc(p.notes) : ""}</div></div>
      <input data-param="${esc(p.name)}" data-unit="${esc(p.unit)}" value="${esc(shown)}" spellcheck="false">
      ${literal ? "" : `<div class="val">= ${esc(paramValue(p))}</div>`}
    </div>`;
  };
  el.innerHTML = `
    <p class="muted small">Numbers are in ${esc(U.unitLabel())} (you can also type 18mm, 3/4", 1' 6"). Expressions are always millimetres. Enter applies.</p>
    ${ps.filter((p) => p.label).map(row).join("")}
    <h3>Derived</h3>
    ${ps.filter((p) => !p.label).map(row).join("") || '<p class="muted">None.</p>'}`;
}

function renderCut() {
  const c = state.data.cutlist;
  const el = $("#tab-cut");
  const unitHead = U.getUnit() === "in" ? "in" : U.getUnit();
  el.innerHTML = `
    <div class="actions"><a class="btn" href="/print/${esc(state.name)}" target="_blank">Printable build sheet</a>
      ${state.page?.enabled ? `<button id="publishNow" title="Update the Magpie page now (it also updates by itself ~20 s after changes)">Publish to Magpie now</button>` : ""}
      ${state.page?.url ? `<a class="btn" href="${esc(state.page.url)}" target="_blank" rel="noopener">Open Magpie page</a>` : ""}</div>
    <h3>Cut list (${unitHead})</h3>
    ${c.rows.length ? `<table><tr><th>Qty</th><th>Part</th><th class="n">L × W × T</th></tr>
    ${c.rows.map((r) => `<tr class="click" data-sel="${esc(r.parts[0])}">
      <td class="n">${r.qty}</td>
      <td>${esc(r.label)}<div class="small muted">${esc(r.material_name)}${r.shape !== "rect" ? ` · ${esc(r.shape)}` : ""}${r.ends ? ` · ends ${num(r.ends[0])}° / ${num(r.ends[1])}°` : ""}</div>
        ${(r.cut_notes || []).map((n) => `<div class="small">${esc(n)}</div>`).join("")}</td>
      <td class="n">${r.kind === "lumber" ? `${U.len(r.length, { bare: true })} × ${U.len(r.section[1], { bare: true })} × ${U.len(r.section[0], { bare: true })}` : `${U.len(r.length, { bare: true })} × ${U.len(r.width, { bare: true })} × ${U.len(r.thickness, { bare: true })}`}</td>
    </tr>`).join("")}</table>` : '<p class="muted">Nothing to cut.</p>'}
    <h3>Stock to buy</h3>
    ${c.stock.map((s) => `<div class="stock"><div><b>${s.count} ×</b> ${esc(s.name)} <span class="small muted">${esc(s.unit)}${s.used_fraction != null ? ` · ${Math.round(s.used_fraction * 100)}% used` : ""}</span></div>
      ${(s.warnings || []).map((w) => `<div class="small warnline">${esc(w)}</div>`).join("")}
      ${s.kind === "sheet" ? s.layouts.map((_, i) => `<div class="small muted">Sheet ${i + 1}</div>${sheetSvg(s, i)}`).join("") : s.detail.map((b, i) => `<div class="small muted">Board ${i + 1} · offcut ${U.len(b.offcut)}</div>${boardSvg(s, i)}`).join("")}
      <div class="small muted">${esc(s.method)}</div></div>`).join("") || '<p class="muted">None.</p>'}
    ${c.bought.length ? `<h3>Bought items</h3><table>${c.bought.map((b) => `<tr><td class="n">${b.qty}</td><td><a href="${esc(b.url)}" target="_blank" rel="noopener">${esc(b.item)}</a><div class="small muted">${esc(b.article || "")}</div></td><td class="n">${b.price ? `${num(b.price.amount, 2)} ${esc(b.price.currency)}` : ""}</td></tr>`).join("")}</table>` : ""}
    <h3>Hardware</h3>
    <table>${c.hardware.map((h) => `<tr><td class="n">${h.qty}</td><td>${esc(h.item)}${h.notes ? `<div class="small muted">${esc(h.notes)}</div>` : ""}</td><td class="n">${h.price_eur != null ? `${num(h.price_eur, 2)} €` : ""}</td></tr>`).join("")}</table>
    <h3>Cost</h3>
    ${c.cost.lines.length ? `<table>${c.cost.lines.map((l) => `<tr><td class="n">${l.qty}</td><td>${esc(l.item)}${l.source ? `<div class="small muted">${/^https?:/.test(l.source) ? `<a href="${esc(l.source)}" target="_blank" rel="noopener">source</a>` : esc(l.source)}</div>` : ""}</td><td class="n">${num(l.total_eur, 2)} €</td></tr>`).join("")}
      <tr><td></td><td><b>Total for priced items</b></td><td class="n"><b>${num(c.cost.total_eur, 2)} €</b></td></tr></table>` : ""}
    ${c.cost.missing.length ? `<p class="small muted">No price yet for ${c.cost.missing.length} item${c.cost.missing.length > 1 ? "s" : ""}: ${c.cost.missing.slice(0, 4).map(esc).join(", ")}${c.cost.missing.length > 4 ? "…" : ""}. Ask the agent to look them up.</p>` : ""}`;
}

function renderCheck() {
  const { design: d, stability: s } = state.data;
  const el = $("#tab-check");
  const issues = d.issues.length
    ? d.issues.map((i) => `<div class="issue ${i.level}" ${i.part ? `data-sel="${esc(partById(i.part)?.id || "")}"` : ""}>${esc(i.message)}</div>`).join("")
    : '<p class="ok">No issues.</p>';
  let stab = `<p class="muted">${esc(s.note || "")}</p>`;
  if (s.tip) {
    stab = `
      <dl class="kv">
        <dt>Total mass</dt><dd>${num(s.total_mass_kg)} kg</dd>
        <dt>Centre of gravity</dt><dd>${U.len(s.cog_mm[2])} up</dd>
        <dt>Top</dt><dd>${U.len(s.top_mm)}</dd>
      </dl>
      <table style="margin-top:8px"><tr><th>Tips</th><th class="n">Lean</th><th class="n">Push at top</th></tr>
      ${Object.entries(s.tip).map(([k, t]) => `<tr><td>${k}${k === s.weakest ? " ·&nbsp;weakest" : ""}</td><td class="n">${num(t.tip_angle_deg)}°</td><td class="n">${num(t.push_at_top_kg)} kg</td></tr>`).join("")}
      </table>
      <p class="muted small">“Lean” is how far it can tilt before it falls; “push” is the sideways force at the very top that starts it tipping, with the brakes on. Footprint = everything touching the floor (casters at their centres).</p>
      <h3>Heaviest parts</h3>
      <table>${s.mass_breakdown.slice(0, 6).map((m) => `<tr class="click" data-sel="${esc(m.part)}"><td>${esc(m.name)}</td><td class="n">${num(m.mass_kg)} kg</td></tr>`).join("")}</table>`;
  }
  const comps = Object.values(d.components || {});
  const loads = comps.filter((c) => c.load).map((c) => `<div class="small">${esc(c.name)}: ${Object.entries(c.load).map(([k, v]) => `${esc(k.replace(/_kg$/, "").replace(/_/g, " "))} ${v} kg`).join(", ")}</div>`).join("");
  el.innerHTML = `<h3>Issues</h3>${issues}<h3>Stability</h3>${stab}${loads ? `<h3>Published load limits</h3>${loads}` : ""}`;
}

function renderAll() {
  renderPart(); renderParams(); renderCut(); renderCheck();
  fillBoardMaterials();
  const b = state.data.design.bounds.size;
  $("#overall").textContent = `Overall ${U.dims(b)} (W × D × H)  ·  grid ${U.getUnit() === "in" ? '4″ ≈ 100 mm' : "100 mm"}`;
  const n = state.data.design.issues.length;
  document.querySelector('[data-tab="check"]').textContent = n ? `Check (${n})` : "Check";
}

function showTab(t) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === t));
  document.querySelectorAll(".tab").forEach((el) => { el.hidden = el.id !== `tab-${t}`; });
  if (t === "ask") loadChat();
}

// ------------------------------------------------------------------ ask (Magpie Talk)
// The agent lives in Magpie Talk, on the design's page. This tab links there and shows what it will see.
async function loadChat() {
  const el = $("#tab-ask");
  const name = state.name;
  let p = state.page;
  try { p = await api(`/api/designs/${name}/page`); state.page = p; } catch { p = null; }
  if (name !== state.name) return;
  const sel = [...state.selected];
  const selTxt = sel.length ? `${sel.length} selected part${sel.length > 1 ? "s" : ""}: ${sel.slice(0, 4).map(esc).join(", ")}${sel.length > 4 ? "…" : ""}` : "nothing selected (click a part to say “this”)";
  const seen = `<p class="small muted">The agent sees the design <b>${esc(name)}</b> and your selection: ${selTxt}.</p>`;
  const brief = state.brief && state.brief.name === name ? `
    <p class="small muted">Your brief for this design. Paste it into the Talk:</p>
    <textarea id="askBrief" rows="5" readonly>${esc(state.brief.text)}</textarea>
    <div class="actions"><button id="askCopy" class="quiet">Copy brief</button></div>` : "";
  let body;
  if (p && p.generated_by) {
    body = `<p>This design is generated by <code>${esc(p.generated_by)}</code>, so the agent cannot edit it here. Open a Magpie ticket to change it.</p>`;
  } else if (!p || !p.talk_url) {
    body = `<p>${p && p.enabled === false ? "Magpie pages are off on this server." : "This design has no Magpie page yet."} The Talk opens from the page: it is made a few seconds after the design is first saved${p && p.error ? ` (last publish failed: ${esc(p.error)})` : ""}.</p>
      <div class="actions"><button id="askRetry">Check again</button></div>`;
  } else {
    body = `<p>Ask the agent in Magpie Talk, in a new tab. Try “make the base 650 deep”, “explain this”, “what will it cost?”.</p>
      <div class="actions"><a id="askTalk" class="btn" href="${esc(p.talk_url)}" target="_blank" rel="noopener">Talk about this design</a></div>
      ${seen}${brief}`;
  }
  el.innerHTML = `<div class="ask">${body}</div>`;
  $("#askRetry")?.addEventListener("click", loadChat);
  $("#askCopy")?.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(state.brief.text); status("brief copied"); } catch { $("#askBrief").select(); }
  });
}
$("#tab-cut").addEventListener("click", async (e) => {
  if (e.target.id !== "publishNow") return;
  e.target.disabled = true; e.target.textContent = "Publishing…";
  try {
    state.page = await api(`/api/designs/${state.name}/publish`, { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
    await refreshPageLink(); renderCut(); status("Magpie page updated");
  } catch (err) { showError(err.message); renderCut(); }
});
// ------------------------------------------------------------------ data
async function api(path, opts) {
  const r = await fetch(path, opts);
  const j = await r.json();
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
function showError(msg) {
  const e = $("#error");
  e.hidden = !msg;
  e.textContent = msg || "";
}
function status(t) { $("#status").textContent = t; }

function accept(data, msg) {
  state.data = data; state.mtime = data.mtime;
  if (state.layersFor !== state.name) { loadLayers(); state.layersFor = state.name; }  // per design
  showError(null);
  fillRooms();
  buildScene(); renderAll(); renderLayers();
  if (msg) status(msg);
}

async function refreshPageLink() {
  const a = $("#pageLink");
  try {
    const p = await api(`/api/designs/${state.name}/page`);
    state.page = p;
    a.hidden = !p.url;
    if (p.url) { a.href = p.url; a.title = p.error ? `Last publish failed: ${p.error}` : "Drawings, shopping list and cut list in Magpie"; }
    a.textContent = p.error ? "Magpie page (out of date)" : "Magpie page";
  } catch { a.hidden = true; }
}

async function loadDesign(name, { keepView = false } = {}) {
  try {
    const data = await api(`/api/designs/${name}`);
    const switched = state.name !== name;
    if (switched) { state.room = null; state.measures = []; state.mPending = null; }
    state.name = name;
    accept(data);
    if (switched) { refreshPageLink(); refreshOptions(); }
    if (!state.fitted || !keepView) { setView(state.view); state.fitted = true; }
    status(`loaded ${new Date().toLocaleTimeString()}`);
  } catch (err) {
    showError(`Could not load ${name}: ${err.message}`);
  }
}

let polls = 0;
async function refreshDesignList() {
  const list = await api("/api/designs");
  const sel = $("#design");
  if ([...sel.options].map((o) => o.value).join() === list.map((d) => d.name).join()) return;
  sel.innerHTML = list.map((d) => `<option value="${esc(d.name)}">${esc(d.title)}</option>`).join("");
  sel.value = state.name;
}
async function poll() {
  if (!state.name || drag) return;
  try {
    if (++polls % 5 === 0) await refreshDesignList();
    if (polls % 15 === 0) refreshPageLink();
    const { mtime } = await api(`/api/designs/${state.name}/mtime`);
    if (mtime !== state.mtime) {
      state.mtime = mtime;
      await loadDesign(state.name, { keepView: true });
      status(`updated ${new Date().toLocaleTimeString()}`);
    }
  } catch { /* server restarting */ }
}

// ------------------------------------------------------------------ new design
const slug = (t) => t.toLowerCase().normalize("NFKD").replace(/[\u0300-\u036f]/g, "")
  .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60);
async function openNew(copyFrom = "") {
  const list = await api("/api/designs");
  $("#ndFrom").innerHTML = `<option value="">a blank design (common plywood and timber ready)</option>` +
    list.map((d) => `<option value="${esc(d.name)}">a copy of ${esc(d.title)}</option>`).join("");
  for (const id of ["#ndTitle", "#ndName", "#ndAsk"]) $(id).value = "";
  $("#ndName").dataset.touched = "";
  $("#ndFrom").value = copyFrom;
  $("#newDlg").querySelector("h2").textContent = copyFrom ? "Duplicate design" : "New design";
  if (copyFrom) {
    const names = new Set(list.map((d) => d.name));
    const title = `${state.data.design.title} (copy)`;
    let name = slug(`${copyFrom}-copy`), k = 2;
    while (names.has(name)) name = slug(`${copyFrom}-copy-${k++}`);
    $("#ndTitle").value = title; $("#ndName").value = name; $("#ndName").dataset.touched = "1";
  }
  $("#ndPage").textContent = state.page?.enabled ? "A Magpie page with drawings, shopping list and cut list is made for it and kept up to date." : "";
  $("#newDlg").showModal();
  if (copyFrom) $("#ndTitle").select();
}
$("#newDesign").addEventListener("click", () => openNew());
$("#dupDesign").addEventListener("click", () => state.name && openNew(state.name));
$("#delDesign").addEventListener("click", async () => {
  if (!state.name) return;
  const name = state.name, title = state.data.design.title;
  try {
    const used = await api(`/api/designs/${name}/placed-in`);
    const warn = used.length ? `\n\nIt is placed in ${used.map((d) => `“${d.title}”`).join(", ")}; ${used.length > 1 ? "those show" : "that shows"} an error until you remove it there.` : "";
    if (!confirm(`Delete “${title}” for good?${warn}\n\nThe design, its undo history and its Magpie page are all deleted. This cannot be undone.`)) return;
    await api(`/api/designs/${name}/delete`, { method: "POST" });
    const list = await api("/api/designs");
    $("#design").innerHTML = list.map((d) => `<option value="${esc(d.name)}">${esc(d.title)}</option>`).join("");
    state.selected.clear(); state.fitted = false;
    if (!list.length) { state.name = null; showError("No designs left. Click New to start one."); return; }
    $("#design").value = list[0].name;
    try { localStorage.setItem("wp.design", list[0].name); } catch { /* private mode */ }
    await loadDesign(list[0].name);
    status(`deleted ${title}`);
  } catch (err) { showError(err.message); }
});
$("#ndTitle").addEventListener("input", () => { if (!$("#ndName").dataset.touched) $("#ndName").value = slug($("#ndTitle").value); });
$("#ndName").addEventListener("input", () => { $("#ndName").dataset.touched = "1"; });
$("#newDlg").addEventListener("close", async () => {
  if ($("#newDlg").returnValue !== "ok") return;
  const title = $("#ndTitle").value.trim();
  const name = $("#ndName").value.trim() || slug(title);
  const ask = $("#ndAsk").value.trim();
  if (!title || !name) return;
  try {
    await api("/api/designs", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, title, description: ask, copy_from: $("#ndFrom").value || null }),
    });
    const list = await api("/api/designs");
    $("#design").innerHTML = list.map((d) => `<option value="${esc(d.name)}">${esc(d.title)}</option>`).join("");
    $("#design").value = name;
    state.selected.clear(); state.fitted = false;
    try { localStorage.setItem("wp.design", name); } catch { /* private mode */ }
    await loadDesign(name);
    setTimeout(refreshPageLink, 4000);
    if (ask) {
      state.brief = { name, text: ask };
      showTab("ask");
    } else {
      status(`created ${title}: draw boards, add products, or ask the agent`);
    }
  } catch (err) { showError(err.message); }
});

// ------------------------------------------------------------------ events
document.querySelector(".views").addEventListener("click", (e) => { if (e.target.dataset.view) setView(e.target.dataset.view); });
document.querySelector(".tools").addEventListener("click", (e) => { if (e.target.dataset.tool) setTool(e.target.dataset.tool); });
document.querySelector(".tabs").addEventListener("click", (e) => { if (e.target.dataset.tab) showTab(e.target.dataset.tab); });
$("#panel").addEventListener("click", (e) => {
  const t = e.target.closest("[data-sel]");
  if (t && t.dataset.sel) select(t.dataset.sel);
});
$("#panel").addEventListener("keydown", async (e) => {
  const inp = e.target.closest("input[data-param]");
  if (!inp || e.key !== "Enter") return;
  const raw = inp.value.trim();
  let value;
  if (inp.dataset.unit === "mm") {
    const mm = U.parseLen(raw);
    value = mm != null ? Math.round(mm * 100) / 100 : raw;
  } else {
    value = raw !== "" && !Number.isNaN(Number(raw)) ? Number(raw) : raw;
  }
  try {
    const data = await api(`/api/designs/${state.name}/params`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: inp.dataset.param, value }),
    });
    accept(data, `${inp.dataset.param} = ${raw}`);
    showTab("params");
  } catch (err) { showError(err.message); }
});
$("#room").addEventListener("change", (e) => setRoom(e.target.value));
$("#moreBtn").addEventListener("click", () => {
  const bar = document.querySelector(".bar"), open = bar.classList.toggle("open");
  $("#moreBtn").setAttribute("aria-expanded", String(open));
});
$("#showRef").addEventListener("change", (e) => { state.showRef = e.target.checked; applyVisibility(); });
$("#showDims").addEventListener("change", (e) => { state.showDims = e.target.checked; });
$("#units").addEventListener("change", (e) => { U.setUnit(e.target.value); renderAll(); });
$("#snap").addEventListener("change", (e) => { state.snap = +e.target.value; tcontrols.setTranslationSnap(state.snap); });
$("#addProduct").addEventListener("click", openCatalog);
$("#addItem").addEventListener("click", openItem);
$("#zoneAdd").addEventListener("change", (e) => { const k = e.target.value; e.target.value = ""; if (k) openZone(k); });
$("#undo").addEventListener("click", async () => {
  try { accept(await api(`/api/designs/${state.name}/undo`, { method: "POST" }), "undone"); }
  catch (err) { status(err.message); }
});
$("#design").addEventListener("change", (e) => {
  state.selected.clear(); state.fitted = false;
  try { localStorage.setItem("wp.design", e.target.value); } catch { /* private mode */ }
  loadDesign(e.target.value);
  if (!$("#tab-ask").hidden) loadChat();
});
document.addEventListener("keydown", (e) => {
  if (e.target.closest("input, select, textarea, dialog")) return;
  if (e.key === "Escape") {
    if (board) { board = null; preview.visible = false; status("cancelled"); return; }
    if (state.measures.length || state.mPending) { clearMeasures(); status("measurements cleared"); return; }
    state.selected.clear(); selectionChanged();
  }
  const views = { 1: "persp", 2: "front", 3: "side", 4: "top" };
  if (views[e.key]) setView(views[e.key]);
  const tools = { v: "select", g: "move", s: "size", b: "board", m: "measure" };
  if (tools[e.key]) setTool(tools[e.key]);
  if (e.key === "f") fit();
  if ((e.key === "r" || e.key === "R") && !e.metaKey && !e.ctrlKey) turnSelection(e.shiftKey ? -90 : 90);
  if (e.key === "h" || e.key === "Home") setView(state.view);
  const arrows = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] }[e.key];
  if (arrows) {
    e.preventDefault(); tween = null;
    if (e.shiftKey) { if (arrows[0]) turn(arrows[0] * 10); else tilt(-arrows[1] * 6); }
    else pan(arrows[0] * 0.08, arrows[1] * 0.08);
  }
  if (e.key === "+" || e.key === "=") zoom(0.85);
  if (e.key === "-" || e.key === "_") zoom(1 / 0.85);
  if ((e.key === "Delete" || e.key === "Backspace") && state.selected.size === 1) $("#delPart")?.click();
  if ((e.metaKey || e.ctrlKey) && e.key === "z") { e.preventDefault(); $("#undo").click(); }
});
new ResizeObserver(resize).observe(canvas.parentElement);

function frame() {
  stepTween(performance.now());
  controls?.update();
  renderer.render(scene, camera);
  const { w, h } = size();
  octx.clearRect(0, 0, w, h);
  if (state.showDims && state.data) {
    const ds = [];
    if (state.view !== "persp" && !state.room) ds.push(...overallDims(state.view, state.data.design.bounds));
    if (state.room && state.view === "top") {
      const [x0, y0, x1, y1] = state.room.rect, z = state.room.z?.[0] ?? 0;
      ds.push({ a: [x0, y0, z], b: [x1, y0, z], dir: [0, -1, 0], off: 900, label: cm(x1 - x0) },
        { a: [x0, y0, z], b: [x0, y1, z], dir: [-1, 0, 0], off: 950, label: cm(y1 - y0) });
    }
    if (state.selected.size === 1) {
      const p = partById([...state.selected][0]);
      if (p) ds.push(...partDims(state.view, p, "#1ba1e2"));
    }
    drawDims(octx, camera, w, h, ds);
  }
  if (state.data) { drawRoomLabels(w, h); drawMeasures(w, h); }
  requestAnimationFrame(frame);
}

// handle for debugging and the UI smoke test (tests/ui_smoke.mjs)
window.wp = { setRoom, clearMeasures, gapWords, state, tcontrols, proxy, renderPart, get camera() { return camera; }, get controls() { return controls; }, setTool, select, fit, meshes: () => meshes };

initOptions({ state, api, status, showError });

(async function init() {
  $("#units").value = U.getUnit();
  try { $("#layersBody").hidden = localStorage.getItem("wp.layersOpen") !== "1"; } catch { /* private mode */ }
  const list = await api("/api/designs");
  const sel = $("#design");
  sel.innerHTML = list.map((d) => `<option value="${esc(d.name)}">${esc(d.title)}</option>`).join("");
  let saved = null;
  try { saved = localStorage.getItem("wp.design"); } catch { /* private mode */ }
  const start = qs.get("design") || (list.some((d) => d.name === saved) ? saved : list[0]?.name);
  if (!start) { showError("No designs yet. Click New to start one."); return; }
  sel.value = start;
  resize();
  await loadDesign(start);
  // holes (Manifold, WebAssembly) arrive a moment later; redraw when they do
  loadManifold().then((w) => { state.wasm = w; if (w && state.data) buildScene(); });
  if (qs.get("room")) setRoom(qs.get("room"));
  if (qs.get("select")) select(qs.get("select"));
  if (qs.get("tab")) showTab(qs.get("tab"));
  setInterval(poll, 1000);
  frame();
})();
