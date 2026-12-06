"""The house model (scripts/house_model.py) stays in step with designs/house.json and the plan areas."""
import importlib.util
import json
from pathlib import Path

from woodpecker import model

REPO = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("house_model", REPO / "scripts" / "house_model.py")
house = importlib.util.module_from_spec(spec)
spec.loader.exec_module(house)


def test_design_file_is_generated_from_the_script():
    assert json.loads((REPO / "designs" / "house.json").read_text()) == json.loads(json.dumps(house.build()))


def test_traced_rooms_match_the_plan_areas():
    off = [line for line in house.area_report() if not line.startswith("ok")]
    assert not off, off


def test_house_loads_clean_and_pages_go_to_digital_twin():
    d = model.load(REPO / "designs" / "house.json")
    assert not d.issues
    assert d.magpie_project == 38
    assert all(p.kind == "reference" for p in d.parts if p.group != "Furniture")


def test_furniture_is_placed_live_inside_its_room():
    d = model.load(REPO / "designs" / "house.json")
    rooms = {r[0]: r[5] for r in house.ROOMS}
    for fid, design, room, *_ in house.FURNITURE:
        ps = [p for p in d.parts if p.source == fid]
        assert ps and all(p.component == f"design:{design}" for p in ps), fid
        lo = [min(p.at[i] for p in ps) for i in range(3)]
        hi = [max(p.max[i] for p in ps) for i in range(3)]
        # back to drawing coordinates: plan y = DEPTH - Woodpecker y
        x0, x1, y0, y1 = lo[0], hi[0], house.DEPTH - hi[1], house.DEPTH - lo[1]
        assert any(rx0 <= x0 and x1 <= rx1 and ry0 <= y0 and y1 <= ry1 for rx0, ry0, rx1, ry1 in rooms[room]), (fid, lo, hi)
        assert lo[2] >= (0 if fid == "kitchen" else 20) - 1e-6, fid  # on the floor, not in it


def test_shell_is_exterior_only_and_fits_the_pad():
    shell = house.shell_parts()
    assert shell
    assert all("Interior wall" not in (p.get("role") or "") for p in shell)
    assert any(p["id"].startswith("g-e") for p in shell)  # long wall with the front door
    assert any(p["id"].startswith("g-s") for p in shell)  # short wall with the back door
    assert any(p["id"].startswith("porch-e") for p in shell)

    pad = house.shell_on_pad()
    assert all(p["id"].startswith("house-") for p in pad)
    # North-up site frame (Maps): +x east into the pad, +y north toward the road.
    # Short plan-south / back-door wall is the pad's west edge at x = 0.
    # Long plan-east / front-door wall faces the road at high y (not y = 0).
    short = [p for p in pad if p["id"].startswith("house-g-s")]
    assert short
    assert max(p["at"][0] + p["size"][0] for p in short) == 0
    long_north = [p for p in pad if p["id"].startswith("house-g-e")]
    assert long_north
    assert min(p["at"][1] for p in long_north) == house.NORTH_FACE - house.SOUTH_WEST - 284
    assert max(p["at"][1] + p["size"][1] for p in long_north) == house.NORTH_FACE - house.SOUTH_WEST
    # East face spans the short wall (~5.7 m), not the long facade
    assert max(p["at"][1] + p["size"][1] for p in short) < 7000
    # Living-room bay (plan west) sits south of y = 0, not north of the road wall
    bay = [p for p in pad if p["id"].startswith("house-g-bw")]
    assert bay and max(p["at"][1] + p["size"][1] for p in bay) <= 0


def test_garage_designs_embed_the_house_shell():
    for name in ("carport-2car", "carport-1car-20m2", "carport-office", "garage-2car"):
        raw = json.loads((REPO / "designs" / f"{name}.json").read_text())
        ids = {p["id"] for p in raw["parts"]}
        assert "house" not in ids  # old flat stub
        assert any(i.startswith("house-g-e") for i in ids)
        assert "wall" in raw["materials"]
        d = model.load(REPO / "designs" / f"{name}.json")
        assert not d.issues, (name, d.issues)


