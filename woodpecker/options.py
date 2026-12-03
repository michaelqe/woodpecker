"""Options: named variants of a design ("kitchen · A one beside, one across"), kept as real designs.

An option is an ordinary design file copied from its base, plus `option_of` (the base's name),
`option_label` (short name) and `option_note` (a line or two about it). Options are compared side
by side (`compare`) and published as one Magpie page per set (`magpie.publish_options`).

A design that places another design (`{"design": "kitchen"}`) can show one of its options instead:
the pick is kept in `.woodpecker/options.json` (host -> placed design -> option), because the host
may be a generated design (the house) whose file the tools do not touch.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
from pathlib import Path

from . import store, zones
from .model import DesignError, shown_option

MAX_COMPARE = 4


def _file() -> Path:
    return store.STATE / "options.json"


def _read() -> dict:
    f = _file()
    try:
        return json.loads(f.read_text()) if f.exists() else {}
    except json.JSONDecodeError:
        return {}


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:40].strip("-") or "option"


def base_of(name: str) -> str:
    """The design an option belongs to (the design itself when it is not an option)."""
    try:
        return store.read_raw(name).get("option_of") or name
    except DesignError:
        return name


def _info(name: str, raw: dict, base: str) -> dict:
    return {"name": name, "label": raw.get("option_label") or ("Original" if name == base else name),
            "note": raw.get("option_note", ""), "title": raw.get("title", name), "is_base": name == base,
            "mtime": (store.DESIGNS / f"{name}.json").stat().st_mtime}


def list_options(name: str) -> dict:
    """The option set a design belongs to: the base design first, then its options (oldest first).
    `shown_in` lists the designs that place the base and which of the set they show."""
    base = base_of(name)
    braw = store.read_raw(base)
    out = [_info(base, braw, base)]
    opts = []
    for p in store.DESIGNS.glob("*.json"):
        try:
            raw = json.loads(p.read_text())
        except json.JSONDecodeError:
            continue
        if p.stem != base and raw.get("option_of") == base:
            opts.append(_info(p.stem, raw, base))
    opts.sort(key=lambda o: o["label"].lower())
    shown = {}
    for host, picks in _read().get("shown", {}).items():
        if base in picks:
            shown[host] = picks[base]
    return {"base": base, "current": name, "options": out + opts,
            "shown_in": [{"host": h, "shows": shown.get(h, base)} for h in sorted(
                {x["name"] for x in store.placed_in(base)} | set(shown))]}


def _unique(base: str, label: str) -> str:
    stem = f"{base}-{_slug(label)}"[:60].rstrip("-_")
    name, n = stem, 2
    while (store.DESIGNS / f"{name}.json").exists():
        name, n = f"{stem}-{n}", n + 1
    return name


def make(name: str, label: str, note: str = "", copy_from: str | None = None, option_name: str | None = None) -> dict:
    """Make a new option of `name`'s set, copying `copy_from` (default: `name`). Returns its info."""
    label = (label or "").strip()
    if not label:
        raise DesignError("an option needs a label, e.g. \"A one beside, one across\"")
    base = base_of(name)
    src = copy_from or name
    if base_of(src) != base:
        raise DesignError(f"{src!r} is not part of the option set of {base!r}")
    if any(o["label"].lower() == label.lower() for o in list_options(base)["options"]):
        raise DesignError(f"{base!r} already has an option labelled {label!r}")
    new = option_name or _unique(base, label)
    raw = copy.deepcopy(store.read_raw(src))
    braw = store.read_raw(base)
    raw.pop("magpie_page_id", None)
    raw.update(title=f"{braw.get('title', base)} · {label}", option_of=base, option_label=label, option_note=note or "",
               created_by="agent")
    if (store.DESIGNS / f"{new}.json").exists():
        raise DesignError(f"design {new!r} already exists")
    store.write(new, raw)
    return _info(new, raw, base)


def set_option(name: str, label: str | None = None, note: str | None = None) -> dict:
    """Change an option's label and/or note (the base design can have a note too)."""
    base = base_of(name)
    def fn(raw):
        if label is not None:
            if not label.strip():
                raise DesignError("a label cannot be empty")
            raw["option_label"] = label.strip()
            if name != base:
                raw["title"] = f"{store.read_raw(base).get('title', base)} · {label.strip()}"
        if note is not None:
            raw["option_note"] = note
    return _info(name, _apply(name, fn), base)


def _apply(name: str, fn) -> dict:
    raw = copy.deepcopy(store.read_raw(name))
    fn(raw)
    store.write(name, raw)
    return raw


# ---------------------------------------------------------------- which option a host shows

def show(host: str, placed: str, option: str) -> dict:
    """Make `host` show `option` where it places the design `placed` (or any option of its set).
    option == placed puts the original back."""
    store.read_raw(host)
    if base_of(placed) != placed:
        raise DesignError(f"{placed!r} is an option; name the design that {host!r} places")
    if not any(sp.get("design") == placed for sp in store.read_raw(host).get("parts", []) if isinstance(sp, dict)):
        raise DesignError(f"{host!r} does not place {placed!r}")
    if option != placed and base_of(option) != placed:
        raise DesignError(f"{option!r} is not an option of {placed!r}")
    store.read_raw(option)
    st = _read()
    picks = st.setdefault("shown", {}).setdefault(host, {})
    if option == placed:
        picks.pop(placed, None)
    else:
        picks[placed] = option
    if not picks:
        st["shown"].pop(host)
    _write(st)
    return {"host": host, "placed": placed, "shows": option}


def _write(st: dict) -> None:
    store.STATE.mkdir(parents=True, exist_ok=True)
    tmp = _file().with_suffix(".json.tmp")
    tmp.write_text(json.dumps(st, indent=1))
    os.replace(tmp, _file())


