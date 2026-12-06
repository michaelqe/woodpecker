"""MCP tools for agents: read, explain, and edit designs. The viewer reloads on every write."""
from __future__ import annotations

import functools
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import catalog, cutlist, ikea, magpie, measure, options, render, rooms, store, zones
from .model import EPS, Design, DesignError
from .server import format_cutlist

INSTRUCTIONS = """\
Woodpecker is a woodworking / garage-building design tool. A design is a JSON file of
parametric parts; the human watches it in a 3D viewer that reloads on every change you make.

Every design has a Magpie page (when publishing is on): drawings from 5 angles, shopping
list, cut list, parameters and the tip check. It refreshes about 20 s after the design stops
changing; call wp_publish to refresh it at once and get its link, e.g. after a round of
edits or when the human asks for the page, pictures, materials or cut list. To start a
design from scratch, wp_create_design (no copy_from), then add materials and parts.

Model rules:
- Lengths in millimetres, angles in degrees. Axes: x = width (left->right), y = depth
  (front->back, front is y=0), z = up (floor is z=0).
- A part is a box with `size` [x, y, z] built from its local origin, placed so that origin
  sits at `at`. Values may be expressions over params ("base_w - 2 * ply"; sin/cos/tan/atan
  take degrees). Put anything the human might resize in a param.
- `shape: "gusset"` is a right-triangle knee brace; `leg` = side of the vertical leg
  (front/back/left/right), the horizontal leg is at the bottom.
- Round and shaped parts: `shape: "cylinder"` + `axis` (x|y|z, default z) fills `size` (round
  legs, dowels, posts, round tabletops: [d, d, length] along z); `shape: "sphere"` fills
  `size` (balls, finials); `shape: "prism"` + `axis` + `profile` [[u, v], ...] (a CONVEX
  outline in the other two axes, in order: x -> (y, z), y -> (x, z), z -> (x, y)) + `length`
  (brackets, chamfered blocks; split concave outlines into convex pieces). Volumes and
  weights use the true shape; the cut list marks them round / ball / profile.
- Cars and other things to check fit against are catalog items with `"reference": true`
  (vw-multivan-t61-2021, vw-golf-alltrack-2017): drawn solid, never in the cut list.
- `rotate`: {"axis": "x|y|z", "deg": ...} or a list of them, about world-aligned axes
  through the local origin (`at`), applied in order. Rotation about y by -30 tilts a
  board lying along +x up by 30 degrees. `at` is then NOT the bounding-box minimum.
- `ends`: {"start": deg, "end": deg} angled end cuts on a board lying along local x,
  tilting in the local x-z plane; positive = top edge shorter than the bottom at that end.
  For a board rising along +x (rotate y by -p), vertical (plumb) cuts are start = p and
  end = -p. The greenhouse design is a worked example (rafters, birdsmouth, ridge).
- `repeat`: {"count": n, "step": [dx, dy, dz]} or {"count": n, "axis": "y", "spacing": s}
  makes copies id[0]..id[n-1]. `mirror`: {"axis": "x", "about": v} adds mirrored copies
  (id~m). Joints may name the spec id to mean every copy.
- `component`: a catalog id (wp_catalog_search) instead of material/size: a bought product
  (IKEA KALLAX, BILLY, ...) drawn as its panels with ids like kallax/top. Its `at` is the
  product's min corner (x = width, y = depth, z = up) and it may be rotated about z.
  Respect the catalog's `construction` notes (honeycomb panels do not hold screws) and
  its published load limits. Never guess catalog numbers. For IKEA, use wp_ikea_search
  (live search of ikea.com) and wp_ikea_import (reads the product page and saves it to the
  catalog). For other makers, wp_catalog_add with numbers from the maker's page only, and
  list anything not published in `assumed`. Tell the human what an import had to assume.
- `design`: another design's name instead of material/size/component places that whole design
  here, live (the TV stand in the living room): edits to it show up here. `at` is where its
  bounding-box min corner goes; rotate/repeat/mirror work as usual. Its parts get ids like
  tv_stand/top, are not in this design's cut list (it is listed once, like a product) and
  cannot be resized here: change the placed design itself. A design cannot contain itself.
  To try a variation without touching the original, wp_create_design with copy_from.
- `cutouts`: [{"label", "at", "size"}] boxes cut from the part (local coords). A joint
  with `cut_into: [host ids]` cuts the joint's other parts out of the hosts (through-
  mortise, dado, birdsmouth notch). The viewer shows the holes; the cut list notes them.
- Materials may carry a `color` ("#rrggbb"); reference materials (site, cars, boundaries) use
  it to stay readable. A design with `"anchored": "<why>"` (carports, sheds, anything on
  footings) skips the tip check and shows that text instead.
- A design may set `"magpie_project": <id>` to put its Magpie page in another project
  (the house model `house` goes to House > Digital Twin). The house is generated by
  scripts/house_model.py from the traced plans: change the script and re-run it rather than
  editing that design with the tools: the tools refuse generated designs (house, garage-2car,
  carport-*, house-carport*) and name the script; ask for a Magpie ticket instead.
- Every part needs a plain-English `role`: what it does structurally. That is what you
  read back when the human asks "explain this". Add `notes` for build tips.
- Materials have a kind: sheet (plywood; thinnest side must equal thickness), lumber
  (two smallest sides must equal section), hardware (bought, counted in the hardware
  list), reference (shown but not built, e.g. the TV; give mass_kg for the tip check).
  Optional price_eur (+ price_source) on materials and hardware feeds the cost estimate;
  only use prices you looked up, with the source.
- Parts may only overlap if a joint lists both of them. Joints also carry the fasteners,
  which is how a bracket or connection gets explained.

Working loop:
0. In a Talk on a Magpie page, the page decides which design is meant: call wp_design_for_page
   with the page id first. That design is "this design". The live selection (wp_get_selection)
   only counts when it is a part of that design; if it is in another design, ignore it and do not
   ask about it. Without a page, "this design" is the one the selection is in.
1. "this" / "the selected part" means wp_get_selection. Use wp_explain_part to explain it.
2. Edit with the smallest tool (wp_set_param before wp_update_part before rewriting).
3. After edits, run wp_check: fix new warnings (overlaps, wrong stock sizes, floating
   parts) and report tip-stability changes when the shape or weight moved.
4. wp_cut_list gives the parts list, stock to buy (with sheet layouts), bought items,
   hardware and cost.
5. wp_undo reverts the last write if the human does not like a change.
Do not edit design files by hand while the viewer is open; use the tools (they validate
and keep undo history).

Distances: wp_measure(a, b) gives the clear gap between two parts in words and mm; use it, not
coordinates, to answer "how far is the island from the window counter". For a person standing
in a room (the house has rooms: wp_list_rooms), wp_export_images with room= gives the Top view
cropped to it in cm with its walls named in plain words; say which way is up from its `up` line.

A design may list `"hidden_groups": [...]`: part groups the viewer's Layers panel starts switched off (until the human sets their own).
Zones and small items (kitchens, rooms): a zone is a part spec with `"zone": "aisle|reach|door_swing|
keep_clear|person|stool"` instead of a material: drawn see-through, never in the cut list or the
shopping list, checked by wp_check in plain words. Add them with wp_add_zone (aisle between two
parts, reach of an adult 50 cm / child 35 cm, door swing from its hinge, keep-clear 30 cm around a
hob, a person or stool footprint), not by hand. Aisle targets: 90 cm for one cook, 120 cm for two
(Woodpecker defaults from HJ's brief, not a code; each message says so). The checks report a narrow
aisle, a door swing that hits a part, a part inside a keep-clear area and a person or stool that
overlaps a part. An item is `"item": true` with `size` and `at` (no material): a kettle or toaster
as a plain box, added with wp_add_item (`on` = the counter to stand it on). Sizes in
catalog/household/ are typical, not measured ("assumed"); tell the human so and ask for the real
size. Items are in Bought items only with a price_eur. wp_list_items gives front-to-back order
("the kettle is behind the bread machine"); the room picture labels each item with its depth.

Buried parts (pipes, cables): `"underground": true` on a part spec means z below 0 is intended, so
wp_check does not warn "goes below the floor". The house's outdoor services use it (generated).

Options: to try layouts side by side (kitchen A/B/C/D) do not stack copies by hand. wp_make_option(name,
label, note) copies the design (or any option of it) into a real design linked to its base
(`option_of`, `option_label`, `option_note`; titled "<design> · <label>"); change an option with the
normal tools on its own name. wp_list_options shows the set, the notes and which option each design that
places the base shows. wp_compare_options(name, with=[...], room=) gives 2-4 options' checks side by side
(aisle widths, zone conflicts, failed reach, other warnings, size) as table `rows`: quote it in a reply.
wp_publish_options writes the ONE Magpie page of the set (pictures, checks and note per option above Notes;
each rewrite is a page revision, so earlier versions are kept there, not as stacked images); options have no
pages of their own. wp_show_option(host, placed, option) makes a design that places another (the house places
the kitchen) show one of its options; generated designs are fine as hosts. Keep the human's label words.

Talking to people (replies in Magpie Talk or the viewer; the same rules as Magpie's design
talks): describe positions the way someone standing in the room would, e.g. "facing the
window, left to right", "in the corner by the door", "on the left, above the sink"; never
raw coordinates, mm triples or wall/object/part ids in a reply (use them in tool calls
only). Keep the person's own names for things ("the shelf", "Anna's desk") and do not
rename them. Say which way is up on every drawing you show or send, and do not mix up
"north is up" with "behind". Use cm when the person does (mm when they use mm, inches when
they use inches). Keep replies short and plain.
"""