def test_garage_site_is_north_up_like_the_map():
    """Top view must match Google Maps: road/high y at the top, house west of the pad, cars nose north."""
    for name in ("carport-2car", "carport-1car-20m2", "carport-office", "garage-2car"):
        raw = json.loads((REPO / "designs" / f"{name}.json").read_text())
        pad = next(p for p in raw["parts"] if p["id"] == "pad")
        # Rectangular pad body sits below the road edge (PAD_N = 6100), not growing from y = 0 upward as garden
        assert pad["at"][1] > 0, name
        assert pad["at"][1] + pad["size"][1] == 6100, name
        long_n = [p for p in raw["parts"] if p["id"].startswith("house-g-e")]
        assert min(p["at"][1] for p in long_n) > 5000, name  # front-door wall faces the road
        for p in raw["parts"]:
            if p.get("group") == "Cars" and p.get("component"):
                assert p.get("rotate") == {"axis": "z", "deg": 180}, (name, p["id"])
                assert p["at"][1] > 5000, (name, p["id"])  # nose near the road
        d = model.load(REPO / "designs" / f"{name}.json")
        # House mass is west of the pad (x < 0); garage/carport structure is on the pad (x > 0)
        house_x = [pt.max[0] for pt in d.parts if pt.id.startswith("house-g-s")]
        assert house_x and max(house_x) <= 0, name
        frame = [pt for pt in d.parts if pt.id.startswith(("post_front", "beam_front", "g_front", "slab"))]
        assert frame and min(pt.at[0] for pt in frame) >= 0, name


# ---------------------------------------------------------------- electrical fixtures (HOUSE-2)
el = house.electrical


def test_fixture_ids_unique_and_circuits_known():
    ids = [fx[0] for fx in el.FIXTURES]
    assert len(ids) == len(set(ids))
    for fid, _, _, kind, *_rest in el.FIXTURES:
        circuit = _rest[3]
        if kind in ("data", "phone", "antenna"):
            assert circuit is None, fid
        else:
            assert circuit is None or circuit in el.CIRCUITS, fid


def test_every_fixture_sits_in_its_room_or_outside():
    rooms = {r[0]: r[5] for r in house.ROOMS}
    rooms["stairwell"] = [[5773, 4034, 8166, 6234]]
    indoor = {f: [rc for r in house.ROOMS if r[1] == f and r[6] != "outside" for rc in r[5]] for f in house.LEVEL}

    def inside(rects, x, y):
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in rects)

    for fx, x0, y0, z0, x1, y1, z1 in el.placed(house.WALLS, house.BLOCKS, house.ROOMS, house.LEVEL):
        fid, f, room = fx[:3]
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if room == "OUT":
            assert not inside(indoor[f], cx, cy), fid
        else:
            assert inside(rooms[room], cx, cy), (fid, room, cx, cy)
        lv = house.LEVEL[f]
        assert lv["z"] <= z0 < z1 <= lv["z"] + el.CEILING, fid


def test_numbered_sockets_match_the_drawings():
    labels = [fx[9] for fx in el.FIXTURES]
    expected = ([f"9P{i}" for i in range(1, 7)] + [f"11P{i}" for i in range(1, 11)]
                + [f"12P{i}" for i in range(1, 11)] + [f"13P{i}" for i in range(1, 13)]
                + [f"27P{i}" for i in range(1, 4)] + ["5P", "6P", "7P", "8P"])
    for lab in expected:
        assert labels.count(lab) == 1, lab


def test_fixtures_are_in_the_design():
    raw = json.loads((REPO / "designs" / "house.json").read_text())
    parts = [p for p in raw["parts"] if p["id"].startswith("el-")]
    assert len(parts) == len(el.FIXTURES)
    assert all(p["material"] in el.MATERIALS for p in parts)
    assert all("2006" in p["role"] for p in parts)


# ---------------------------------------------------------------- full house beside the carport
_hc_spec = importlib.util.spec_from_file_location("house_carport", REPO / "scripts" / "house_carport.py")
hc = importlib.util.module_from_spec(_hc_spec)
_hc_spec.loader.exec_module(hc)