def forget(name: str) -> None:
    """A design was deleted: nothing may keep showing it."""
    st = _read()
    changed = False
    for host in list(st.get("shown", {})):
        picks = st["shown"][host]
        for placed in [p for p, o in picks.items() if o == name or p == name]:
            picks.pop(placed)
            changed = True
        if not picks:
            st["shown"].pop(host)
    if changed:
        _write(st)


def placed_options(host: str) -> list[dict]:
    """For the viewer: each design `host` places that has options, with the pick."""
    raw = store.read_raw(host)
    out = []
    for placed in dict.fromkeys(sp["design"] for sp in raw.get("parts", [])
                                if isinstance(sp, dict) and isinstance(sp.get("design"), str)):
        try:
            s = list_options(placed)
        except DesignError:
            continue
        if len(s["options"]) > 1:
            out.append({"placed": placed, "shows": shown_option(store.DESIGNS, host, placed),
                        "options": s["options"]})
    return out


# ---------------------------------------------------------------- compare

def _cm(mm: float) -> str:
    return f"{mm / 10:.1f}".rstrip("0").rstrip(".")


def _reach_problems(design) -> list[str]:
    """Items that stand outside every reach zone of the design (only where it has reach zones)."""
    reach = [z for z in design.parts if z.kind == "zone" and z.meta.get("zone") == "reach"]
    if not reach:
        return []
    out = []
    for it in design.parts:
        if it.kind != "item":
            continue
        cx, cy = (it.at[0] + it.max[0]) / 2, (it.at[1] + it.max[1]) / 2
        best = None
        for z in reach:
            zx, zy = (z.at[0] + z.max[0]) / 2, (z.at[1] + z.max[1]) / 2
            r = float(z.meta.get("reach_mm") or (z.max[0] - z.at[0]) / 2)
            d = math.hypot(cx - zx, cy - zy) - r
            if best is None or d < best[0]:
                best = (d, z)
        if best and best[0] > 1:
            out.append(f"{it.name} is {_cm(best[0])} cm beyond {best[1].name}.")
    return out


def checks_for(name: str) -> dict:
    """One design's checks, sorted for comparing: aisle widths, zone conflicts, failed reach, the rest."""
    d = store.load(name)
    aisles = []
    for z in d.parts:
        if z.kind == "zone" and z.meta.get("zone") == "aisle":
            w = zones.aisle_width(z)
            target, who, _ = zones.aisle_target(z)
            aisles.append({"name": z.name, "width_cm": float(_cm(w)), "target_cm": float(_cm(target)),
                           "ok": w >= target - 1e-6, "who": who})
    conflicts, other = [], []
    for i in d.issues:
        if i.get("zone") in ("door_swing", "keep_clear", "person", "stool"):
            conflicts.append(i["message"])
        elif i.get("zone") != "aisle":
            other.append(f"{i['level']}: {i['message']}")
    narrow = [i["message"] for i in d.issues if i.get("zone") == "aisle"]
    return {"aisles": aisles, "aisle_issues": narrow, "conflicts": conflicts, "reach": _reach_problems(d),
            "other": other, "size_cm": [float(_cm(v)) for v in d.bounds()["size"]]}


def _cell(items: list[str]) -> str:
    return "none" if not items else f"{len(items)}: " + " ".join(items)


def set_mtime(base: str) -> float:
    """Newest change in an option set (the base and its options), as the page's change marker."""
    return max(store.mtime(o["name"]) for o in list_options(base)["options"])


def compare(names: list[str], room: str | None = None, limit: int | None = MAX_COMPARE) -> dict:
    """Data for the side-by-side view and the Magpie page: per option its label, note and checks,
    plus `rows` (one per check, one cell per option) for the table under the pictures."""
    names = list(dict.fromkeys(names))
    if len(names) < 2 or (limit and len(names) > limit):
        raise DesignError(f"compare 2 to {limit or 'many'} options (got {len(names)})")
    bases = {base_of(n) for n in names}
    if len(bases) != 1:
        raise DesignError("those designs are not options of the same design")
    base = bases.pop()
    info = {o["name"]: o for o in list_options(base)["options"]}
    opts = []
    for n in names:
        if n not in info:
            raise DesignError(f"no option {n!r} of {base!r}")
        c = checks_for(n)
        if room:
            from . import rooms
            try:
                rooms.find(store.read_raw(n), room)
            except ValueError as e:
                raise DesignError(f"{n}: {e}") from None
        opts.append({**info[n], "checks": c})

    rows = []
    aisle_names = list(dict.fromkeys(a["name"] for o in opts for a in o["checks"]["aisles"]))
    for an in aisle_names:
        found = [next((x for x in o["checks"]["aisles"] if x["name"] == an), None) for o in opts]
        rows.append({"check": f"Aisle: {an}",
                     "cells": ["-" if not a else f"{a['width_cm']:g} cm" + ("" if a["ok"] else f" (wants {a['target_cm']:g})")
                               for a in found],
                     "ok": [a is None or a["ok"] for a in found]})
    for key, label in (("aisle_issues", "Aisle blocked"), ("conflicts", "Zone conflicts"), ("reach", "Failed reach"),
                       ("other", "Other warnings")):
        rows.append({"check": label, "cells": [_cell(o["checks"][key]) for o in opts],
                     "ok": [not o["checks"][key] for o in opts]})
    rows.append({"check": "Overall size (W x D x H cm)",
                 "cells": [" x ".join(f"{v:g}" for v in o["checks"]["size_cm"]) for o in opts],
                 "ok": [True] * len(opts)})
    return {"base": base, "room": room, "options": opts, "rows": rows}