mcp = MCPServer("woodpecker", instructions=INSTRUCTIONS)


def tool():
    """`mcp.tool()`, but a rejected edit (DesignError and other validation errors) becomes a
    ToolError, so the agent reads the reason instead of "Error executing tool ..."."""
    def deco(fn):
        @functools.wraps(fn)
        def run(*a, **kw):
            try:
                return fn(*a, **kw)
            except ToolError:
                raise
            except (ValueError, KeyError, FileNotFoundError) as e:  # DesignError is a ValueError
                msg = e.args[0] if isinstance(e, KeyError) and e.args else str(e)
                raise ToolError(str(msg) or type(e).__name__) from e
        return mcp.tool()(run)
    return deco


def _summary(d: Design) -> dict:
    st = cutlist.stability(d)
    return {
        "design": d.name,
        "issues": d.issues,
        "overall_mm": d.bounds(include_reference=False)["size"],
        "parts": len(d.parts),
        "tip_weakest": {"direction": st.get("weakest"),
                        **(st.get("tip", {}).get(st.get("weakest"), {}))} if st.get("tip") else None,
    }


def _touching(d: Design, part_id: str) -> list[dict]:
    a = d.part(part_id)
    out = []
    for b in d.parts:
        if b.id == a.id:
            continue
        gaps = [max(a.at[k], b.at[k]) - min(a.max[k], b.max[k]) for k in range(3)]
        if all(g <= EPS for g in gaps):
            out.append({"id": b.id, "name": b.name, "material": b.material})
    return out


