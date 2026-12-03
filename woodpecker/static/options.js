// Options: named variants of a design (header menu), and the side-by-side compare dialog.
// app.js passes what it owns (state, api, helpers); the server does the work (/api/designs/<n>/options...).
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const post = (body) => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
const VIEW_OF = { persp: "3d", front: "front", side: "side", top: "top" };   // the viewer's camera -> a picture view

let ctx, set = null, placed = [];

export function initOptions(c) {
  ctx = c;
  $("#options").addEventListener("change", onMenu);
  $("#optDlg").addEventListener("close", onNewClosed);
  $("#cmpView").addEventListener("change", drawCompare);
  $("#cmpRoom").addEventListener("change", drawCompare);
  $("#cmpPick").addEventListener("change", drawCompare);
  $("#cmpPublish").addEventListener("click", publishPage);
  $("#cmpClose").addEventListener("click", () => $("#cmpDlg").close());
}

export async function refreshOptions() {
  const sel = $("#options"), name = ctx.state.name;
  if (!name) return;
  try {
    [set, placed] = await Promise.all([ctx.api(`/api/designs/${name}/options`), ctx.api(`/api/designs/${name}/placed-options`)]);
  } catch { return; }
  const o = (v, t, extra = "") => `<option value="${esc(v)}"${extra}>${esc(t)}</option>`;
  const here = set.options.map((x) => o(x.name, `${x.is_base ? "" : "· "}${x.label}`)).join("");
  const shows = placed.map((p) => `<optgroup label="Show in ${esc(ctx.state.data?.design?.title || name)}: ${esc(p.placed)}">` +
    p.options.map((x) => o(`show:${p.placed}:${x.name}`, `${p.shows === x.name ? "✓ " : ""}${x.label}`)).join("") + "</optgroup>").join("");
  sel.innerHTML = o("", `Options${set.options.length > 1 ? ` (${set.options.length})` : ""}`, " disabled hidden") +
    `<optgroup label="Switch to">${here}</optgroup>${shows}` +
    `<optgroup label="Do">${o("__new", "+ New option (copy of this)…")}${set.options.length > 1 ? o("__compare", "Compare…") : ""}` +
    (set.options.length > 1 ? o("__publish", "Publish the set’s Magpie page") : "") + "</optgroup>";
  sel.value = "";
  sel.title = set.options.length > 1 ? `Options of ${set.base}: ${set.options.map((x) => x.label).join(", ")}` : "Make named variants of this design and compare them";
}

async function onMenu(e) {
  const v = e.target.value;
  e.target.value = "";
  if (v === "__new") return openNew();
  if (v === "__compare") return openCompare();
  if (v === "__publish") return publishPage();
  if (v.startsWith("show:")) {
    const [, pl, opt] = v.split(":");
    try { await ctx.api(`/api/designs/${ctx.state.name}/show-option`, post({ placed: pl, option: opt })); ctx.status(`showing ${opt} for ${pl}`); await refreshOptions(); }
    catch (err) { ctx.showError(err.message); }
    return;
  }
  if (v && v !== ctx.state.name) { $("#design").value = v; $("#design").dispatchEvent(new Event("change")); }
}

function openNew() {
  $("#optLabel").value = ""; $("#optNote").value = "";
  $("#optFrom").textContent = ctx.state.data.design.title;
  $("#optDlg").showModal();
  $("#optLabel").focus();
}
async function onNewClosed() {
  if ($("#optDlg").returnValue !== "ok") return;
  const label = $("#optLabel").value.trim(), note = $("#optNote").value.trim();
  if (!label) return;
  try {
    const r = await ctx.api(`/api/designs/${ctx.state.name}/options`, post({ label, note }));
    const list = await ctx.api("/api/designs");
    $("#design").innerHTML = list.map((d) => `<option value="${esc(d.name)}">${esc(d.title)}</option>`).join("");
    $("#design").value = r.option.name;
    $("#design").dispatchEvent(new Event("change"));
    ctx.status(`option “${label}” made: a copy you can change; the original stays as it is`);
  } catch (err) { ctx.showError(err.message); }
}

// ---- compare: 2-4 options, one picture each with the same view (and room), checks table underneath
async function openCompare() {
  const s = set;
  $("#cmpPick").innerHTML = s.options.map((x, i) =>
    `<label><input type="checkbox" value="${esc(x.name)}" ${i < Math.min(4, s.options.length) && (x.name === ctx.state.name || i < 2) ? "checked" : ""}> ${esc(x.label)}</label>`).join("");
  const rooms = ctx.state.data.design.rooms || [];
  $("#cmpRoom").innerHTML = `<option value="">whole design</option>` + rooms.map((r) => `<option value="${esc(r.id)}">${esc(r.label || r.name || r.id)}</option>`).join("");
  $("#cmpRoom").hidden = !rooms.length;
  $("#cmpRoom").value = ctx.state.room?.id || "";
  $("#cmpView").value = ctx.state.room ? "top" : (VIEW_OF[ctx.state.view] || "3d");
  $("#cmpTitle").textContent = `Compare options of ${esc(s.base)}`.replace(/&amp;/g, "&");
  $("#cmpDlg").showModal();
  drawCompare();
}
function picked() {
  const boxes = [...$("#cmpPick").querySelectorAll("input:checked")];
  if (boxes.length > 4) boxes.slice(4).forEach((b) => { b.checked = false; });
  return boxes.slice(0, 4).map((b) => b.value);
}
async function drawCompare() {
  const names = picked(), room = $("#cmpRoom").value, view = $("#cmpView").value, grid = $("#cmpGrid"), tbl = $("#cmpTable");
  if (names.length < 2) { grid.innerHTML = ""; tbl.innerHTML = `<p class="muted">Tick two to four options.</p>`; return; }
  const q = room ? `?room=${encodeURIComponent(room)}&labels=1` : "";
  grid.style.gridTemplateColumns = `repeat(${names.length > 2 ? 2 : names.length}, 1fr)`;
  try {
    const d = await ctx.api(`/api/designs/${set.base}/compare?with=${names.join(",")}${room ? `&room=${encodeURIComponent(room)}` : ""}`);
    grid.innerHTML = d.options.map((o) => `<figure><figcaption><b>${esc(o.label)}</b>${o.note ? `<br><span class="muted">${esc(o.note)}</span>` : ""}</figcaption>
      <img alt="${esc(o.label)}" src="/api/designs/${esc(o.name)}/render/${room ? "top" : view}${q}${q ? "&" : "?"}t=${Date.now()}"></figure>`).join("");
    tbl.innerHTML = `<table><thead><tr><th>Check</th>${d.options.map((o) => `<th>${esc(o.label)}</th>`).join("")}</tr></thead><tbody>` +
      d.rows.map((r) => `<tr><td>${esc(r.check)}</td>${r.cells.map((c, i) => `<td class="${r.ok[i] ? "" : "bad"}">${esc(c)}</td>`).join("")}</tr>`).join("") + "</tbody></table>";
  } catch (err) { tbl.innerHTML = `<p class="bad">${esc(err.message)}</p>`; }
}
async function publishPage() {
  try {
    const room = $("#cmpDlg").open ? $("#cmpRoom").value : (ctx.state.room?.id || "");
    ctx.status("publishing the option set…");
    const p = await ctx.api(`/api/designs/${ctx.state.name}/options/publish`, post({ room }));
    await refreshOptions();
    ctx.status("option page updated");
    if (p.url) window.open(p.url, "_blank", "noopener");
  } catch (err) { ctx.showError(err.message); }
}
