"""Server-side pictures of a design (PNG), with no browser: a small numpy z-buffer renderer.

Draws the same convex solids the viewer gets from model.py, flat-shaded, with part
outlines, reference parts (the TV, glazing) see-through like in the viewer, and overall
dimension lines on the flat views. Used for the Magpie page and `wp_export_images`.
Holes cut by joints are not drawn here (the viewer does those with Manifold).
"""
from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import rooms, zones
from .model import WOOD, Design

BG = (243, 241, 236)
EDGE = (40, 32, 26)
REF_EDGE = (120, 126, 134)
INK = (60, 60, 60)
SS = 2  # supersampling

# name: (direction the camera looks along, screen-up hint, label)
VIEWS = {
    "3d": ((1.0, 1.35, -0.85), (0, 0, 1), "3D, front left"),
    "3d-back": ((-1.1, -1.3, -0.8), (0, 0, 1), "3D, back right"),
    "front": ((0, 1, 0), (0, 0, 1), "Front"),
    "side": ((-1, 0, 0), (0, 0, 1), "Side (from the right)"),
    "top": ((0, 0, -1), (0, 1, 0), "Top"),
}


def _rgb(hexstr: str) -> np.ndarray:
    h = hexstr.lstrip("#")
    return np.array([int(h[i:i + 2], 16) for i in (0, 2, 4)], dtype=np.float32)


def part_color(p, design: Design) -> np.ndarray:
    if p.color:
        return _rgb(p.color)
    own = ((design.raw.get("materials") or {}).get(p.material) or {}).get("color")
    if own and not p.component:
        return _rgb(own)
    if p.component:
        c = (design.components.get(p.component) or {}).get("color")
        return _rgb(c or "#e9e7e2")
    if p.kind == "hardware":
        return _rgb("#4a4c50" if p.material == "ballast" else "#7a7f86")
    if p.kind == "reference":
        return _rgb("#262a30")
    ids = [m for m, v in (design.raw.get("materials") or {}).items() if v.get("kind") in ("sheet", "lumber")]
    i = ids.index(p.material) if p.material in ids else 0
    return _rgb(WOOD[i % len(WOOD)])


def _basis(look, up_hint):
    f = np.array(look, float)
    f /= np.linalg.norm(f)
    r = np.cross(f, up_hint)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    return r, u, f


def _font(size):
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # Pillow < 10.1
        return ImageFont.load_default()