@tool()
def wp_list_designs() -> list[dict]:
    """List design files (name, title)."""
    return [{"name": x["name"], "title": x["title"]} for x in store.list_designs()]


@tool()
def wp_get_design(name: str) -> dict:
    """The whole design: params (value + expression), materials, resolved parts, joints,
    hardware, overall bounds and issues. Also returns `raw`, the file as written."""
    d = store.load(name)
    return {**d.to_dict(geometry=False), "raw": d.raw}


@tool()
def wp_get_selection() -> dict:
    """What the human has selected in the viewer (click a part). Use for 'this' / 'that bracket'."""
    sel = store.get_selection()
    if not sel.get("design") or not sel.get("parts"):
        return {**sel, "note": "nothing selected; ask the human to click the part"}
    d = store.load(sel["design"])
    sel["details"] = [d.part(pid).to_dict(geometry=False) for pid in sel["parts"] if pid in {p.id for p in d.parts}]
    return sel


@tool()
def wp_explain_part(name: str, part_id: str) -> dict:
    """Everything needed to explain one part: its role and notes, material, size, the
    joints and fasteners it takes part in, and the parts it touches."""
    d = store.load(name)
    p = d.part(part_id)
    return {
        "part": p.to_dict(geometry=False),
        "material": d.raw.get("materials", {}).get(p.material, {}),
        "component": d.components.get(p.component) if p.component else None,
        "spec": next(x for x in d.raw["parts"] if x.get("id") == p.source),
        "joints": d.joints_for(part_id),
        "touching": _touching(d, part_id),
        "mass_kg": round(cutlist.part_mass(p, d.raw.get("materials", {})), 2),
    }


