"""Room view, tape measure (wp_measure) and which design a Talk page belongs to."""
import asyncio
import io
import json
import shutil
from pathlib import Path

import pytest
from PIL import Image

from woodpecker import magpie, mcp_server, measure, render, rooms, store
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
    async def go():
        return await mcp_server.mcp.call_tool(name, args)
    return asyncio.run(go())


def payload(result):
    """The tool's value: structured content when there is one, else the JSON in its text."""
    sc = getattr(result, "structured_content", None)
    if sc is not None:
        return sc.get("result", sc) if isinstance(sc, dict) and set(sc) == {"result"} else sc
    texts = [json.loads(c.text) for c in result.content]
    return texts[0] if len(texts) == 1 and not isinstance(texts[0], list) else (texts[0] if len(texts) == 1 else texts)


def test_island_to_window_counter_is_1050_mm_in_the_kitchen(home):
    g = measure.gap(store.load("kitchen"), "island", "window_counter_3")
    assert g["gap_mm"] == {"x": 1050.0, "y": 0.0, "z": 0.0}
    assert g["clear_mm"] == 1050.0
    assert g["words"].startswith("105 cm between Island and Window counter")


def test_measure_by_name_uses_the_closest_of_several_parts(home):
    g = measure.gap(store.load("kitchen"), "Island", "window counter")  # two parts share that name
    assert g["clear_mm"] == 1050.0


def test_measure_through_the_tool_and_in_the_house(home):
    out = payload(call("wp_measure", {"name": "kitchen", "a": "island", "b": "window counter"}))
    assert out["clear_mm"] == 1050.0 and "105 cm" in out["words"]
    # the placed kitchen in the house gives the same number, with its prefixed ids
    h = measure.gap(store.load("house"), "kitchen/island", "kitchen/window_counter_3")
    assert h["clear_mm"] == 1050.0


def test_measure_diagonal_and_overlap_and_errors(home):
    d = store.load("tv-cart")
    ids = [p.id for p in d.parts]
    a, b = ids[0], ids[0]
    with pytest.raises(DesignError, match="different"):
        measure.gap(d, a, b)
    with pytest.raises(DesignError, match="no part"):
        measure.gap(d, a, "no-such-thing")
    k = store.load("kitchen")
    # island (south end) and the fridge are apart in two directions or touching: never negative
    g = measure.gap(k, "island", "fridge")
    assert all(v >= 0 for v in g["gap_mm"].values())


def test_house_rooms_have_plain_words_for_walls(home):
    d = store.load("house")
    assert not d.issues
    k = rooms.find(d.raw, "kitchen")
    assert k["id"] == "kook"
    assert set(k["walls"].values()) >= {"window wall", "fridge wall", "dining side"}
    assert any(m["label"] == "doorway" for m in k["marks"])
    assert "window wall at the right" in rooms.orientation(k)
    with pytest.raises(ValueError, match="rooms:"):
        rooms.find(d.raw, "no such room")
    assert d.to_dict(geometry=False)["rooms"], "the viewer gets the rooms"


def test_room_view_keeps_only_that_rooms_parts(home):
    d = store.load("house")
    k = rooms.find(d.raw, "kook")
    shown = rooms.visible_parts(d, k)
    ids = {p.id for p in shown}
    assert "kitchen/island" in ids and "g-n-1" in ids
    assert not any(p.group.startswith("Electrical") for p in shown)
    assert not any(p.id.startswith("g-e") and p.at[1] > 14166 + 300 for p in shown)  # far walls are left out
    assert not any(p.at[2] >= 2700 for p in shown)                     # nothing from upstairs


def test_room_picture_is_a_png_and_labels_change_it(home):
    d = store.load("house")
    k = rooms.find(d.raw, "kitchen")
    plain = render.render(d, "top", room=k, labels=False)
    named = render.render(d, "top", room=k, labels=True)
    assert Image.open(io.BytesIO(named)).size == (1200, 900)
    assert plain != named


def test_export_images_with_a_room(home):
    out = payload(call("wp_export_images", {"name": "house", "room": "kitchen"}))
    assert list(out["files"]) == ["room:kook"]
    assert Path(out["files"]["room:kook"]).read_bytes()[:4] == b"\x89PNG"
    assert "fridge wall at the bottom" in out["up"]
    with pytest.raises(Exception) as e:
        call("wp_export_images", {"name": "tv-cart", "room": "kitchen"})
    assert "no rooms" in str(e.value) or "rooms" in str(e.value)


def test_list_rooms_tool(home):
    out = payload(call("wp_list_rooms", {"name": "house"}))
    kook = next(r for r in out if r["id"] == "kook")
    assert kook["walls"]["right"] == "window wall"
    assert payload(call("wp_list_rooms", {"name": "tv-cart"})) == []


def test_bad_rooms_are_reported_as_issues(home):
    raw = json.loads((store.DESIGNS / "tv-cart.json").read_text())
    raw["rooms"] = [{"id": "a", "rect": [10, 10, 5, 5], "walls": {"north": "x"}}]
    from woodpecker.model import resolve
    msgs = [i["message"] for i in resolve(raw, store.DESIGNS / "x.json").issues]
    assert any("rect" in m for m in msgs) and any("wall side" in m for m in msgs)


def test_design_for_page(home):
    store.STATE.mkdir(parents=True, exist_ok=True)
    (store.STATE / "magpie.json").write_text(json.dumps({
        "tmp-talk-test": {"page_id": 101}, "house": {"page_id": 38}, "bare": {}}))
    assert magpie.design_for_page(101) == "tmp-talk-test"
    assert magpie.design_for_page("38") == "house"
    assert magpie.design_for_page(999) is None
    assert payload(call("wp_design_for_page", {"page_id": 101})) == {"design": "tmp-talk-test", "page_id": 101}
    with pytest.raises(Exception) as e:
        call("wp_design_for_page", {"page_id": 999})
    assert "999" in str(e.value)


def test_instructions_say_the_page_decides_the_design():
    text = mcp_server.INSTRUCTIONS
    assert "wp_design_for_page" in text
    assert "ignore it" in text and "wp_measure" in text
