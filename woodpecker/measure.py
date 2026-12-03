"""Clear distances between parts, in words and mm (`wp_measure`, the viewer's gap readout)."""
from __future__ import annotations

from .model import EPS, Design, DesignError, Part

AXES = ("x", "y", "z")
# how each axis reads to someone standing at the front of the design (Top view: x across, y up the page)
WORDS = {"x": "left to right", "y": "front to back", "z": "up"}


def find_parts(d: Design, ref: str) -> list[Part]:
    """A part id, a spec id (all copies), a placed design's/component's id, or a part's name."""
    ref = str(ref).strip()
    ps = d.expand(ref)
    if not ps:
        low = ref.lower()
        ps = [p for p in d.parts if p.name.lower() == low]
        if not ps:
            ps = [p for p in d.parts if low and low in p.name.lower()]
    if not ps:
        raise DesignError(f"no part, group or name matches {ref!r} in {d.name}")
    return ps



def _pick_pair(a: list[Part], b: list[Part]):
    """Several parts under one name (two 'window counter' pieces): measure from the nearest pair."""
    best = None
    for p in a:
        for q in b:
            gaps = [max(p.at[i], q.at[i]) - min(p.max[i], q.max[i]) for i in range(3)]
            d2 = sum(max(g, 0) ** 2 for g in gaps)
            if best is None or d2 < best[0]:
                best = (d2, p, q)
    return best[1], best[2]


def gap(d: Design, a: str, b: str) -> dict:
    pa, pb = find_parts(d, a), find_parts(d, b)
    if len(pa) > 1 or len(pb) > 1:
        x, y = _pick_pair(pa, pb)
        pa, pb = [x], [y]
    A, B = pa[0], pb[0]
    if A.id == B.id:
        raise DesignError("pick two different parts")
    out = {}
    for i, ax in enumerate(AXES):
        g = max(A.at[i], B.at[i]) - min(A.max[i], B.max[i])
        out[ax] = round(g, 1) if g > EPS else 0.0
    separate = [ax for ax in AXES if out[ax] > 0]
    straight = round(sum(out[ax] ** 2 for ax in AXES) ** 0.5, 1)
    na, nb = A.name, B.name
    if not separate:
        words = f"{na} and {nb} touch or overlap."
    elif len(separate) == 1:
        ax = separate[0]
        words = f"{out[ax] / 10:g} cm between {na} and {nb} ({WORDS[ax]}); they overlap along the other directions."
    else:
        parts = ", ".join(f"{out[ax] / 10:g} cm {WORDS[ax]}" for ax in separate)
        words = f"{na} and {nb} are {straight / 10:g} cm apart in a straight line ({parts})."
    return {"a": {"id": A.id, "name": na}, "b": {"id": B.id, "name": nb},
            "gap_mm": out, "clear_mm": out[separate[0]] if len(separate) == 1 else (straight if separate else 0.0),
            "straight_mm": straight, "words": words}
