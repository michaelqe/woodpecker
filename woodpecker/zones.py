"""Zones (clearance, reach, door swings, keep-clear, people and stools) and small items.

A zone is a part spec with `"zone": "<kind>"` instead of a material: a box, cylinder or prism
drawn see-through, never in the cut list or the shopping list. An item is `"item": true`: a plain
solid box (kettle, toaster) with no material, in the overlap check, not in the cut list, and in
Bought items only when it has a `price_eur`.

Zone fields (all optional except `zone`, `size`, `at`):
  aisle        people 1|2 (target 90 / 120 cm), min_mm (own target), across "x"|"y" (the width direction)
  reach        who adult|child, reach_mm (50 / 35 cm): a flat disc around a standing person
  door_swing   a quarter-circle from the hinge, `of` = the door's own part (never counted as hit)
  keep_clear   margin_mm (30 cm), `of` = the thing it surrounds (the hob)
  person|stool a footprint with height; must not overlap any part
Messages say part names and cm.
"""
from __future__ import annotations

import math
import re

from . import geometry as g
from .model import EPS, Design, DesignError

KINDS = ("aisle", "reach", "door_swing", "keep_clear", "person", "stool")
COLORS = {"aisle": "#4caf8c", "reach": "#e8b84a", "door_swing": "#d9822b",
          "keep_clear": "#d9473f", "person": "#8f7fd6", "stool": "#8f7fd6"}
TITLES = {"aisle": "Aisle", "reach": "Reach", "door_swing": "Door swing", "keep_clear": "Keep-clear",
          "person": "Person", "stool": "Stool"}
ITEM_COLOR = "#9fb0bd"
GROUP = "Zones"

# Defaults are Woodpecker's own assumptions (HJ's brief, WOOD-22), not a code or maker's number.
AISLE = {1: (900.0, "one cook", "90 cm for one cook is Woodpecker's default (WOOD-22); change it with min_mm"),
         2: (1200.0, "two people", "120 cm for two people is Woodpecker's default (WOOD-22); change it with min_mm")}
REACH = {"adult": 500.0, "child": 350.0}
REACH_SOURCE = "arm reach beyond the body: adult 50 cm, small child 35 cm are assumed typical values; change with reach_mm"
KEEP_CLEAR_MM = 300.0
PERSON_MM = (500.0, 300.0, 1700.0)    # assumed shoulder width, depth, height
STOOL_MM = (350.0, 350.0, 450.0)      # assumed round seat and seat height
FLOOR_FINISH_MM = 20.0                # parts no higher than this (rugs, floor finishes) are not obstacles
HIT_MM = 0.5                          # overlaps smaller than this are touching

_META_KEYS = ("zone", "people", "min_mm", "across", "of", "who", "reach_mm", "margin_mm", "source",
              "price_eur", "typical")


def meta_of(sp: dict, params: dict) -> dict:
    """The fields of a zone/item spec that checks and the viewer read (numbers evaluated)."""
    from .model import evaluate
    out = {}
    for k in _META_KEYS:
        if k not in sp:
            continue
        v = sp[k]
        if k in ("min_mm", "reach_mm", "margin_mm", "price_eur"):
            v = evaluate(v, params)
        if k == "of":
            v = [v] if isinstance(v, str) else list(v)
        out[k] = v
    if "item" in sp:
        out["item"] = True
    if out.get("zone") == "aisle":
        if out.get("people", 1) not in (1, 2):
            raise DesignError("aisle people must be 1 or 2 (or set min_mm)")
        if out.get("across") not in (None, "x", "y"):
            raise DesignError("aisle across must be x or y")
    return out


def cm(mm: float) -> str:
    """mm as cm, without a trailing .0 (1050 -> "105", 1234 -> "123.4")."""
    return f"{mm / 10:.1f}".removesuffix(".0")


# ---------------------------------------------------------------- building specs

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "zone"


def _free_id(design: Design, text: str) -> str:
    taken = {p.source for p in design.parts} | {sp.get("id") for sp in design.raw.get("parts", [])}
    base = _slug(text)
    sid, k = base, 2
    while sid in taken:
        sid, k = f"{base}_{k}", k + 1
    return sid


def _parts(design: Design, ref: str):
    from .measure import find_parts
    return find_parts(design, ref)


