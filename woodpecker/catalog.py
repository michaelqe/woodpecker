"""Catalog of bought products (IKEA furniture, etc.) that designs can drop in as components.

Each product is one JSON file under catalog/<brand>/<id>.json holding the dimensions
the maker publishes (with source URL and date) plus a `geometry` recipe that turns
those dimensions into panels for the viewer, the tip check and the overlap check.
Anything the maker does not publish (panel thickness, usually) is listed in
`assumed` so the viewer and the agent can say so.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .model_errors import DesignError

REQUIRED = ("id", "brand", "name", "size", "geometry", "url", "retrieved")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,79}$")


def catalog_dir() -> Path:
    from . import store  # late import: store owns ROOT (tests repoint it)
    return store.ROOT / "catalog"


def all_items() -> dict[str, dict]:
    out = {}
    d = catalog_dir()
    if not d.exists():
        return out
    for f in sorted(d.rglob("*.json")):
        try:
            item = json.loads(f.read_text())
        except json.JSONDecodeError:
            continue
        out[item.get("id", f.stem)] = item
    return out


def get(item_id: str) -> dict:
    items = all_items()
    if item_id not in items:
        raise DesignError(f"no catalog item {item_id!r}")
    return items[item_id]


def search(q: str = "") -> list[dict]:
    terms = [t for t in re.split(r"\W+", q.lower()) if t]
    out = []
    for it in all_items().values():
        hay = " ".join(str(it.get(k, "")) for k in ("id", "brand", "name", "article", "category")).lower()
        if all(t in hay for t in terms):
            out.append(summary(it))
    return out


def by_article(article: str) -> str | None:
    """Catalog id of the item with this maker's article number, if any."""
    a = article.replace(".", "")
    for it in all_items().values():
        if str(it.get("article", "")).replace(".", "") == a:
            return it["id"]
    return None


def summary(it: dict) -> dict:
    return {
        "id": it["id"], "brand": it.get("brand"), "name": it.get("name"),
        "article": it.get("article"), "size_mm": it.get("size"),
        "price": it.get("price"), "load": it.get("load"), "url": it.get("url"),
        "category": it.get("category"), "assumed": it.get("assumed", []),
    }


def add(item: dict) -> dict:
    missing = [k for k in REQUIRED if k not in item]
    if missing:
        raise DesignError(f"catalog item needs {', '.join(missing)}")
    if not _ID.match(item["id"]):
        raise DesignError("catalog id: lowercase letters, digits and dashes")
    generate(item, {})  # validates the geometry recipe
    brand = re.sub(r"[^a-z0-9-]", "-", item["brand"].lower())
    path = catalog_dir() / brand / f"{item['id']}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(item, indent=2, ensure_ascii=False) + "\n")
    return summary(item)


def mass_kg(item: dict) -> tuple[float | None, str]:
    if item.get("mass_kg") is not None:
        return float(item["mass_kg"]), "product weight"
    if item.get("package_kg") is not None:
        return float(item["package_kg"]), "package weight (product is a little lighter)"
    return None, "unknown"


# ---------------------------------------------------------------- generators

def generate(item: dict, options: dict) -> list[dict]:
    """Panels in the product's own frame: x = width, y = depth (front y=0), z = up."""
    geo = {**item["geometry"], **(options or {})}
    W, D, H = (float(v) for v in item["size"])
    gen = geo.get("generator")
    if gen == "cube_grid":
        return _cube_grid(W, D, H, int(geo["cols"]), int(geo["rows"]), float(geo["panel"]),
                          float(geo.get("back", 0)))
    if gen == "carcass":
        return _carcass(W, D, H, float(geo["panel"]), float(geo.get("back", 0)),
                        int(geo.get("shelves", 0)), int(geo.get("partitions", 0)),
                        float(geo.get("plinth", 0)))
    if gen == "table":
        return _table(W, D, H, float(geo.get("top", 40)), float(geo.get("leg", 50)))
    if gen == "vehicle":
        return _vehicle(W, D, H, geo)
    if gen == "sofa":
        return _sofa(W, D, H, geo, item.get("color"))
    if gen == "assembly":
        return _assembly(item, geo)
    if gen == "block":
        return [_p("body", "Body", [W, D, H], [0, 0, 0])]
    raise DesignError(f"catalog {item.get('id')}: unknown generator {gen!r}")


