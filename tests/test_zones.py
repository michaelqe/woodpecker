"""Zones (aisle, reach, door swing, keep-clear, person, stool) and small items."""
import asyncio
import json
import shutil
from pathlib import Path

import pytest

from woodpecker import cutlist, mcp_server, render, rooms, store, zones
from woodpecker.model import DesignError

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture()
def home(tmp_path, monkeypatch):
    shutil.copytree(REPO / "designs", tmp_path / "designs")
    shutil.copytree(REPO / "catalog", tmp_path / "catalog")
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr(store, "DESIGNS", tmp_path / "designs")
    monkeypatch.setattr(store, "STATE", tmp_path / ".woodpecker")
    return tmp_path


def call(name, args):
    return asyncio.run(mcp_server.mcp.call_tool(name, args))


def payload(result):
    sc = getattr(result, "structured_content", None)
    if sc is not None:
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    return json.loads(result.content[0].text)


def messages(name):
    return [i["message"] for i in store.load(name).issues]


@pytest.fixture()
def lane(home):
    """Two 2 m counters facing each other across a 1.05 m lane, and a hob on the left one."""
    store.create("lane", "Lane", "test")
    store.set_material("lane", "block", {"name": "Block", "kind": "hardware"})
    for sid, x in (("left_counter", 0), ("right_counter", 1650)):
        store.add_part("lane", {"id": sid, "name": sid.replace("_", " ").title(), "material": "block",
                                "size": [600, 2000, 900], "at": [x, 0, 0], "role": "test"})
    return "lane"


def test_aisle_between_two_parts_is_105_against_120(lane):
    d = store.add_zone(lane, "aisle", between=["left counter", "right counter"], people=2)
    z = next(p for p in d.parts if p.kind == "zone")
    assert z.size[0] == 1050 and z.meta["across"] == "x"
    assert any(m == "Aisle between Left Counter and Right Counter is 105 cm wide, but 120 cm is wanted "
                    "for two people (120 cm for two people is Woodpecker's default (WOOD-22); "
                    "change it with min_mm)." for m in messages(lane))


def test_aisle_wide_enough_for_one_cook_has_no_issue(lane):
    store.add_zone(lane, "aisle", between=["left counter", "right counter"], people=1)
    assert not [m for m in messages(lane) if "wide" in m]
    store.add_zone(lane, "aisle", at=[600, 0], size=[1050, 2000], people=1, min_mm=1100, label="Tight")
    assert any("Tight is 105 cm wide, but 110 cm is wanted for one cook (target set by hand)" in m
               for m in messages(lane))


def test_part_standing_in_the_aisle_is_reported(lane):
    store.add_part(lane, {"id": "crate", "name": "Crate", "material": "block", "size": [300, 300, 300],
                          "at": [800, 500, 0], "role": "test"})
    store.add_zone(lane, "aisle", between=["left counter", "right counter"], people=1)
    assert any(m.startswith("Crate is 30 cm inside Aisle between") for m in messages(lane))


def test_door_swing_hit_and_miss(lane):
    # a 40 cm door hinged at the left counter's face, opening into the lane: free, then blocked
    store.add_zone(lane, "door_swing", hinge=[600, 100], width_mm=400, direction_deg=0, sweep_deg=90,
                   height_mm=800, label="Oven door swing")
    assert not [m for m in messages(lane) if "door swing" in m.lower()]
    store.add_part(lane, {"id": "crate", "name": "Crate", "material": "block", "size": [300, 300, 300],
                          "at": [800, 200, 0], "role": "test"})
    hit = [m for m in messages(lane) if "Oven door swing hits Crate" in m]
    assert hit and "cm into it" in hit[0]


def test_door_swing_ignores_its_own_part_and_counts_other_parts(lane):
    store.add_zone(lane, "door_swing", hinge=[600, 100], width_mm=400, sweep_deg=90, height_mm=800,
                   of="left counter", label="Cabinet door swing")
    # the sector overlaps nothing but the counter's own face (touching): and `of` is never counted
    assert not [m for m in messages(lane) if "hits" in m]
    store.add_zone(lane, "door_swing", hinge=[600, 100], width_mm=400, sweep_deg=90, height_mm=800,
                   direction_deg=180, label="Backwards swing")  # swings into the counter itself
    assert any("Backwards swing hits Left Counter" in m for m in messages(lane))


def test_keep_clear_around_a_hob(lane):
    store.add_part(lane, {"id": "hob", "name": "Hob", "material": "block", "size": [600, 500, 50],
                          "at": [0, 700, 900], "role": "test"})
    d = store.add_zone(lane, "keep_clear", of="hob")
    z = next(p for p in d.parts if p.kind == "zone")
    assert z.meta["margin_mm"] == 300 and z.at[1] == 400 and z.max[1] == 1200   # front + side, no back margin
    assert not [m for m in messages(lane) if "keep-clear" in m.lower()]        # counters are below it
    store.add_item(lane, "Kettle", [220, 160, 250], at=[200, 500, 950])
    out = [m for m in messages(lane) if "Kettle" in m]
    assert out == ["Kettle is 4 cm from Hob, inside Keep-clear around Hob; 30 cm is meant to stay empty."]
    # beyond 30 cm it is fine
    store.update_part(lane, "kettle", {"at": [200, 100, 950]})
    assert not [m for m in messages(lane) if "Kettle" in m]