@tool()
def wp_set_param(name: str, param: str, value: Any, label: str | None = None,
                 notes: str | None = None) -> dict:
    """Set (or add) a param. `value` is a number in mm or an expression over other params."""
    return _summary(store.set_param(name, param, value, label, notes))


@tool()
def wp_remove_param(name: str, param: str) -> dict:
    """Remove a param (refused if something still uses it)."""
    return _summary(store.remove_param(name, param))


@tool()
def wp_update_part(name: str, part_id: str, fields: dict) -> dict:
    """Merge fields into a part, e.g. {"size": ["base_w", 600, "ply"]} or {"role": "..."}.
    A field set to null is removed. Renaming `id` updates the joints that use it."""
    return _summary(store.update_part(name, part_id, fields))


@tool()
def wp_add_part(name: str, part: dict, after: str | None = None) -> dict:
    """Add a part: {id, name, group, material, shape?, leg?, size, at, role, notes?, mass_kg?}."""
    return _summary(store.add_part(name, part, after))


@tool()
def wp_move_part(name: str, part_id: str, delta: list[float]) -> dict:
    """Move a part (and all its copies) by [dx, dy, dz] mm. Expressions are kept
    ("post_x" becomes "post_x + 40")."""
    d = store.load(name)
    return _summary(store.move_part(name, d.part(part_id).source if part_id not in
                                    {x.get("id") for x in d.raw["parts"]} else part_id, delta))


@tool()
def wp_remove_part(name: str, part_id: str) -> dict:
    """Remove a part (and drop it from joints)."""
    return _summary(store.remove_part(name, part_id))


@tool()
def wp_set_joint(name: str, joint: dict) -> dict:
    """Add or replace a joint by id: {id, type, parts: [...], fasteners, notes}."""
    return _summary(store.set_joint(name, joint))


@tool()
def wp_remove_joint(name: str, joint_id: str) -> dict:
    """Remove a joint by id."""
    return _summary(store.remove_joint(name, joint_id))


@tool()
def wp_set_material(name: str, material_id: str, spec: dict) -> dict:
    """Add or replace a material. Sheet: {name, kind:"sheet", thickness, stock:[l,w], density}.
    Lumber: {name, kind:"lumber", section:[a,b], stock_length, density}.
    Hardware/reference: {name, kind, mass_kg?, notes?}. Density is kg/m3."""
    return _summary(store.set_material(name, material_id, spec))


@tool()
def wp_set_hardware(name: str, items: list[dict]) -> dict:
    """Replace the loose hardware list (screws, bolts, glue): [{item, qty, notes?}]."""
    return _summary(store.set_hardware(name, items))


@tool()
def wp_set_meta(name: str, title: str | None = None, description: str | None = None) -> dict:
    """Change the design's title or description."""
    return _summary(store.set_meta(name, title, description))


@tool()
def wp_create_design(name: str, title: str, description: str = "", copy_from: str | None = None) -> dict:
    """Create a new design file (name: lowercase, digits, - and _). copy_from clones another."""
    return _summary(store.create(name, title, description, copy_from, created_by="agent"))


@tool()
def wp_undo(name: str) -> dict:
    """Revert the last change to a design (repeatable)."""
    return _summary(store.undo(name))


@tool()
def wp_check(name: str) -> dict:
    """Issues (overlaps, wrong stock sizes, parts below the floor, and for zones: an aisle narrower
    than its target, a door swing that hits a part, a part inside a keep-clear area, a person or
    stool that overlaps a part; each in plain words with cm) plus the tip check:
    centre of gravity, how far it can lean before it tips, and the push at the top that
    tips it, in each direction."""
    d = store.load(name)
    return {"issues": d.issues, "stability": cutlist.stability(d)}