def _p(sub, name, size, at):
    if min(size) <= 0:
        raise DesignError(f"catalog panel {sub} has non-positive size {size}")
    return {"sub": sub, "name": name, "size": [round(s, 2) for s in size], "at": [round(a, 2) for a in at]}


def _cube_grid(W, D, H, cols, rows, t, back):
    """KALLAX-style: frame, full-width shelves, dividers between shelves, all one thickness."""
    d = D - back
    cw = (W - (cols + 1) * t) / cols
    ch = (H - (rows + 1) * t) / rows
    parts = [
        _p("bottom", "Bottom", [W, d, t], [0, 0, 0]),
        _p("top", "Top", [W, d, t], [0, 0, H - t]),
        _p("side_l", "Left side", [t, d, H - 2 * t], [0, 0, t]),
        _p("side_r", "Right side", [t, d, H - 2 * t], [W - t, 0, t]),
    ]
    for r in range(1, rows):
        parts.append(_p(f"shelf_{r}", f"Shelf {r}", [W - 2 * t, d, t], [t, 0, r * (ch + t)]))
    for c in range(1, cols):
        x = c * (cw + t)
        for r in range(rows):
            parts.append(_p(f"div_{c}_{r}", f"Divider {c}", [t, d, ch], [x, 0, t + r * (ch + t)]))
    if back:
        parts.append(_p("back", "Back", [W, back, H], [0, d, 0]))
    return parts


def _carcass(W, D, H, t, back, shelves, partitions, plinth):
    """BILLY/BESTÅ/EKET-style box: full-height sides, top and bottom between them."""
    d = D - back
    iw = W - 2 * t
    parts = [
        _p("side_l", "Left side", [t, d, H], [0, 0, 0]),
        _p("side_r", "Right side", [t, d, H], [W - t, 0, 0]),
        _p("top", "Top", [iw, d, t], [t, 0, H - t]),
        _p("bottom", "Bottom", [iw, d, t], [t, 0, plinth]),
    ]
    if plinth:
        parts.append(_p("plinth", "Plinth", [iw, t, plinth], [t, 0, 0]))
    if back:
        parts.append(_p("back", "Back", [W, back, H], [0, d, 0]))
    bays = partitions + 1
    bw = (iw - partitions * t) / bays
    z0, z1 = plinth + t, H - t
    for k in range(1, partitions + 1):
        parts.append(_p(f"partition_{k}", f"Partition {k}", [t, d, z1 - z0], [t + k * bw + (k - 1) * t, 0, z0]))
    gap = (z1 - z0 - shelves * t) / (shelves + 1)
    for s in range(1, shelves + 1):
        z = z0 + s * gap + (s - 1) * t
        for b in range(bays):
            x = t + b * (bw + t)
            parts.append(_p(f"shelf_{s}_{b}", f"Shelf {s}", [bw, d, t], [x, 0, z]))
    return parts


def _table(W, D, H, top, leg):
    """Top on four square legs at the corners."""
    parts = [_p("top", "Top", [W, D, top], [0, 0, H - top])]
    for sub, name, x, y in (("leg_fl", "Leg, front left", 0, 0), ("leg_fr", "Leg, front right", W - leg, 0),
                            ("leg_bl", "Leg, back left", 0, D - leg), ("leg_br", "Leg, back right", W - leg, D - leg)):
        parts.append(_p(sub, name, [leg, leg, H - top], [x, y, 0]))
    return parts