def test_stool_and_person_footprints(lane):
    store.add_zone(lane, "stool", at=[1000, 1000], label="Stool in the lane")
    assert not [m for m in messages(lane) if "Stool" in m]
    store.add_zone(lane, "stool", at=[1000, 1000], size=[350, 350, 450], label="Stool by the counter", z=0)
    store.add_zone(lane, "person", at=[560, 800], label="Anna")        # 56 cm in: overlaps the left counter
    m = [m for m in messages(lane) if m.startswith("Anna overlaps Left Counter")]
    assert m and "does not fit there" in m[0]
    assert not [m for m in messages(lane) if m.startswith("Stool")]


def test_reach_sizes_and_defaults(lane):
    d = store.add_zone(lane, "reach", at=[1000, 1000], who="child")
    z = next(p for p in d.parts if p.kind == "zone")
    assert z.meta["reach_mm"] == 350 and z.size[:2] == (700, 700) and z.shape == "cylinder"
    d = store.add_zone(lane, "reach", at=[1000, 1000], reach_mm=600, label="Long arm")
    assert next(p for p in d.parts if p.id == "long_arm").size[0] == 1200
    with pytest.raises(DesignError):
        store.add_zone(lane, "reach", at=[0, 0], who="giant")


def test_zones_are_not_built_bought_weighed_or_counted(lane):
    before_bounds = store.load(lane).bounds(include_reference=False)
    store.add_zone(lane, "aisle", between=["left counter", "right counter"], people=1)
    store.add_zone(lane, "stool", at=[1000, 1000])
    d = store.load(lane)
    assert d.bounds(include_reference=False) == before_bounds
    assert store.add_item(lane, "Kettle", [100, 100, 100], at=[0, 0, 900]).bounds(include_reference=False) == before_bounds
    cl = cutlist.cut_list(d)
    assert not cl["rows"] and not cl["bought"]
    assert "Zones" == next(p.group for p in d.parts if p.kind == "zone")
    assert not [i for i in d.issues if "overlap" in i["message"]]   # zones never trip the overlap check


def test_zone_errors_are_plain(lane):
    with pytest.raises(DesignError, match="unknown zone"):
        store.add_zone(lane, "moat")
    with pytest.raises(DesignError, match="gap between"):
        store.add_zone(lane, "aisle", between=["left counter", "left counter"])
    with pytest.raises(DesignError, match="hinge"):
        store.add_zone(lane, "door_swing")
    with pytest.raises(DesignError):
        store.add_zone(lane, "aisle", at=[0, 0], size=[500, 500], people=3)
    with pytest.raises(DesignError, match="zone"):
        store.add_zone(lane, "stool", at=[0, 0], colour="red")


def test_item_is_a_solid_box_listed_only_with_a_price(lane):
    d = store.add_item(lane, "Bread machine", [340, 280, 310], on="left counter", typical=True)
    p = next(p for p in d.parts if p.kind == "item")
    assert p.at == (130, 860, 900) and p.meta["typical"] is True
    assert not cutlist.cut_list(d)["rows"] and not cutlist.cut_list(d)["bought"]
    store.add_item(lane, "Toaster", [300, 180, 190], at=[100, 100, 900], price_eur=25)
    b = cutlist.cut_list(store.load(lane))["bought"]
    assert [(x["item"], x["qty"], x["price"]["amount"]) for x in b] == [("Toaster", 1, 25.0)]
    # an item sunk into the counter is an ordinary overlap
    store.add_item(lane, "Sunk", [100, 100, 100], at=[100, 100, 850])
    assert any("Sunk" in m and "overlap" in m for m in messages(lane))
    with pytest.raises(DesignError):
        store.add_item(lane, "Flat", [100, 100, 0])


def test_household_catalog_is_typical_and_unpriced(home):
    from woodpecker import catalog
    hh = [i for i in catalog.all_items().values() if i.get("category") == "household"]
    assert {"household-kettle", "household-toaster", "household-bread-machine",
            "household-dish-drainer", "household-spice-rack"} <= {i["id"] for i in hh}
    store.create("tiny", "Tiny", "")
    store.add_part("tiny", {"id": "kettle", "component": "household-kettle", "at": [0, 0, 0], "role": "t"})
    d = store.load("tiny")
    assert cutlist.cut_list(d)["bought"] == []          # typical size, no price: not shopping
    assert zones.item_order(d)["items"][0]["name"] == "kettle"