@tool()
def wp_cut_list(name: str) -> dict:
    """Parts list: cut list grouped by identical pieces, stock to buy, and hardware.
    `text` is ready to show the human."""
    d = store.load(name)
    return {"text": format_cutlist(d), **cutlist.cut_list(d)}


@tool()
def wp_catalog_search(q: str = "") -> list[dict]:
    """Search the catalog of bought products (IKEA furniture etc.) by words in the name,
    brand, article number or category. Empty q lists everything."""
    return catalog.search(q)


@tool()
def wp_catalog_get(item_id: str) -> dict:
    """Full catalog entry: published size (mm, W x D x H), loads, price, source URL, panel
    recipe, what is assumed, and construction notes. Also the generated panels."""
    it = catalog.get(item_id)
    return {**it, "panels": catalog.generate(it, {})}


@tool()
def wp_catalog_add(item: dict) -> dict:
    """Add or replace a catalog product. Use only numbers published by the maker.
    Required: id (e.g. "ikea-hemnes-..."), brand, name, size [W, D, H] mm, url, retrieved
    (YYYY-MM-DD), geometry. Optional: article, category, price {amount, currency}, load
    {per_shelf_kg, top_kg, ...}, package_kg / mass_kg, material, construction (how to
    fasten to it), assumed [what is not published], color.
    geometry: {"generator": "cube_grid", "cols", "rows", "panel"} (KALLAX-style),
    {"generator": "carcass", "panel", "back", "shelves", "partitions", "plinth"}
    (BILLY/BESTÅ-style), {"generator": "table", "top", "leg"} (top on 4 legs), or
    {"generator": "block"} (a solid box), {"generator": "sofa", "arms", "arm_w", "seats",
    "seat_height", "seat_depth"} (one upholstered module), or {"generator": "assembly",
    "modules": [{"sub", "name", "size", "at", "geometry"}]} (modules, each with its own
    recipe, placed in one frame)."""
    return catalog.add(item)


@tool()
def wp_ikea_search(q: str) -> dict:
    """Search IKEA's products (country from WOODPECKER_IKEA_COUNTRY, default ee). Reads Woodpecker's
    local copy of IKEA's data first (IKEA blocks the server's address); asks IKEA's unofficial web
    endpoints only when the copy has nothing for the query. Returns article numbers, names, IKEA's size label (W x D x H),
    price, product URL, and `in_catalog` (local catalog id if already imported). Pass the
    article (or URL) to wp_ikea_import to use one in a design."""
    cc, lang = ikea.market()
    return {"market": f"{cc}/{lang}", "results": ikea.search(q)}


@tool()
def wp_ikea_import(ref: str, refresh: bool = False) -> dict:
    """Import one IKEA product into the local catalog from its product page: published
    width/depth/height, load limits, package weights, materials, price and notes. ref is
    an article number ("202.758.14"), item number or product URL. Internal structure (panel
    thickness, shelves) is guessed by product type and listed in `assumed`; refine it with
    wp_catalog_add if the human measures. Products already in the catalog are kept as they are,
    unless refresh=true (fetch again and replace it, e.g. to pick up better geometry). Sofas and
    other combinations are built from the modules IKEA lists, each at its published size (a
    chaise section next to a 3-seat frame, with arms, cushions and feet), not as a box; add
    options {"flip": true} to a part to put the chaise on the other side.
    Returns the catalog id to use as a part's `component`."""
    return ikea.import_product(ref, refresh)


@tool()
def wp_list_rooms(name: str) -> list[dict]:
    """The rooms of a design (the house has them) with how their walls are called in plain words,
    as seen in the Top view (left, right, top, bottom of the page). Empty for ordinary designs."""
    d = store.load(name)
    return [{"id": r["id"], "name": r.get("name"), "label": r.get("label"), "size_cm": [
        (r["rect"][2] - r["rect"][0]) / 10, (r["rect"][3] - r["rect"][1]) / 10],
        "walls": r.get("walls") or {}, "marks": r.get("marks") or [], "up": rooms.orientation(r)}
        for r in d.raw.get("rooms", [])]