def _overlaps_xy(a, b):
    return all(a.at[i] < b.max[i] and b.at[i] < a.max[i] for i in range(2))


def test_house_carport_designs_are_generated_and_load_clean():
    for name, side in (("house-carport", False), ("house-carport-side-entrance", True)):
        assert json.loads((REPO / "designs" / f"{name}.json").read_text()) == json.loads(json.dumps(hc.design(side))), name
        d = model.load(REPO / "designs" / f"{name}.json")
        assert not d.issues, (name, d.issues)
        ids = {p["id"] for p in json.loads((REPO / "designs" / f"{name}.json").read_text())["parts"]}
        # whole house (interior walls, both floors, stair), not just the shell
        assert {"house-g-i3-1", "house-u-i1-1", "house-tread-1", "post_front"} <= ids, name
        assert not any(i.startswith("house-el-") for i in ids)


def test_side_entrance_route_is_clear():
    walls, rooms, _ = hc.side_entrance_layout()
    w = {x[0]: x for x in walls}
    # The sink-room door that opened out of the WC is gone; the corridor opens into the hall.
    assert not any("Sink room" in o["name"] for o in w["g-i3"][4])
    gap = next(o for o in w["g-i3"][4] if o["t"] == "o")
    assert hc.CORR_X0 <= gap["a"] and gap["b"] <= hc.CORR_X1
    assert gap["b"] - gap["a"] >= 900
    # Corridor at least 1 m clear; WC west wall sits east of it.
    assert hc.CORR_X1 - hc.CORR_X0 >= 1000 and w["g-i6"][3][0] >= hc.CORR_X1
    # The back door (x 6483-7383 on the south wall) opens into the back hall, not the plant cupboard.
    back = next(o for o in w["g-s"][4] if o["name"] == "Back door")
    assert back["b"] < hc.CUP_X0
    a = hc.area_report()
    assert a["wc0"] >= 1.5 and a["tagaesik"] > 5


def test_cars_clear_the_back_step_only_in_the_concept():
    for name, blocked in (("house-carport", True), ("house-carport-side-entrance", False)):
        d = model.load(REPO / "designs" / f"{name}.json")
        step = next(p for p in d.parts if p.id == "house-porch-s-floor")
        hit = any(_overlaps_xy(p, step) for p in d.parts if p.id.startswith(("multivan", "alltrack", "cargo")))
        assert hit is blocked, name


# Where the kitchen fittings stood while house_model.py generated them (plan coordinates,
# [x0, y0, x1, y1, z0, z1]); the placed `kitchen` design must put them in the same spot (within 1 mm).
KITCHEN_BEFORE = {
    "island": [5616, 284, 6516, 2294, 0, 900],
    "hob": [5946, 1084, 6466, 1954, 900, 915],
    "oven_cabinet": [7566, 284, 8166, 904, 0, 900],
    "window_counter_1": [7566, 904, 8166, 1544, 0, 900],
    "sink": [7566, 1544, 8166, 1884, 0, 900],
    "window_counter_2": [7566, 1884, 8166, 1929, 0, 900],
    "drainer": [7566, 1929, 8166, 2089, 0, 900],
    "window_counter_3": [7566, 2089, 8166, 3205, 0, 900],
    "corner_counter": [7566, 3205, 8166, 3840, 0, 900],
    "return_counter": [7061, 3205, 7566, 3840, 0, 900],
    "fridge": [6151, 3120, 7061, 3840, 0, 1800],
}