def test_front_to_back_order_names_what_is_in_front(lane):
    store.add_item(lane, "Bread machine", [340, 280, 310], at=[100, 100, 900])
    store.add_item(lane, "Kettle", [220, 160, 250], at=[160, 600, 900])
    out = zones.item_order(store.load(lane))
    first, second = out["items"]
    assert (first["name"], first["from_front_mm"], first["to_back_mm"]) == ("Bread machine", 100, 380)
    assert second["name"] == "Kettle" and second["behind"] == [{"name": "Bread machine", "height_mm": 310.0}]
    assert second["words"] == ("Kettle: 60 to 76 cm from the front (16 cm deep), 25 cm high; "
                               "behind Bread machine (31 cm high).")
    # the tool says the same
    res = call("wp_list_items", {"name": lane})
    assert "behind Bread machine" in json.dumps(payload(res))


def test_tools_add_zone_and_item(lane):
    r = call("wp_add_zone", {"name": lane, "kind": "aisle", "between": ["left counter", "right counter"],
                             "people": 2})
    sc = payload(r)
    assert sc["added"] == "aisle_between_left_counter_and_right_counter"
    chk = payload(call("wp_check", {"name": lane}))
    assert any("105 cm wide, but 120 cm" in i["message"] for i in chk["issues"])
    call("wp_add_item", {"name": lane, "label": "Kettle", "size_mm": [220, 160, 250], "on": "left counter"})
    assert "wp_add_zone" in mcp_server.INSTRUCTIONS and "wp_add_item" in mcp_server.INSTRUCTIONS


def test_kitchen_copy_aisle_between_window_counter_and_island(home):
    """The ticket's check: 105 cm between the window counter and the island, against 120 for two."""
    store.create("kitchen-try", "Kitchen try", "", copy_from="kitchen")
    d = store.add_zone("kitchen-try", "aisle", between=["window counter", "island"], people=2)
    assert any("105 cm wide, but 120 cm is wanted for two people" in i["message"] for i in d.issues)


def test_room_picture_with_items_and_zones_renders(home):
    store.create("lane2", "Lane 2", "")
    store.add_item("lane2", "Kettle", [220, 160, 250], at=[100, 100, 0])
    store.add_zone("lane2", "stool", at=[800, 800])
    png = render.render(store.load("lane2"), "top")
    assert png[:4] == b"\x89PNG"


def test_placed_design_keeps_its_zones_as_zones(home):
    store.create("lane3", "Lane 3", "")
    store.add_part("lane3", {"id": "kitchen", "design": "kitchen", "at": [0, 0, 0], "role": "t"})
    d = store.load("lane3")
    assert not [p for p in d.parts if p.kind == "zone"]
    store.add_zone("lane3", "stool", at=[5000, 5000])
    assert [p.kind for p in store.load("lane3").parts if p.name == "Stool"] == ["zone"]


def test_room_picture_labels_items_front_to_back(lane):
    raw = store.read_raw(lane)
    raw["rooms"] = [{"id": "lane", "name": "Lane", "rect": [0, 0, 2250, 2000], "walls": {"top": "back wall"}}]
    store.write(lane, raw)
    store.add_item(lane, "Bread machine", [340, 280, 310], at=[100, 100, 900])
    store.add_item(lane, "Kettle", [220, 160, 250], at=[160, 600, 900])
    d = store.load(lane)
    order = zones.item_order(d, rooms.find(d.raw, "lane"))
    assert [i["name"] for i in order["items"]] == ["Bread machine", "Kettle"]
    calls = []
    real = render.ImageDraw.ImageDraw.text
    render.ImageDraw.ImageDraw.text = lambda self, xy, text, *a, **k: (calls.append(text), real(self, xy, text, *a, **k))[1]
    try:
        png = render.render(d, "top", room=rooms.find(d.raw, "lane"), labels=True)
    finally:
        render.ImageDraw.ImageDraw.text = real
    assert png[:4] == b"\x89PNG"
    assert "1. Bread machine" in calls and "2. Kettle" in calls
    assert "10-38 cm from front, 31 high" in calls


def test_viewer_endpoints_add_zone_and_item(lane):
    import threading
    import urllib.request
    from woodpecker import server
    httpd = server.Server(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body):
        req = urllib.request.Request(base + path, json.dumps(body).encode(), {"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(req))

    try:
        out = post(f"/api/designs/{lane}/zone", {"kind": "aisle", "between": ["left counter", "right counter"], "people": 2})
        assert out["added"] == "aisle_between_left_counter_and_right_counter"
        assert any("105 cm wide, but 120 cm" in i["message"] for i in out["design"]["issues"])
        out = post(f"/api/designs/{lane}/item", {"label": "Kettle", "size_mm": [220, 160, 250], "on": "left counter",
                                                  "typical": True})
        assert out["added"] == "kettle"
        items = json.load(urllib.request.urlopen(f"{base}/api/designs/{lane}/items"))
        assert items["items"][0]["name"] == "Kettle"
        cat = json.load(urllib.request.urlopen(f"{base}/api/catalog?q=household"))
        assert {c["category"] for c in cat} == {"household"} and all(c["assumed"] for c in cat)
    finally:
        httpd.shutdown()