def render(design: Design, view: str = "3d", size=(1200, 900), title: str | None = None,
           room: dict | None = None, labels: bool = False) -> bytes:
    """`room` (a dict from design.raw["rooms"]) crops the Top view to that room, in cm, and with
    `labels` names its walls in the room's own words; `view` is ignored then."""
    if room:
        view = "top"
    look, up_hint, label = VIEWS[view]
    r, u, f = _basis(look, up_hint)
    W, H = size[0] * SS, size[1] * SS
    flat = view in ("front", "side", "top")
    parts = rooms.visible_parts(design, room) if room else [p for p in design.parts if p.solid is not None]
    if not parts:
        img = Image.new("RGB", size, BG)
        ImageDraw.Draw(img).text((24, 20), f"{title or design.title}: no parts yet", fill=INK, font=_font(22))
        return _png(img)

    if room:  # frame the room itself, with room outside the walls for their names
        rx0, ry0, rx1, ry1 = room["rect"]
        mx, mt, mb = (260, 130, 140) if labels else (90, 90, 90)
        span_x, span_y = rx1 - rx0 + 2 * rooms.MARGIN, ry1 - ry0 + 2 * rooms.MARGIN
        scale = min((W - 2 * mx * SS) / span_x, (H - (mt + mb) * SS) / span_y)
        cx, cy = (rx0 + rx1) / 2, (ry0 + ry1) / 2
        yoff = (mt - mb) * SS / 2
    else:
        allv = np.concatenate([np.asarray(p.solid.verts, float) for p in parts])
        sx, sy = allv @ r, allv @ u
        margin_frac = 0.16 if flat else 0.08
        span_x, span_y = sx.max() - sx.min(), sy.max() - sy.min()
        scale = min(W * (1 - 2 * margin_frac) / max(span_x, 1), H * (1 - 2 * margin_frac - 0.06) / max(span_y, 1))
        cx, cy = (sx.max() + sx.min()) / 2, (sy.max() + sy.min()) / 2
        yoff = 0.03 * H

    def project(v):
        v = np.asarray(v, float)
        return np.stack([W / 2 + (v @ r - cx) * scale, H / 2 + yoff - (v @ u - cy) * scale, v @ f], axis=-1)

    light = -np.array(look, float) / np.linalg.norm(look) * 0.55 + np.array([-0.35, -0.25, 0.75])
    light /= np.linalg.norm(light)

    def pass_(group):
        z = np.full((H, W), np.inf, np.float32)
        col = np.zeros((H, W, 3), np.float32)
        ids = np.full((H, W), -1, np.int32)
        fid = 0
        for p in group:
            base = part_color(p, design)
            verts = np.asarray(p.solid.verts, float)
            sv = project(verts)
            sm = p.solid.smooth or [0] * len(p.solid.faces)
            groups = {}
            for face, n, grp in zip(p.solid.faces, p.solid.normals(), sm):
                n = np.asarray(n, float)
                fid += 1
                if grp:  # facets of one curved surface share an id: no outline between them
                    fid -= 1
                    face_id = groups.setdefault(grp, fid + 1000000)
                else:
                    face_id = fid
                if np.dot(n, f) >= -1e-9:  # back face (convex solids)
                    continue
                shade = 0.55 + 0.45 * max(0.0, float(np.dot(n, light)))
                c = np.clip(base * shade, 0, 255)
                for i in range(1, len(face) - 1):
                    _tri(sv[[face[0], face[i], face[i + 1]]], z, col, ids, c, face_id)
        return z, col, ids

    # catalog references (cars) are solid objects; drawn references (a TV, glazing, zones) see-through
    solids = [p for p in parts if p.kind != "zone" and (p.kind != "reference" or p.component)]
    refs = [p for p in parts if p.kind == "zone" or (p.kind == "reference" and not p.component)]
    z, col, ids = pass_(solids)
    img = np.where(np.isinf(z)[..., None], np.array(BG, np.float32), col)
    img = _edges(img, ids, EDGE)
    if refs:
        rz, rcol, rids = pass_(refs)
        front = rz < z
        img = np.where(front[..., None], img * 0.55 + rcol * 0.45, img)
        img = _edges(img, np.where(front, rids, -1), REF_EDGE)

    out = Image.fromarray(img.astype(np.uint8)).resize(size, Image.LANCZOS)
    d = ImageDraw.Draw(out)
    if room:
        _room_overlay(out, design, room, labels, size, lambda v: project(v)[..., :2] / SS, title)
        return _png(out)
    b = design.bounds(include_reference=False)
    if not any(b["size"]):
        b = design.bounds(include_reference=True)
    d.text((20, 16), f"{title or design.title} - {label}", fill=INK, font=_font(22))
    sz = b.get("size")
    if sz:
        d.text((20, size[1] - 34), f"Overall {sz[0]:.0f} x {sz[1]:.0f} x {sz[2]:.0f} mm (W x D x H)",
               fill=INK, font=_font(18))
    if flat and sz:
        _dims(d, design, view, lambda v: project(v)[..., :2] / SS)
    return _png(out)