def _seed():
    spec = importlib.util.spec_from_file_location("kitchen_seed", REPO / "scripts" / "kitchen_seed.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_kitchen_is_a_placed_design_at_the_same_positions_as_before():
    d = model.load(REPO / "designs" / "house.json")
    assert not d.issues
    assert not [b for b in house.BLOCKS if b[0].startswith(("kitchen-", "kc-"))]  # no longer generated
    got = {p.id.split("/", 1)[1]: p for p in d.parts if p.source == "kitchen"}
    assert set(got) == set(KITCHEN_BEFORE)
    for pid, (x0, y0, x1, y1, z0, z1) in KITCHEN_BEFORE.items():
        p = got[pid]
        have = [p.at[0], house.DEPTH - p.max[1], p.max[0], house.DEPTH - p.at[1], p.at[2], p.max[2]]
        assert all(abs(a - b) <= 1 for a, b in zip(have, (x0, y0, x1, y1, z0, z1))), (pid, have)


def test_kitchen_design_is_ordinary_and_matches_the_seed():
    seed = _seed()
    assert house.KITCHEN_AT == seed.origin(seed.rects(house.MEASUREMENTS))
    k = model.load(REPO / "designs" / "kitchen.json")  # opens on its own
    assert not k.issues and {p.id for p in k.parts} == set(KITCHEN_BEFORE)
    assert all(p.group == "Kitchen" for p in k.parts)


def test_kitchen_seed_never_overwrites_an_edited_kitchen(tmp_path):
    import subprocess
    import sys
    (tmp_path / "kitchen.json").write_text("{}")
    r = subprocess.run([sys.executable, str(REPO / "scripts" / "kitchen_seed.py"), str(tmp_path)], capture_output=True, text=True)
    assert r.returncode != 0 and (tmp_path / "kitchen.json").read_text() == "{}"


def test_kitchen_is_its_own_layer():
    d = model.load(REPO / "designs" / "house.json")
    assert {p.id for p in d.parts if p.group == "Kitchen"} == {p.id for p in d.parts if p.source == "kitchen"}
    assert {"kitchen/island", "kitchen/hob", "kitchen/sink", "kitchen/fridge"} <= {p.id for p in d.parts if p.group == "Kitchen"}


def test_measurements_file_is_used_by_the_script():
    m = house.MEASUREMENTS
    for key, v in m.items():
        if not key.startswith("_") and key not in ("kitchen", "room_labels"):
            assert v["source"] and v["date"], key
    wall = next(w for w in house.WALLS if w[0] == "g-i1")
    assert house.EAST_INNER - wall[3][0] == m["g_i1_from_east_wall"]["value"] == 2540
    win = next(o for w in house.WALLS if w[0] == "g-e" for o in w[4] if o["name"] == "Kitchen window")
    assert (win["sill"], win["head"]) == (m["kitchen_east_window_sill"]["value"], m["kitchen_east_window_head"]["value"]) == (965, 2035)
    # a new measurement is data: rerun the script's module with a changed file and the wall follows
    import json as _json
    import tempfile
    changed = _json.loads(_json.dumps(m))
    changed["g_i1_from_east_wall"]["value"] = 2600
    src = (REPO / "scripts" / "house_model.py").read_text()
    with tempfile.TemporaryDirectory() as t:
        (Path(t) / "house_measurements.json").write_text(_json.dumps(changed))
        (Path(t) / "house_model.py").write_text(src)
        (Path(t) / "house_electrical.py").write_text((REPO / "scripts" / "house_electrical.py").read_text())
        sp = importlib.util.spec_from_file_location("hm2", Path(t) / "house_model.py")
        mod = importlib.util.module_from_spec(sp)
        sp.loader.exec_module(mod)
    assert next(w for w in mod.WALLS if w[0] == "g-i1")[3][0] == 8166 - 2600


def test_room_labels_are_data_with_a_source():
    k = house.MEASUREMENTS["room_labels"]["kook"]
    assert k["source"] and k["date"] and k["walls"]["right"] == "window wall"
    rooms = {r["id"]: r for r in house.room_entries()}
    assert rooms["kook"]["walls"] == k["walls"] and rooms["kook"]["label"] == "kitchen"
    assert set(rooms) == {r[0] for r in house.ROOMS if r[6] != "outside"}
    for r in rooms.values():
        x0, y0, x1, y1 = r["rect"]
        assert x0 < x1 and y0 < y1 and 0 <= y0 and y1 <= house.DEPTH


def test_kitchen_south_wall_runs_2540_from_the_east_wall():
    d = model.load(REPO / "designs" / "house.json")
    wall = next(w for w in house.WALLS if w[0] == "g-i1")
    fridge = next(p for p in d.parts if p.id == "kitchen/fridge")
    assert fridge.at[0] - wall[3][0] == 525


def test_system_layers_use_the_agreed_group_names():
    layers = house.layers
    assert layers.SYSTEM_GROUPS == ("Electrical", "Heating", "Gas", "Water", "Sewer", "Ventilation", "Outdoor services")
    d = json.loads((REPO / "designs" / "house.json").read_text())
    groups = {p.get("group") for p in d["parts"]}
    assert "Electrical" in groups
    # no stray per-floor spellings: anything called Electrical/Heating/... is exactly a system name
    for g in groups:
        for s in layers.SYSTEM_GROUPS:
            if g and g.lower().startswith(s.lower()):
                assert g == s or g in layers.SUBGROUPS, g
    assert all(p["group"] == "Electrical" for p in d["parts"] if p["id"].startswith("el-"))
    assert set(layers.SYSTEM_COLORS) == set(layers.SYSTEM_GROUPS)


def test_heating_layer_is_drawn_2007_design_with_hidden_alternative():
    d = json.loads((REPO / "designs" / "house.json").read_text())
    ht = [p for p in d["parts"] if p["id"].startswith("ht-")]
    ids = {p["id"] for p in ht}
    assert {"ht-boiler", "ht-manifold-1", "ht-manifold-2", "ht-manifold-rad"} <= ids
    assert sum(1 for i in ids if i.startswith("ht-rad-")) == 5
    assert {p["group"] for p in ht} == {"Heating", "Heating, alternative design"}
    assert d["hidden_groups"] == ["Heating, alternative design"]
    for p in ht:
        assert "Drawn (2007 design)" in p["role"] and "not checked as built" in p["role"], p["id"]
    assert any("6 actuators" in p.get("notes", "") for p in ht if p["id"] in ("ht-manifold-1", "ht-g-k7"))
    # issue A upstairs loops are only in the alternative group
    assert all(p["group"] == "Heating, alternative design" for p in ht if p["id"].startswith("ht-alt-"))


def test_every_heating_part_lies_inside_its_room():
    ht = house.heating
    rooms = {r[0]: r for r in house.ROOMS}

    def inside(r, rect):
        return any(x0 <= rect[0] and rect[2] <= x1 and y0 <= rect[1] and rect[3] <= y1 for x0, y0, x1, y1 in r[5])

    for loop in ht.LOOPS:
        assert loop[1] == rooms[loop[7][0][0]][1], loop[0]
        for rid, rect in ht.loop_regions(house.ROOMS, loop):
            assert inside(rooms[rid], rect), (loop[0], rid)
    for rad in ht.RADIATORS:
        assert inside(rooms[rad[1]], ht.radiator_rect(house.ROOMS, rad)), rad[0]
    for pid, f, rid, _n, rect, *_ in ht.EQUIPMENT:
        assert rooms[rid][1] == f and inside(rooms[rid], rect), pid
    # ground-floor loops K.1-K.7 and upstairs issue B K.1-K.2 are all there
    assert sorted(l[3] for l in ht.LOOPS if l[1] == 0) == list(range(1, 8))
    assert sorted(l[3] for l in ht.LOOPS if l[2] == "Heating" and l[1] == 1) == [1, 2]


def test_ventilation_layer_has_unit_ducts_and_numbered_terminals():
    d = json.loads((REPO / "designs" / "house.json").read_text())
    vt = [p for p in d["parts"] if p["id"].startswith("vt-")]
    ids = {p["id"] for p in vt}
    assert "vt-sv1" in ids
    assert "vt-d-riser-v" in ids
    for n in list(range(101, 107)) + list(range(201, 210)):
        assert f"vt-{n}" in ids, n
    groups = {p["group"] for p in vt}
    assert groups == {"Ventilation", "Ventilation, supply", "Ventilation, extract"}
    assert {p["group"] for p in vt if p["id"].startswith("vt-1") or p["id"].startswith("vt-2")} == {
        "Ventilation, supply", "Ventilation, extract"}
    for p in vt:
        assert "Drawn (2007 passport plan)" in p["role"], p["id"]
    # measured airflows appear on the terminals
    assert any("23 l/s" in p["role"] for p in vt if p["id"] == "vt-101")
    assert any("22 l/s" in p["role"] for p in vt if p["id"] == "vt-208")


def test_every_ventilation_terminal_sits_inside_its_room():
    vt = house.ventilation
    rooms = {r[0]: r for r in house.ROOMS}

    def contains(r, x, y):
        return any(x0 <= x <= x1 and y0 <= y <= y1 for x0, y0, x1, y1 in r[5])

    for t in vt.TERMINALS:
        tid, f, rid, side, typ, q, cx, cy, w, d, _ = t
        assert rooms[rid][1] == f, tid
        assert contains(rooms[rid], cx, cy), (tid, cx, cy)
        x0, y0, x1, y1 = vt._terminal_rect(t)
        assert contains(rooms[rid], (x0 + x1) / 2, (y0 + y1) / 2), tid
        assert side in ("supply", "extract") and q > 0 and typ
    # unit in the plant room
    _, f, rid, rect, *_ = vt.UNIT
    assert rooms[rid][1] == f and rid == "tehnoruum"
    cx, cy = (rect[0] + rect[2]) / 2, (rect[1] + rect[3]) / 2
    assert contains(rooms[rid], cx, cy)


def test_gas_layer_has_indoor_route_and_outdoor_pipe():
    """HOUSE-13: Gas layer from ground valve to boiler and hob."""
    d = json.loads((REPO / "designs" / "house.json").read_text())
    gas = [p for p in d["parts"] if p.get("group") == "Gas"]
    ids = {p["id"] for p in gas}
    assert any(i.startswith("gas-1-") for i in ids), "outdoor PE 32"
    assert "gas-rma" in ids
    for need in ("gas-ball-entry", "gas-solenoid", "gas-regulator", "gas-filter", "gas-meter",
                 "gas-cu22-boiler", "gas-cu15-hob", "gas-ball-hob", "gas-grill-point"):
        assert need in ids, need
    indoor = [p for p in gas if p["id"].startswith("gas-") and not (
        p["id"].startswith("gas-1-") or p["id"].startswith("gas-2-") or p["id"].startswith("gas_fitting"))]
    for p in indoor:
        assert "Drawn (2007 design)" in p["role"], p["id"]
    outdoor = [p for p in gas if p["id"].startswith("gas-1-") or p["id"].startswith("gas-2-")]
    assert outdoor and all("measured 2007" in p["role"] for p in outdoor)
    meter = next(p for p in gas if p["id"] == "gas-meter")
    assert "Intergaz BK-G4MT" in meter["name"] and "Intergaz" in meter["role"]
    filtr = next(p for p in gas if p["id"] == "gas-filter")
    assert "Dungs GF 507/1" in filtr["name"]
    # thin cylinders at drawn diameters
    assert next(p for p in gas if p["id"] == "gas-cu15-hob")["size"][1] == 15.0
    assert next(p for p in gas if p["id"] == "gas-cu22-boiler")["size"][1] == 22.0
    assert next(p for p in gas if p["id"] == "gas-rma")["size"][1] == 33.7


def test_cad_positions_are_marked_in_the_parts():
    """HOUSE-11: fixtures placed from the as-built CAD say so in their notes; the rest say they were traced."""
    from house_electrical_cad import CAD_POSITIONS
    ids = {fx[0] for fx in el.FIXTURES}
    assert CAD_POSITIONS and set(CAD_POSITIONS) <= ids
    assert all(d <= 700 for *_, d in CAD_POSITIONS.values())
    raw = json.loads((REPO / "designs" / "house.json").read_text())
    for p in raw["parts"]:
        if p["id"].startswith("el-"):
            assert (p["notes"].startswith("Position from the as-built CAD")) == (p["id"] in CAD_POSITIONS), p["id"]