def _vehicle(W, L, H, v):
    """A car or van to check fit in carports and garages: x = width, y = length with the
    front bumper at y = 0, z = up. Built from convex pieces: lower body and cabin (side
    profiles extruded across the width), glass, mirrors and round wheels.

    v: wheelbase, front_overhang, wheel_dia, tyre_w, clearance (ground clearance), and shape
    numbers in mm (optional: rim_color, tyre_color, sunroof = [y_start, y_end] of a glass roof panel): bonnet_h (top of the bonnet at the front), belt_h (window
    line), windscreen_base (y where the bonnet meets the glass), windscreen_top (y where the
    glass meets the roof), roof_end (y where the roof starts to fall at the back), tail_h
    (height of the rear edge of the roof line drop), tumblehome (how much narrower the cabin is
    each side), mirror_w (overall width over the mirrors), body_color, glass_color.
    """
    wb, fo = float(v["wheelbase"]), float(v["front_overhang"])
    wd, tw = float(v.get("wheel_dia", 650)), float(v.get("tyre_w", 215))
    gc = float(v.get("clearance", 150))
    bonnet = float(v["bonnet_h"])
    belt = float(v["belt_h"])
    ws0, ws1 = float(v["windscreen_base"]), float(v["windscreen_top"])
    roof_end, tail = float(v["roof_end"]), float(v.get("tail_h", belt))
    th = float(v.get("tumblehome", 70))
    body_c, glass_c = v.get("body_color", "#c4c8cc"), v.get("glass_color", "#2b3a48")
    sill = gc + 0.55 * (wd / 2)  # body bottom between the wheels is lower; keep it simple
    nose = float(v.get("nose", 120))      # rounding at the bumper corners
    parts = []

    def piece(sub, name, profile, x0, width, color):
        parts.append({"sub": sub, "name": name, "shape": "prism", "axis": "x",
                      "profile": [[round(a, 1), round(b, 1)] for a, b in profile],
                      "length": round(width, 1), "at": [round(x0, 1), 0, 0], "color": color})

    # lower body: bumper to bumper, ground clearance to the belt line, bonnet sloping up to the glass
    piece("body", "Body", [(0, gc + nose), (nose, gc), (L - nose, gc), (L, gc + nose), (L, belt),
                           (ws0, belt), (nose * 0.5, bonnet), (0, bonnet - nose * 0.6)], 0, W, body_c)
    # cabin: from the windscreen base over the roof to the tail, a little narrower
    cab = [(ws0, belt), (L - 10, belt), (L - 10, tail), (roof_end, H), (ws1, H)]
    piece("cabin", "Cabin and roof", cab, th, W - 2 * th, body_c)
    # glass: windscreen and side windows, a slim layer just proud of the cabin
    def front_y(z):  # the cabin's sloping front face
        return ws0 + (ws1 - ws0) * (z - belt) / (H - belt)
    zb, zt = belt + 20, H - 35
    piece("windscreen", "Windscreen", [(front_y(zb) - 12, zb), (front_y(zb) + 3, zb),
                                       (front_y(zt) + 3, zt), (front_y(zt) - 12, zt)], th + 40, W - 2 * th - 80, glass_c)
    side = [(ws0 + (ws1 - ws0) * 0.35, belt + 40), (min(L - 60, roof_end + (L - roof_end) * 0.5), belt + 40),
            (roof_end - 30, H - 70), (ws1 + 40, H - 70)]
    from .geometry import is_convex
    if is_convex(side):
        piece("window_l", "Side windows, left", side, th - 8, 10, glass_c)
        piece("window_r", "Side windows, right", side, W - th - 2, 10, glass_c)
    # sunroof: a glass panel set into the roof (its top 1 mm proud so it shows)
    if v.get("sunroof"):
        s0, s1 = (float(a) for a in v["sunroof"])
        inset = th + 140
        parts.append({"sub": "sunroof", "name": "Sunroof", "size": [round(W - 2 * inset, 1), round(s1 - s0, 1), 11],
                      "at": [round(inset, 1), round(s0, 1), round(H - 10, 1)], "color": glass_c})
    # mirrors
    mw = (float(v.get("mirror_w", W + 300)) - W) / 2
    if mw > 20:
        for side_, x in (("l", -mw), ("r", W)):
            parts.append({"sub": f"mirror_{side_}", "name": "Mirror", "size": [round(mw, 1), 90, 130],
                          "at": [round(x, 1), round(ws0 + 60, 1), round(belt - 20, 1)], "color": body_c})
    # wheels: tyres with a lighter hub
    for axle, y in (("front", fo), ("rear", fo + wb)):
        for side_, x in (("l", 0), ("r", W - tw)):
            parts.append({"sub": f"tyre_{axle}_{side_}", "name": f"Wheel, {axle}", "shape": "cylinder", "axis": "x",
                          "size": [tw, wd, wd], "at": [x - (8 if side_ == "l" else -8), round(y - wd / 2, 1), 0],
                          "color": v.get("tyre_color", "#1d1f21")})
            hub = wd * 0.62
            hx = x - 14 if side_ == "l" else x + tw - 2
            parts.append({"sub": f"rim_{axle}_{side_}", "name": f"Rim, {axle}", "shape": "cylinder", "axis": "x",
                          "size": [16, round(hub, 1), round(hub, 1)],
                          "at": [round(hx, 1), round(y - hub / 2, 1), round((wd - hub) / 2, 1)],
                          "color": v.get("rim_color", "#9aa0a6")})
    del sill
    return parts