def _text_wrapped(d, xy, text, font, anchor_x, width):
    """Draw `text` in at most two lines of `width` px; anchor_x: l, m or r. Returns the lines' height."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if cur and d.textlength(t, font=font) > width:
            lines.append(cur)
            cur = w
        else:
            cur = t
    lines.append(cur)
    x, y = xy
    for ln in lines:
        tw = d.textlength(ln, font=font)
        d.text((x - (tw if anchor_x == "r" else tw / 2 if anchor_x == "m" else 0), y), ln, fill=INK, font=font)
        y += 24
    return 24 * len(lines)


def _vtext(img, xy, text, font):
    """Text turned to read upwards, centred on xy."""
    d0 = ImageDraw.Draw(img)
    w = int(d0.textlength(text, font=font)) + 6
    tmp = Image.new("RGBA", (w, 26), (0, 0, 0, 0))
    ImageDraw.Draw(tmp).text((3, 2), text, fill=INK, font=font)
    tmp = tmp.rotate(90, expand=True)
    img.paste(tmp, (int(xy[0] - tmp.width / 2), int(xy[1] - tmp.height / 2)), tmp)


def _room_overlay(out, design, room, labels, size, proj, title):
    """Clip to the room and its walls, then: title, clear size in cm, the names of the walls and
    which way is up."""
    d = ImageDraw.Draw(out)
    x0, y0, x1, y1 = room["rect"]
    m = rooms.MARGIN
    (eL, eB), (eR, eT) = proj(np.array([x0 - m, y0 - m, 0.0])), proj(np.array([x1 + m, y1 + m, 0.0]))
    for box in ((0, 0, size[0], eT), (0, eB, size[0], size[1]), (0, 0, eL, size[1]), (eR, 0, size[0], size[1])):
        d.rectangle(box, fill=BG)
    (left, bottom), (right, top) = proj(np.array([x0, y0, 0.0])), proj(np.array([x1, y1, 0.0]))
    f_big, f_mid, font = _font(24), _font(20), _font(17)
    name = room.get("label") or room.get("name") or room["id"]
    d.text((20, 14), f"{title or design.title}: {name}", fill=INK, font=f_big)
    d.text((20, size[1] - 34), f"{(x1 - x0) / 10:g} x {(y1 - y0) / 10:g} cm clear. All sizes in cm.", fill=INK, font=f_mid)
    yb = eB + (72 if labels else 26)
    d.line([(left, yb), (right, yb)], fill=INK, width=1)
    for x in (left, right):
        d.line([(x, yb - 7), (x, yb + 7)], fill=INK, width=1)
    t = f"{(x1 - x0) / 10:g} cm"
    d.text(((left + right) / 2 - d.textlength(t, font=font) / 2, yb + 8), t, fill=INK, font=font)
    xl = eL - (205 if labels else 26)
    d.line([(xl, top), (xl, bottom)], fill=INK, width=1)
    for y in (top, bottom):
        d.line([(xl - 7, y), (xl + 7, y)], fill=INK, width=1)
    _vtext(out, (xl - 18, (top + bottom) / 2), f"{(y1 - y0) / 10:g} cm", font)
    if not labels:
        return
    w = room.get("walls") or {}
    mid_x, mid_y = (left + right) / 2, (top + bottom) / 2
    if w.get("top"):
        _text_wrapped(d, (mid_x, eT - 54), w["top"], f_mid, "m", 360)
    if w.get("bottom"):
        _text_wrapped(d, (mid_x, eB + 8), w["bottom"], f_mid, "m", 360)
    if w.get("left"):
        _text_wrapped(d, (eL - 12, mid_y - 24), w["left"], f_mid, "r", 170)
    if w.get("right"):
        _text_wrapped(d, (eR + 12, mid_y - 24), w["right"], f_mid, "l", 190)
    for mk in room.get("marks") or []:
        a, b = mk["from"], mk["to"]
        if mk["side"] in ("top", "bottom"):
            yy = y1 if mk["side"] == "top" else y0
            pa, pb = proj(np.array([a, yy, 0.0])), proj(np.array([b, yy, 0.0]))
            ty = pa[1] + (-30 if mk["side"] == "top" else 10)
            tx = (pa[0] + pb[0]) / 2
        else:
            xx = x0 if mk["side"] == "left" else x1
            pa, pb = proj(np.array([xx, a, 0.0])), proj(np.array([xx, b, 0.0]))
            tx, ty = pa[0] + (-50 if mk["side"] == "left" else 50), (pa[1] + pb[1]) / 2 - 9
        d.line([(pa[0], pa[1]), (pb[0], pb[1])], fill=(27, 161, 226), width=5)
        d.text((tx - d.textlength(mk["label"], font=font) / 2, ty), mk["label"], fill=(20, 110, 160), font=font)
    d.text((20, 46), rooms.orientation(room), fill=INK, font=_font(18))
    _item_labels(d, design, room, proj)


def _item_labels(d, design, room, proj):
    """Each small item named in the room picture, with how far from the front (the bottom of the
    picture) it stands and its height, so "behind" can be read off. Front-to-back numbers: 1, 2, ..."""
    font = _font(14)
    by_id = {}
    for p in design.parts:
        by_id.setdefault(p.id if p.kind == "item" else p.instance, []).append(p)
    for n, it in enumerate(zones.item_order(design, room)["items"], 1):
        ps = by_id.get(it["id"])
        if not ps:
            continue
        lo = [min(p.at[i] for p in ps) for i in range(3)]
        hi = [max(p.max[i] for p in ps) for i in range(3)]
        (xa, ya), (xb, yb) = proj(np.array([lo[0], lo[1], 0.0])), proj(np.array([hi[0], hi[1], 0.0]))
        lines = [f"{n}. {it['name']}",
                 f"{it['from_front_mm'] / 10:g}-{it['to_back_mm'] / 10:g} cm from front, {it['height_mm'] / 10:g} high"]
        w = max(d.textlength(t, font=font) for t in lines) + 8
        x, y = (xa + xb) / 2 - w / 2, min(ya, yb) - 38
        d.rectangle([x, y, x + w, y + 34], fill=(11, 11, 11))
        d.text((x + 4, y + 2), lines[0], fill=INK, font=font)
        d.text((x + 4, y + 18), lines[1], fill=(160, 160, 160), font=font)


def _tri(t, z, col, ids, c, fid):
    H, W = z.shape
    x0, x1 = int(max(0, math.floor(t[:, 0].min()))), int(min(W - 1, math.ceil(t[:, 0].max())))
    y0, y1 = int(max(0, math.floor(t[:, 1].min()))), int(min(H - 1, math.ceil(t[:, 1].max())))
    if x1 < x0 or y1 < y0:
        return
    (ax, ay, az), (bx, by, bz), (qx, qy, qz) = t
    den = (by - qy) * (ax - qx) + (qx - bx) * (ay - qy)
    if abs(den) < 1e-9:
        return
    ys, xs = np.mgrid[y0:y1 + 1, x0:x1 + 1]
    px, py = xs + 0.5, ys + 0.5
    w0 = ((by - qy) * (px - qx) + (qx - bx) * (py - qy)) / den
    w1 = ((qy - ay) * (px - qx) + (ax - qx) * (py - qy)) / den
    w2 = 1 - w0 - w1
    eps = -1e-6
    inside = (w0 >= eps) & (w1 >= eps) & (w2 >= eps)
    if not inside.any():
        return
    depth = (w0 * az + w1 * bz + w2 * qz).astype(np.float32)
    zs = z[y0:y1 + 1, x0:x1 + 1]
    win = inside & (depth < zs - 1e-3)
    zs[win] = depth[win]
    col[y0:y1 + 1, x0:x1 + 1][win] = c
    ids[y0:y1 + 1, x0:x1 + 1][win] = fid


def _edges(img, ids, color):
    e = np.zeros(ids.shape, bool)
    for dy, dx in ((0, 1), (1, 0), (0, 2), (2, 0)):
        a = ids[: ids.shape[0] - dy, : ids.shape[1] - dx]
        b = ids[dy:, dx:]
        diff = (a != b) & ((a >= 0) | (b >= 0))
        e[: ids.shape[0] - dy, : ids.shape[1] - dx] |= diff
    return np.where(e[..., None], np.array(color, np.float32), img)


def _dims(d, design, view, proj):
    """Overall width/depth and height lines outside the drawing."""
    b = design.bounds(include_reference=False)
    if not any(b["size"]):
        b = design.bounds(include_reference=True)
    lo, hi = b["min"], b["max"]
    font = _font(17)
    ax_h = {"front": 0, "side": 1, "top": 0}[view]  # horizontal extent axis
    ax_v = {"front": 2, "side": 2, "top": 1}[view]  # vertical extent axis
    corner = [lo[0], lo[1], lo[2]]
    if view == "front":
        corner[1] = lo[1]
    a = list(corner)
    bpt = list(corner)
    bpt[ax_h] = hi[ax_h]
    c = list(corner)
    c[ax_v] = hi[ax_v]
    pa, pb, pc = (proj(np.array(v, float)) for v in (a, bpt, c))
    # horizontal: below the drawing
    ymax = max(pa[1], pb[1]) + 28
    d.line([(pa[0], ymax), (pb[0], ymax)], fill=INK, width=1)
    for x in (pa[0], pb[0]):
        d.line([(x, ymax - 7), (x, ymax + 7)], fill=INK, width=1)
    txt = f"{hi[ax_h] - lo[ax_h]:.0f}"
    tw = d.textlength(txt, font=font)
    d.text(((pa[0] + pb[0]) / 2 - tw / 2, ymax + 6), txt, fill=INK, font=font)
    # vertical: left of the drawing
    xmin = min(pa[0], pc[0]) - 28
    d.line([(xmin, pa[1]), (xmin, pc[1])], fill=INK, width=1)
    for y in (pa[1], pc[1]):
        d.line([(xmin - 7, y), (xmin + 7, y)], fill=INK, width=1)
    txt = f"{hi[ax_v] - lo[ax_v]:.0f}"
    tw = d.textlength(txt, font=font)
    d.text((xmin - tw - 10, (pa[1] + pc[1]) / 2 - 9), txt, fill=INK, font=font)


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def render_all(design: Design, size=(1200, 900)) -> dict[str, bytes]:
    return {v: render(design, v, size) for v in VIEWS}
