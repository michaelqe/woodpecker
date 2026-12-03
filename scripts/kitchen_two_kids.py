"""Make the four "two kids in the kitchen" layouts (A-D) as options of the `kitchen` design.

WOOD-29 (part 9 of WOOD-22). Decisions are HJ's, from Talk #26 / page 87. The live `kitchen` design is
only read, never changed: each layout is a copy of it with zones and small items added.

Frame (mm): x west -> east (east = the window wall, x 2550), y south -> north (north wall y 3556),
z up. The island is x 0-900, so its aisle side is east and its dining side west.
Refuses to run twice (an option with the same label exists).

Run: python3 scripts/kitchen_two_kids.py        (from the checkout, WOODPECKER_HOME unset)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from woodpecker import options, store  # noqa: E402

TOP = 900   # counter height
STOOL = [400, 400, 450]   # HJ: 40 cm stools

# (label, size [w=x, d=y, h], at [x, y], is it HJ's real size?, role)
ITEMS = {
    "Kettle": ([200, 200, 250], [2350, 740], False, "First from the sink: used most."),
    "Toaster": ([180, 300, 200], [2370, 410], False, "Second from the sink."),
    "Bread machine": ([420, 250, 300], [2130, 90], True, "In the corner: used least. 25 x 42 (HJ), fits under the wall cabinets."),
    "Oils tray": ([200, 300, 220], [700, 2790], False, "Cooking oils by the hob, not by the clean dishes."),
    "Spoon rest": ([150, 250, 30], [750, 1560], False, "Nearest the aisle."),
    "Lid holder": ([150, 300, 250], [590, 1560], True, "Lids up to 30 x 15 (HJ), standing with its long side along the aisle."),
    "Spice rack": ([120, 300, 120], [100, 2150], False, "Low and tip-proof (step riser), in the strip behind the hob."),
    "Dish drainer": ([320, 420, 150], [2230, 2300], True, "42 x 32 (HJ), left of the sink (facing the window)."),
}

# Where HJ stands: along the hob, north and south end. (x, y) of the person's middle.
COOK_N = (1050, 2850)
COOK_S = (1050, 1980)

LAYOUTS = [
    dict(label="A one beside, one across", stools=[("Kid 1 stool (aisle side)", (1100, 3250)), ("Kid 2 stool (dining side)", (-200, 3250))],
         note="Kid 1 on the aisle side of the 80 cm stove-free island section, kid 2 across on the dining side; stools for kid 2 live on the dining side.",
         aisle=(1300, 3050, 650, 400), adult=[(1050, 2800)]),
    dict(label="B both on the aisle side", stools=[("Kid 1 stool", (1100, 3356)), ("Kid 2 stool", (1100, 2956))],
         note="Both kids on the aisle side of the 80 cm section; stool 2 touches the hob's keep-clear and the oils tray has to go in the south row.",
         aisle=(1300, 2756, 650, 800), adult=[(1050, 2600)], oils_south=True),
    dict(label="C one at the island, one at the sink counter", stools=[("Kid 1 stool (island)", (1100, 3250)), ("Kid 2 stool (64 cm counter)", (1750, 2616))],
         note="Kid 1 at the island as in A, kid 2 at the 64 cm counter by the sink, staggered so HJ can stand between. The dish drainer moves south of the sink.",
         aisle=(900, 2416, 650, 400), adult=[(1425, 2950)], drainer_at=(2230, 1330)),
    dict(label="D both at the long counter", stools=[("Kid 1 stool", (1750, 1551)), ("Kid 2 stool", (1750, 1151))],
         note="Both kids side by side at the long counter, drainer to corner (112 cm); the stools touch and kid 2 is next to the kettle.",
         aisle=(900, 951, 650, 800), adult=[(1300, 1350)]),
]


def build(spec):
    opt = options.make("kitchen", spec["label"], spec["note"], option_name="kitchen-two-kids-" + spec["label"][0].lower())["name"]
    n = opt

    def across_x(design):
        store.update_part(n, design.raw["parts"][-1]["id"], {"across": "x"})

    # the 105 cm aisle (HJ), cooking alone: 90 cm wanted
    across_x(store.add_zone(n, "aisle", label="Aisle, island to window counter", at=[900, 1900, 0], size=[1050, 856], people=1))
    # what is left beside the stools
    ax, ay, w, d = spec["aisle"]
    across_x(store.add_zone(n, "aisle", label="Aisle left beside the stools", at=[ax, ay, 0], size=[w, d], people=1))
    for who, (x, y) in (("HJ at the hob, north end", COOK_N), ("HJ at the hob, south end", COOK_S)):
        store.add_zone(n, "reach", label=f"Reach of {who}", at=[x, y], who="adult")
    for label, (x, y) in spec["stools"]:
        store.add_zone(n, "stool", label=label, at=[x, y], size=STOOL)
        store.add_zone(n, "reach", label=f"Reach of {label.split(' stool')[0]}", at=[x, y], who="child")
    for k, (x, y) in enumerate(spec["adult"]):
        store.add_zone(n, "person", label="HJ" if k == 0 else f"HJ {k + 1}", at=[x, y], size=[300, 500, 1700])
    # hazards
    store.add_zone(n, "keep_clear", label="Hob keep-clear (aisle side)", of="hob", margin_mm=300, sides=["right"])
    store.add_zone(n, "keep_clear", label="Oven door open (assumed 45 cm drop)", at=[1500, 2996], size=[450, 500, 600])
    store.add_zone(n, "door_swing", label="Fridge door open (assumed one 91 cm door, hinged east)", hinge=[1445, 720],
                   width_mm=910, direction_deg=180, sweep_deg=-90, height_mm=1800, of="fridge")
    # the appliance plan
    # at the long counter and the sink counter HJ's arms go over the 60 cm deep counter: 60 cm reach, set by hand
    d_at = spec.get("drainer_at", (2230, 2300))
    for label, (x, y) in (("HJ at the kettle and toaster", (1900, 700)), ("HJ at the bread machine", (1900, 215)),
                          ("HJ at the dish drainer", (1900, d_at[1] + 210))):
        store.add_zone(n, "reach", label=f"Reach of {label}", at=[x, y], who="adult", reach_mm=600)
    for label, (size, at, real, note) in ITEMS.items():
        at = list(at)
        if label == "Oils tray" and spec.get("oils_south"):
            at = [380, 1560]
            size = [200, 300, 220]
        if label == "Dish drainer" and spec.get("drainer_at"):
            at = list(spec["drainer_at"])
        store.add_item(n, label, size, at=[at[0], at[1], TOP], typical=not real, note=note)
    # a room, so the Top picture names the walls and numbers the items (the kitchen itself has none)
    raw = store.read_raw(n)
    raw["rooms"] = [{"id": "kitchen", "name": "Kitchen", "label": "kitchen", "rect": [0, 0, 2550, 3556], "z": [0, 2400],
                     "walls": {"right": "window wall", "left": "dining side", "top": "north wall",
                               "bottom": "interior wall with the fridge"}}]
    store.write(n, raw)
    return opt


def main():
    for spec in LAYOUTS:
        print(build(spec))


if __name__ == "__main__":
    main()