@tool()
def wp_measure(name: str, a: str, b: str) -> dict:
    """The clear distance between two parts, in words and mm: "105 cm between Island and Window
    counter (left to right)". a and b are part ids or names ("island", "fridge"); a name shared
    by several parts uses the closest pair. gap_mm gives the empty space along x, y and z (0 where
    they overlap along that axis). This is a gap between edges, not centre to centre. Use it
    for "how far is X from Y" instead of working it out from coordinates."""
    return measure.gap(store.load(name), a, b)


@tool()
def wp_add_zone(name: str, kind: str, label: str | None = None, at: list[float] | None = None,
                size: list[float] | None = None, between: list[str] | None = None,
                of: str | None = None, people: int | None = None, min_mm: float | None = None,
                who: str | None = None, reach_mm: float | None = None, margin_mm: float | None = None,
                sides: list[str] | None = None, hinge: list[float] | None = None,
                width_mm: float | None = None, direction_deg: float = 0.0, sweep_deg: float = 90.0,
                height_mm: float | None = None, z: float | None = None) -> dict:
    """Quick-add a zone: a see-through area that is never built or bought, checked by wp_check.
    All lengths mm. kind:
    - aisle: between=[a, b] (two parts facing each other: the aisle fills the gap) or at=[x, y]
      + size=[width, depth]; people 1 (target 90 cm) or 2 (120 cm), or min_mm. wp_check says
      "Aisle ... is 105 cm wide, but 120 cm is wanted for two people (source)".
    - reach: at=[x, y] where the person stands; who "adult" (50 cm) or "child" (35 cm), or reach_mm.
    - door_swing: hinge=[x, y], width_mm (800), direction_deg (where the closed door points in the
      Top view, 0 = right, 90 = up the page), sweep_deg (90), height_mm, of=the door's own part
      (fridge, oven: it is not counted as hit). wp_check reports parts the swing hits.
    - keep_clear: of=<part> (a hob), margin_mm (300), sides (default left, right, front); wp_check
      reports parts inside it.
    - person | stool: at=[x, y] centre of the footprint, optional size=[w, d, h]; wp_check says
      when it overlaps a part ("does a stool fit there").
    Edit the result with wp_update_part (its id is in the reply as `added`)."""
    opts = dict(label=label, at=at, size=size, between=between, of=of, people=people, min_mm=min_mm,
                who=who, reach_mm=reach_mm, margin_mm=margin_mm, sides=sides, hinge=hinge,
                width_mm=width_mm, direction_deg=direction_deg, sweep_deg=sweep_deg,
                height_mm=height_mm, z=z)
    d = store.add_zone(name, kind, **{k: v for k, v in opts.items() if v is not None})
    return {**_summary(d), "added": store.read_raw(name)["parts"][-1]["id"]}


@tool()
def wp_add_item(name: str, label: str, size_mm: list[float], at: list[float] | None = None,
                on: str | None = None, price_eur: float | None = None,
                typical: bool = False) -> dict:
    """Quick-add a small item (kettle, toaster, bread machine, dish drainer, spice rack) as a plain
    box: size_mm = [width, depth, height]. Put it with at=[x, y, z] (its min corner) or `on` = a
    part to stand it on the middle of (the counter). typical=true marks a size you guessed (the
    catalog/household/ folder has typical sizes: wp_catalog_search household). It is listed in
    Bought items only if you give price_eur."""
    d = store.add_item(name, label, size_mm, at=at, on=on, price_eur=price_eur, typical=typical)
    return {**_summary(d), "added": store.read_raw(name)["parts"][-1]["id"]}


@tool()
def wp_list_items(name: str, room: str | None = None) -> dict:
    """Small items in front-to-back order, seen from the front (y = 0; with room=, from the bottom
    of that room's Top picture): how far each is from the front, its depth and height, and which
    items stand in front of it ("behind Bread machine"). Use it for "is the kettle behind the
    bread machine"."""
    d = store.load(name)
    return zones.item_order(d, rooms.find(d.raw, room) if room else None)