# ---------------------------------------------------------------- seating

def _mix(hex_color: str | None, k: float) -> str | None:
    """Lighten (k > 0) or darken (k < 0) a #rrggbb colour."""
    if not hex_color or not re.match(r"^#[0-9a-fA-F]{6}$", hex_color):
        return None
    rgb = [int(hex_color[i:i + 2], 16) for i in (1, 3, 5)]
    target = 255 if k > 0 else 0
    return "#" + "".join(f"{round(c + (target - c) * abs(k)):02x}" for c in rgb)


def _prism_x(sub, name, profile, x0, length, color=None):
    """Convex (y, z) profile extruded along x from x0."""
    p = {"sub": sub, "name": name, "shape": "prism", "axis": "x",
         "profile": [[round(a, 1), round(b, 1)] for a, b in profile],
         "length": round(length, 1), "at": [round(x0, 1), 0, 0]}
    if length <= 0:
        raise DesignError(f"catalog panel {sub} has non-positive length")
    if color:
        p["color"] = color
    return p


def _sofa(W, D, H, g, color):
    """One upholstered seating module (sofa, armchair, chaise section) as separate pieces: feet,
    base, arms, deck, back frame, seat cushions and reclined back cushions. x = width, y = depth
    (front y = 0, back at y = D), z = up.

    Sizes the maker publishes: W, D, H, seat_height, seat_depth and (for arm width) seat width.
    Everything else here is a proportion, listed in the item's `assumed`:
    arms: "both" | "left" | "right" | "none" (an arm is left out where the next module joins);
    arm_w, seats (cushions across), seat_height, seat_depth, leg_h, cushion (seat cushion
    thickness), arm_up (arm top above the seat), lean (how far the back cushion tilts back),
    back_frame (thickness of the back frame behind the back cushions)."""
    arms = g.get("arms", "both")
    if arms not in ("both", "left", "right", "none"):
        raise DesignError("sofa arms: both, left, right or none")
    arm_w = float(g.get("arm_w", 200))
    arm_l = arm_w if arms in ("both", "left") else 0.0
    arm_r = arm_w if arms in ("both", "right") else 0.0
    seat_h = float(g.get("seat_height", 450))
    seat_d = float(g.get("seat_depth", D * 0.6))
    cush = float(g.get("cushion", 150))
    leg_h = float(g.get("leg_h", 80))
    frame_t = float(g.get("back_frame", 80))
    lean = float(g.get("lean", 80))
    arm_top = min(H, seat_h + float(g.get("arm_up", 190)))
    if not (leg_h + 40 < seat_h - cush < seat_h < H):
        raise DesignError("sofa: need leg_h + 40 < seat_height - cushion < seat_height < height")
    if seat_d + frame_t + lean + 60 > D:
        raise DesignError("sofa: seat depth leaves no room for the back (seat_depth + back_frame + lean + 60 > depth)")
    x0, x1 = arm_l, W - arm_r
    seat_w = x1 - x0
    if seat_w <= 100:
        raise DesignError("sofa: the arms leave no seat")
    n = max(1, int(g.get("seats", max(1, round(seat_w / 600)))))
    base_top = seat_h - cush
    soft = _mix(color, 0.12)
    dark = _mix(color, -0.25)
    parts = []

    legs = [(30, 30), (W - 30, 30), (30, D - 30), (W - 30, D - 30)]
    if W > 1500:
        legs += [(W / 2, 30), (W / 2, D - 30)]
    for i, (lx, ly) in enumerate(legs):
        parts.append({"sub": f"leg_{i + 1}", "name": "Foot", "shape": "cylinder", "axis": "z",
                      "size": [50, 50, round(leg_h, 1)], "at": [round(lx - 25, 1), round(ly - 25, 1), 0],
                      "color": "#3a3633"})
    parts.append(_p("base", "Base", [seat_w, D, base_top - leg_h], [x0, 0, leg_h]))
    parts[-1]["color"] = dark

    def arm(sub, name, xa, w):
        r = min(30.0, w / 4)
        prof = [(0, leg_h), (D, leg_h), (D, arm_top - r), (D - r, arm_top), (r, arm_top), (0, arm_top - r)]
        parts.append(_prism_x(sub, name, prof, xa, w, color))
    if arm_l:
        arm("arm_l", "Arm, left", 0, arm_l)
    if arm_r:
        arm("arm_r", "Arm, right", W - arm_r, arm_r)

    deck_y1 = D - frame_t
    parts.append(_p("deck", "Seat deck", [seat_w, deck_y1 - seat_d, cush], [x0, seat_d, base_top]))
    parts[-1]["color"] = dark
    parts.append(_p("back_frame", "Back frame", [seat_w, frame_t, H - 100 - base_top], [x0, deck_y1, base_top]))
    parts[-1]["color"] = dark

    cw = seat_w / n
    bt = D - seat_d - frame_t - lean
    r = min(30.0, cush / 4)
    for i in range(n):
        xa = x0 + i * cw + 2
        tag = f"_{i + 1}" if n > 1 else ""
        label = f" {i + 1}" if n > 1 else ""
        seat = [(0, base_top), (seat_d, base_top), (seat_d, seat_h - r), (seat_d - r, seat_h),
                (r, seat_h), (0, seat_h - r)]
        parts.append(_prism_x(f"seat{tag}", f"Seat cushion{label}", seat, xa, cw - 4, soft))
        back = [(seat_d, seat_h), (seat_d + bt, seat_h), (seat_d + bt + lean, H), (seat_d + lean, H)]
        parts.append(_prism_x(f"back{tag}", f"Back cushion{label}", back, xa, cw - 4, soft))
    return parts


