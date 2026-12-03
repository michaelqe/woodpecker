"""WOOD-29: the four two-kids layouts are options of `kitchen`; the live kitchen stays as it was."""
import importlib.util
import shutil
from pathlib import Path

import pytest

from woodpecker import options, store

REPO = Path(__file__).resolve().parents[1]
NAMES = [f"kitchen-two-kids-{c}" for c in "abcd"]


@pytest.fixture()
def home(tmp_path, monkeypatch):
    (tmp_path / "designs").mkdir()
    shutil.copy(REPO / "designs" / "kitchen.json", tmp_path / "designs" / "kitchen.json")
    shutil.copytree(REPO / "catalog", tmp_path / "catalog")
    monkeypatch.setattr(store, "ROOT", tmp_path)
    monkeypatch.setattr(store, "DESIGNS", tmp_path / "designs")
    monkeypatch.setattr(store, "STATE", tmp_path / ".woodpecker")
    return tmp_path


def test_script_builds_four_options_and_leaves_kitchen_alone(home):
    before = (home / "designs" / "kitchen.json").read_text()
    spec = importlib.util.spec_from_file_location("kitchen_two_kids", REPO / "scripts" / "kitchen_two_kids.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.main()
    assert (home / "designs" / "kitchen.json").read_text() == before
    got = options.list_options("kitchen")["options"]
    assert [o["name"] for o in got] == ["kitchen", *NAMES]
    c = options.compare(NAMES)
    reach = {o["name"]: " ".join(o["checks"]["reach"]) for o in c["options"]}
    assert "Oils tray" in reach["kitchen-two-kids-b"] and "Oils tray" not in reach["kitchen-two-kids-a"]
    for r in reach.values():
        assert "Spice rack" in r   # HJ put it behind the hob: beyond reach from the aisle
    for o in c["options"]:
        assert [a["width_cm"] for a in o["checks"]["aisles"]] == [105.0, 65.0]


def test_committed_options_have_the_plan():
    for n in NAMES:
        d = store.load(n)
        items = {p.name for p in d.parts if p.kind == "item"}
        assert items == {"Kettle", "Toaster", "Bread machine", "Oils tray", "Spoon rest", "Lid holder", "Spice rack",
                         "Dish drainer"}
        kinds = {p.meta.get("zone") for p in d.parts if p.kind == "zone"}
        assert kinds == {"aisle", "reach", "stool", "person", "keep_clear", "door_swing"}
        assert d.raw["rooms"][0]["id"] == "kitchen"
        drainer = next(p for p in d.parts if p.name == "Dish drainer")
        assert (drainer.max[0] - drainer.at[0], drainer.max[1] - drainer.at[1]) == (320, 420)   # 42 x 32 (HJ)