@tool()
def wp_make_option(name: str, label: str, note: str = "", copy_from: str | None = None) -> dict:
    """Make a named option of a design: a real design copied from `copy_from` (default: `name`; either
    can be the base or any option of its set), linked to the base. label is short ("A one beside, one
    across"); note is a line about the idea. Returns the new option's name; edit it with the usual tools."""
    return options.make(name, label, note, copy_from)


@tool()
def wp_list_options(name: str) -> dict:
    """The option set `name` belongs to: the base design (label "Original") and its options with label
    and note, which design shows which option where it places the base (`shown_in`), and the set's
    Magpie page."""
    s = options.list_options(name)
    return {**s, "page": magpie.options_info(s["base"])}


@tool()
def wp_set_option(name: str, label: str | None = None, note: str | None = None) -> dict:
    """Change an option's label and/or its note (the base design can have a note too)."""
    return options.set_option(name, label, note)


@tool()
def wp_compare_options(name: str, with_options: list[str] | None = None, room: str | None = None) -> dict:
    """Compare 2-4 options of one set (default: the base and its first options): per option the label,
    note, aisle widths against their targets, zone conflicts, failed reach (items outside every reach
    zone), other warnings and overall size, plus `rows` (one per check, one cell per option) for a table.
    room= checks that the room exists in each option (the viewer and page crop to it)."""
    names = with_options or [o["name"] for o in options.list_options(name)["options"]][:options.MAX_COMPARE]
    return options.compare(names, room)


@tool()
def wp_publish_options(name: str, room: str | None = None) -> dict:
    """Create or refresh the Magpie page of the option set `name` belongs to (comparison table, then
    each option's pictures, checks and note). room= crops the Top pictures to a room. Anything written
    under the page's Notes heading is kept; earlier versions stay as the page's revisions."""
    return magpie.publish_options(name, room=room)


@tool()
def wp_show_option(host: str, placed: str, option: str) -> dict:
    """Make design `host` show `option` (an option of `placed`) where it places the design `placed`;
    option == placed puts the original back. e.g. host house, placed kitchen, option kitchen-b."""
    return options.show(host, placed, option)


@tool()
def wp_design_for_page(page_id: int) -> dict:
    """Which design a Magpie page belongs to. In a Talk on a design's page, call this first:
    that design is "this design" (the live selection only counts when it is in that design)."""
    design = magpie.design_for_page(page_id)
    if not design:
        raise ToolError(f"no design has Magpie page {page_id}; wp_list_designs shows the designs")
    return {"design": design, "page_id": page_id}


@tool()
def wp_publish(name: str) -> dict:
    """Create or refresh the design's Magpie page now (drawings from 5 angles, shopping
    list, cut list, parameters, tip check). Returns the page link. Anything people wrote
    under the page's Notes heading is kept."""
    return magpie.publish(name)


@tool()
def wp_export_images(name: str, views: list[str] | None = None, room: str | None = None,
                     labels: bool = True) -> dict:
    """Render PNG drawings of a design and save them under .woodpecker/exports/<name>/.
    views: any of 3d, 3d-back, front, side, top (default all). Front/side/top are flat
    scale views with overall dimensions. Returns the file paths (and the Magpie page link,
    where the same pictures are published).
    room: a room of the design (id, name or label; wp_list_rooms) gives ONE picture instead: the
    Top view cropped to that room, in cm, with its walls named in plain words ("window wall",
    "fridge wall", "doorway") when labels is true, and a line saying which way is up. Use it
    when the person is standing in the room."""
    d = store.load(name)
    out_dir = store.STATE / "exports" / name
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {}
    if room:
        r = rooms.find(d.raw, room)
        f = out_dir / f"{name}-room-{r['id']}.png"
        f.write_bytes(render.render(d, "top", room=r, labels=labels))
        return {"files": {f"room:{r['id']}": str(f)}, "up": rooms.orientation(r), "page": magpie.info(name)}
    for v in views or list(render.VIEWS):
        if v not in render.VIEWS:
            raise DesignError(f"unknown view {v!r}; use {', '.join(render.VIEWS)}")
        f = out_dir / f"{name}-{v}.png"
        f.write_bytes(render.render(d, v))
        files[v] = str(f)
    return {"files": files, "page": magpie.info(name)}


def main():
    mcp.run()


if __name__ == "__main__":
    main()
