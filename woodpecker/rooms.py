"""Rooms of a design (the house): where each is, and what its walls are called in plain words.

A design may carry `"rooms": [...]`, written by the script that makes it (house_model.py). Each:
  id, name, label (optional: how people say it), rect [x0, y0, x1, y1] (mm, design frame, the
  inside of the room), z [lo, hi] (parts starting in this height band belong to the room's
  floor), walls {left|right|top|bottom: "window wall", ...} as seen in the Top view (y up the
  page), marks [{side, label, from, to}] (a doorway along a wall, mm along that side), and
  hide_groups (part groups left out of the room's drawing, e.g. wiring).
"""
from __future__ import annotations

SIDES = ("left", "right", "top", "bottom")
MARGIN = 300  # mm of surroundings (wall thickness) shown around the room


def validate(raw: dict) -> list[str]:
    out, seen = [], set()
    rooms = raw.get("rooms", [])
    if not isinstance(rooms, list):
        return ["rooms must be a list"]
    for r in rooms:
        rid = r.get("id") if isinstance(r, dict) else None
        if not rid or rid in seen:
            out.append(f"room {rid!r}: needs a unique id")
            continue
        seen.add(rid)
        rect = r.get("rect")
        if not (isinstance(rect, list) and len(rect) == 4 and rect[0] < rect[2] and rect[1] < rect[3]):
            out.append(f"room {rid!r}: rect must be [x0, y0, x1, y1] with x0 < x1 and y0 < y1")
        for side in (r.get("walls") or {}):
            if side not in SIDES:
                out.append(f"room {rid!r}: wall side {side!r} must be one of {', '.join(SIDES)}")
        for m in r.get("marks") or []:
            if m.get("side") not in SIDES or not m.get("label"):
                out.append(f"room {rid!r}: each mark needs a side and a label")
    return out


def find(raw: dict, ref: str) -> dict:
    """A room by id, name or label (case-insensitive); ValueError says what is on offer."""
    rooms = raw.get("rooms") or []
    low = str(ref).strip().lower()
    hit = [r for r in rooms if low in (r["id"].lower(), (r.get("name") or "").lower(), (r.get("label") or "").lower())]
    if len(hit) != 1:
        hit = [r for r in rooms if low and low in f"{r['id']} {r.get('name', '')} {r.get('label', '')}".lower()]
    if len(hit) == 1:
        return hit[0]
    names = ", ".join(f"{r['id']} ({r.get('name') or r.get('label')})" for r in rooms) or "none: this design has no rooms"
    raise ValueError(f"{'no' if not hit else 'several'} rooms match {ref!r}; rooms: {names}")


def visible_parts(design, room: dict) -> list:
    """Parts drawn in the room's view: on its floor's height band, near its rectangle."""
    x0, y0, x1, y1 = room["rect"]
    zlo, zhi = room.get("z") or (-1e9, 1e9)
    hide = set(room.get("hide_groups") or [])
    out = []
    for p in design.parts:
        if p.group in hide or p.solid is None:
            continue
        if not (zlo - 1 <= p.at[2] < zhi):
            continue
        if p.max[0] < x0 - MARGIN or p.at[0] > x1 + MARGIN or p.max[1] < y0 - MARGIN or p.at[1] > y1 + MARGIN:
            continue
        out.append(p)
    return out


def orientation(room: dict) -> str:
    """Which way is up on the Top view, in the room's own words."""
    w = room.get("walls") or {}
    bits = []
    for side, word in (("top", "at the top"), ("right", "at the right"), ("bottom", "at the bottom"), ("left", "at the left")):
        if w.get(side):
            bits.append(f"{w[side]} {word}")
    return ("Looking down from above: " + ", ".join(bits) + ".") if bits else "Looking down from above."