def _union(ps):
    return ([min(p.at[i] for p in ps) for i in range(3)], [max(p.max[i] for p in ps) for i in range(3)])


def _xy(at, what="at"):
    if not isinstance(at, (list, tuple)) or len(at) < 2:
        raise DesignError(f"{what} needs [x, y] in mm (a third value is the height)")
    return float(at[0]), float(at[1]), float(at[2]) if len(at) > 2 else None


def _r(v):
    return round(float(v), 1)


def build_zone(design: Design, kind: str, *, label: str | None = None, at=None, size=None,
               between=None, of=None, people=None, min_mm=None, who=None, reach_mm=None,
               margin_mm=None, sides=None, hinge=None, width_mm=None, direction_deg=0.0,
               sweep_deg=90.0, height_mm=None, z=None) -> dict:
    """A zone's part spec. mm everywhere.
    aisle: between=[a, b] (two parts facing each other) or at=[x, y] + size=[w, d]; people 1|2.
    reach: at=[x, y] where the person stands; who adult|child.
    door_swing: hinge=[x, y], width_mm (door width), direction_deg (where the closed door points,
      0 = +x, 90 = +y), sweep_deg (90), height_mm, of=the door's part.
    keep_clear: of=the part to keep clear around (a hob), margin_mm (300), sides (default left,
      right, front: the back is usually a wall; use left/right/front/back).
    person | stool: at=[x, y] centre of the footprint, optional size=[w, d, h]."""
    if kind not in KINDS:
        raise DesignError(f"unknown zone {kind!r}; use one of {', '.join(KINDS)}")
    title = label or TITLES[kind]
    spec: dict = {"id": _free_id(design, title), "name": title, "zone": kind, "group": GROUP,
                  "color": COLORS[kind]}

    if kind == "aisle":
        if between:
            if len(between) != 2:
                raise DesignError("between needs two parts")
            from .measure import _pick_pair
            A, B = _pick_pair(_parts(design, between[0]), _parts(design, between[1]))
            gaps = {ax: max(A.at[i], B.at[i]) - min(A.max[i], B.max[i]) for i, ax in enumerate("xy")}
            ax = max(gaps, key=gaps.get)
            if gaps[ax] <= EPS:
                raise DesignError(f"{A.name} and {B.name} do not have a gap between them to make an aisle of")
            i, o = "xy".index(ax), 1 - "xy".index(ax)
            lo_a, hi_a = min(A.max[i], B.max[i]), max(A.at[i], B.at[i])
            lo_c, hi_c = max(A.at[o], B.at[o]), min(A.max[o], B.max[o])
            if hi_c - lo_c <= EPS:   # not side by side: take the stretch both cover
                lo_c, hi_c = min(A.at[o], B.at[o]), max(A.max[o], B.max[o])
            lo, hi = [0.0, 0.0], [0.0, 0.0]
            lo[i], hi[i], lo[o], hi[o] = lo_a, hi_a, lo_c, hi_c
            z0 = max(0.0, min(A.at[2], B.at[2])) if z is None else z
            spec["at"] = [_r(lo[0]), _r(lo[1]), _r(z0)]
            spec["size"] = [_r(hi[0] - lo[0]), _r(hi[1] - lo[1]), _r(height_mm or 900)]
            spec["across"] = ax
            spec["name"] = label or f"Aisle between {A.name.split(':')[-1].strip()} and {B.name.split(':')[-1].strip()}"
        else:
            x, y, zz = _xy(at)
            if not size or len(size) < 2:
                raise DesignError("an aisle needs size [width, depth] (or between=[a, b])")
            spec["at"] = [_r(x), _r(y), _r(z if z is not None else (zz or 0))]
            spec["size"] = [_r(size[0]), _r(size[1]), _r(height_mm or (size[2] if len(size) > 2 else 900))]
        spec["people"] = int(people or 1)
        if spec["people"] not in (1, 2):
            raise DesignError("people must be 1 or 2 (or give min_mm)")
        if min_mm:
            spec["min_mm"] = float(min_mm)
            spec["source"] = "target set by hand"
    elif kind == "reach":
        x, y, zz = _xy(at)
        who = who or "adult"
        if who not in REACH:
            raise DesignError("who must be adult or child")
        r = float(reach_mm or REACH[who])
        spec.update(shape="cylinder", size=[_r(2 * r), _r(2 * r), 10], who=who, reach_mm=r,
                    at=[_r(x - r), _r(y - r), _r(z if z is not None else (zz if zz is not None else 900))],
                    source=REACH_SOURCE if not reach_mm else "reach set by hand")
        spec["name"] = label or f"Reach of {'a small child' if who == 'child' else 'an adult'}"
    elif kind == "door_swing":
        if not hinge:
            raise DesignError("a door swing needs hinge=[x, y] (the hinge, in mm)")
        hx, hy, hz = _xy(hinge, "hinge")
        w = float(width_mm or 800)
        sweep = float(sweep_deg)
        if not 0 < abs(sweep) <= 180:
            raise DesignError("sweep_deg must be between 0 and 180 (negative turns the other way)")
        n = max(2, int(abs(sweep) // 15))
        pts = [[0.0, 0.0]] + [[_r(w * math.cos(math.radians(direction_deg + sweep * k / n))),
                               _r(w * math.sin(math.radians(direction_deg + sweep * k / n)))]
                              for k in range(n + 1)]
        spec.update(shape="prism", axis="z", profile=pts, length=_r(height_mm or 1000),
                    at=[_r(hx), _r(hy), _r(z if z is not None else (hz or 0))])
        if of:
            spec["of"] = [of] if isinstance(of, str) else list(of)
            spec["name"] = label or f"{_parts(design, spec['of'][0])[0].name.split(':')[-1].strip()} door swing"
    elif kind == "keep_clear":
        m = float(margin_mm if margin_mm is not None else KEEP_CLEAR_MM)
        if of:
            ps = [q for r in ([of] if isinstance(of, str) else of) for q in _parts(design, r)]
            lo, hi = _union(ps)
            sides = list(sides or ("left", "right", "front"))
            bad = [s for s in sides if s not in ("left", "right", "front", "back")]
            if bad:
                raise DesignError(f"sides are left, right, front, back (not {bad[0]!r})")
            lo2 = [lo[0] - (m if "left" in sides else 0), lo[1] - (m if "front" in sides else 0)]
            hi2 = [hi[0] + (m if "right" in sides else 0), hi[1] + (m if "back" in sides else 0)]
            spec.update(at=[_r(lo2[0]), _r(lo2[1]), _r(z if z is not None else hi[2])],
                        size=[_r(hi2[0] - lo2[0]), _r(hi2[1] - lo2[1]), _r(height_mm or 600)],
                        of=[of] if isinstance(of, str) else list(of))
            spec["name"] = label or f"Keep-clear around {ps[0].name.split(':')[-1].strip()}"
        else:
            x, y, zz = _xy(at)
            if not size or len(size) < 2:
                raise DesignError("a keep-clear zone needs of=<part> or at + size")
            spec.update(at=[_r(x), _r(y), _r(z if z is not None else (zz or 0))],
                        size=[_r(size[0]), _r(size[1]), _r(height_mm or (size[2] if len(size) > 2 else 600))])
        spec["margin_mm"] = m
    else:  # person | stool
        x, y, zz = _xy(at)
        w, d, h = (list(size) + [None] * 3)[:3] if size else (None, None, None)
        base = PERSON_MM if kind == "person" else STOOL_MM
        w, d, h = float(w or base[0]), float(d or base[1]), float(h or height_mm or base[2])
        spec.update(size=[_r(w), _r(d), _r(h)], at=[_r(x - w / 2), _r(y - d / 2), _r(z or zz or 0)])
        if kind == "stool":
            spec["shape"] = "cylinder"
    spec["id"] = _free_id(design, spec["name"])
    spec["role"] = {
        "aisle": "Clear walking space: the check compares its width with what people need.",
        "reach": "How far a standing person can reach from where they stand.",
        "door_swing": "Space the open door sweeps: nothing should be in it.",
        "keep_clear": "Space to keep free around a hot or busy part.",
        "person": "A person standing here: must not overlap any part.",
        "stool": "A stool standing here: must not overlap any part.",
    }[kind]
    return spec


def build_item(design: Design, label: str, size_mm, *, at=None, on=None, price_eur=None,
               typical: bool = False, z=None, note: str = "") -> dict:
    """A small solid box: [w, d, h] mm. `on` = a part to stand it on (centred on its top)."""
    if not label or not str(label).strip():
        raise DesignError("an item needs a name")
    if not size_mm or len(size_mm) != 3 or min(float(v) for v in size_mm) <= 0:
        raise DesignError("an item needs size [width, depth, height] in mm, all above 0")
    w, d, h = (float(v) for v in size_mm)
    if on:
        lo, hi = _union(_parts(design, on))
        pos = [(lo[0] + hi[0]) / 2 - w / 2, (lo[1] + hi[1]) / 2 - d / 2, hi[2]]
    elif at:
        x, y, zz = _xy(at)
        pos = [x, y, z if z is not None else (zz or 0)]
    else:
        b = design.bounds(include_reference=False)
        pos = [b["max"][0] + 200, b["min"][1], 0.0]
    spec = {"id": _free_id(design, label), "name": str(label).strip(), "item": True, "group": "Items",
            "size": [_r(w), _r(d), _r(h)], "at": [_r(v) for v in pos],
            "role": note or f"{str(label).strip()}: a small item, drawn as a box to see where it fits",
            "color": ITEM_COLOR}
    if typical:
        spec["typical"] = True
        spec["notes"] = "Typical size, not measured: replace with the real one."
    if price_eur is not None:
        spec["price_eur"] = float(price_eur)
    return spec


# ---------------------------------------------------------------- checks

def _excluded(design: Design, z) -> set[str]:
    out = set()
    for ref in z.meta.get("of") or []:
        out.update(p.id for p in design.expand(ref))
    return out


def _short(p) -> str:
    if p.component and not p.component.startswith("design:"):
        return p.name.split(": ")[0]
    return p.name


def _hits(design: Design, z, distance_to=None) -> list[tuple[str, float]]:
    """(part name, overlap depth mm) for every part the zone's volume goes into, once per name.
    With distance_to (parts), the number is instead the plan distance from the nearest of them."""
    skip = _excluded(design, z)
    zb = z.solid.bounds()
    best: dict[str, float] = {}
    for p in design.parts:
        if p.kind in ("zone",) or p.id in skip or p.id == z.id:
            continue
        if p.kind == "reference" and not p.component:
            continue
        if p.max[2] <= FLOOR_FINISH_MM:
            continue
        if not g.aabb_overlap(zb, p.solid.bounds(), EPS):
            continue
        d = g.penetration(z.solid, p.solid)
        if d > HIT_MM:
            if distance_to:
                d = min(_plan_gap(p, q) for q in distance_to)
                best[_short(p)] = min(best.get(_short(p), math.inf), d)
            else:
                best[_short(p)] = max(best.get(_short(p), 0.0), d)
    return sorted(best.items(), key=lambda kv: kv[1] if distance_to else -kv[1])


def _plan_gap(a, b) -> float:
    """Straight distance between two parts seen from above (0 where they touch or overlap)."""
    gx = max(a.at[0], b.at[0]) - min(a.max[0], b.max[0])
    gy = max(a.at[1], b.at[1]) - min(a.max[1], b.max[1])
    return math.hypot(max(gx, 0.0), max(gy, 0.0))


def aisle_target(z) -> tuple[float, str, str]:
    """(target mm, who it is for, source) for an aisle zone."""
    people = z.meta.get("people", 1)
    base, who, src = AISLE.get(people, AISLE[1])
    if z.meta.get("min_mm"):
        return float(z.meta["min_mm"]), who, z.meta.get("source") or "target set by hand"
    return base, who, z.meta.get("source") or src


def aisle_width(z) -> float:
    across = z.meta.get("across")
    if across in ("x", "y"):
        return z.bsize["xy".index(across)]
    return min(z.bsize[0], z.bsize[1])


def check(design: Design) -> list[dict]:
    """Zone checks in plain words: narrow aisles, door swings that hit, parts in keep-clear
    areas, people and stools that do not fit."""
    out = []

    def warn(z, msg):
        out.append({"level": "warning", "part": z.id, "message": msg, "zone": z.meta.get("zone")})

    for z in design.parts:
        if z.kind != "zone":
            continue
        kind = z.meta.get("zone")
        if kind == "aisle":
            w = aisle_width(z)
            target, who, src = aisle_target(z)
            if w < target - EPS:
                warn(z, f"{z.name} is {cm(w)} cm wide, but {cm(target)} cm is wanted for {who} ({src}).")
            for name, d in _hits(design, z):
                warn(z, f"{name} is {cm(d)} cm inside {z.name}, so the aisle is narrower than drawn.")
        elif kind == "door_swing":
            for name, d in _hits(design, z):
                warn(z, f"{z.name} hits {name} (the door would reach {cm(d)} cm into it).")
        elif kind == "keep_clear":
            m = z.meta.get("margin_mm", KEEP_CLEAR_MM)
            of = [q for r in z.meta.get("of") or [] for q in design.expand(r)]
            for name, d in _hits(design, z, of):
                what = of[0].name.split(": ")[-1] if of else z.name
                warn(z, f"{name} is {cm(d)} cm from {what}, inside {z.name}; {cm(m)} cm is meant to stay empty."
                     if of else f"{name} is inside {z.name}; {cm(m)} cm is meant to stay empty.")
        elif kind in ("person", "stool"):
            for name, d in _hits(design, z):
                warn(z, f"{z.name} overlaps {name} by {cm(d)} cm, so it does not fit there.")
    return out


# ---------------------------------------------------------------- items front to back

def household_items(design: Design) -> list[dict]:
    """Small items (item parts and household catalog products) with where they stand."""
    groups: dict[str, list] = {}
    for p in design.parts:
        if p.kind == "item":
            groups.setdefault(p.id, []).append(p)
        elif p.component and (design.components.get(p.component) or {}).get("category") == "household":
            groups.setdefault(p.instance, []).append(p)
    out = []
    for key, ps in groups.items():
        lo, hi = _union(ps)
        name = _short(ps[0]) if ps[0].kind != "item" else ps[0].name
        out.append({"id": key, "name": name, "lo": lo, "hi": hi,
                    "typical": bool(ps[0].meta.get("typical"))})
    return out


def item_order(design: Design, room: dict | None = None) -> dict:
    """Items front to back, as seen by someone standing at the front (low y; in a room view, at
    the bottom of the Top picture). `behind` lists the items standing in front of this one."""
    items = household_items(design)
    if room:
        x0, y0, x1, y1 = room["rect"]
        zlo, zhi = room.get("z") or (-1e9, 1e9)
        items = [i for i in items if x0 - 50 <= (i["lo"][0] + i["hi"][0]) / 2 <= x1 + 50
                 and y0 - 50 <= (i["lo"][1] + i["hi"][1]) / 2 <= y1 + 50 and zlo - 1 <= i["lo"][2] < zhi]
        front = y0
    else:
        b = design.bounds(include_reference=False)
        front = b["min"][1]
    out = []
    for i in sorted(items, key=lambda i: (i["lo"][1], i["lo"][0])):
        row = {"id": i["id"], "name": i["name"], "from_front_mm": round(i["lo"][1] - front, 1),
               "to_back_mm": round(i["hi"][1] - front, 1), "depth_mm": round(i["hi"][1] - i["lo"][1], 1),
               "height_mm": round(i["hi"][2] - i["lo"][2], 1), "top_mm": round(i["hi"][2], 1),
               "typical_size": i["typical"], "behind": []}
        for o in items:
            if o is i:
                continue
            overlap_x = min(i["hi"][0], o["hi"][0]) - max(i["lo"][0], o["lo"][0])
            if overlap_x > 10 and o["hi"][1] <= i["lo"][1] + EPS + 1 and (o["lo"][2] < i["hi"][2]):
                row["behind"].append({"name": o["name"], "height_mm": round(o["hi"][2] - o["lo"][2], 1)})
        row["words"] = describe_item(row)
        out.append(row)
    return {"from": "the front (bottom of the Top picture)" if room else "the front (y = 0 side)",
            "items": out}


def describe_item(r: dict) -> str:
    s = (f"{r['name']}: {cm(r['from_front_mm'])} to {cm(r['to_back_mm'])} cm from the front "
         f"({cm(r['depth_mm'])} cm deep), {cm(r['height_mm'])} cm high")
    if r["behind"]:
        s += "; behind " + ", ".join(f"{b['name']} ({cm(b['height_mm'])} cm high)" for b in r["behind"])
    return s + "."