def _assembly(item, g):
    """Several modules in one frame (a sectional, a kitchen run): each module is
    {"sub", "name", "size": [W, D, H], "at": [x, y, z], "geometry": {...}} and is generated by its own
    recipe, then shifted by `at`. Option flip: mirror left-right (a chaise on the other side)."""
    mods = g.get("modules") or []
    if not mods:
        raise DesignError("assembly needs modules")
    W = float(item["size"][0])
    flip = bool(g.get("flip"))
    swap = {"left": "right", "right": "left"}
    out = []
    for m in mods:
        for k in ("sub", "size", "at", "geometry"):
            if k not in m:
                raise DesignError(f"assembly module needs {k}")
        geo = dict(m["geometry"])
        mx, my, mz = (float(v) for v in m["at"])
        if flip:
            geo["arms"] = swap.get(geo.get("arms", "both"), geo.get("arms", "both"))
            mx = W - mx - float(m["size"][0])
        sub_item = {"id": f"{item.get('id', 'x')}/{m['sub']}", "size": m["size"], "geometry": geo,
                    "color": item.get("color")}
        for pn in generate(sub_item, {}):
            at = pn.get("at", [0, 0, 0])
            out.append({**pn, "sub": f"{m['sub']}_{pn['sub']}", "name": f"{m.get('name', m['sub'])}: {pn['name']}",
                        "at": [round(at[0] + mx, 2), round(at[1] + my, 2), round(at[2] + mz, 2)]})
    return out
