# Woodpecker — agent instructions

Woodpecker is a woodworking / garage-building design tool built for talking to an agent.
A design is a JSON file of parametric parts (`designs/*.json`); the human watches it in a
3D viewer that reloads whenever the file changes, and asks you to change or explain it.
Magpie project: **Woodpecker** (`WOOD-n` tickets).

## Where the code lives

The working checkout is on the X1: `~/src/personal/woodpecker` (Magpie projects Woodpecker and
House > Digital Twin, host `x1`). Change code there only. The Mac checkout is kept for
`woodpecker ikea sync` (the IKEA database is filled there): `git pull` there before
syncing or deploying, and commit nothing but `catalog/ikea/` imports.
Deploys from the X1 leave the droplet's IKEA database alone.

## Two kinds of work

**Designing** (the human wants a TV stand, a greenhouse, "make it wider", "explain this
bracket"): use the `woodpecker` MCP tools (`wp_*`, configured in `.mcp.json`). The server
sends its own rules as `instructions` (`INSTRUCTIONS` in `woodpecker/mcp_server.py`):
mm, x = width, y = depth (front y=0), z = up, `at` = where the part's local origin goes,
rotate/ends/repeat/mirror/cutouts, catalog `component`s, every part has a `role`, overlaps
only where a joint says so (`cut_into` makes the hole). "This" means `wp_get_selection`. Always
`wp_check` after edits, and say so if stability changed. Do not hand-edit design JSON while
the human is looking; the tools validate and keep undo history.

**Talk runs on X1** reach the live designs through `.mcp.talk.json`: its `woodpecker` server is
`scripts/woodpecker-mcp-live`, which runs `~/woodpecker/.venv/bin/woodpecker-mcp` on the droplet over
BatchMode ssh with `WOODPECKER_HOME=~/woodpecker/data`. Designs, undo history, selection
(`wp_get_selection` = what HJ has selected on woodpecker.app.kennedy.ee) and catalog are the live
ones. It has no `MAGPIE_API_TOKEN`, so only the droplet's server publishes pages (no duplicates);
`wp_publish` errors there. There is no delete tool: a throwaway copy is removed with
`ssh <droplet> 'curl -s -X POST localhost:8514/api/designs/<name>/delete'`. `.mcp.json` stays the
local (checkout data) config. Generated designs (`house`, `garage-2car`, `carport-*`,
`house-carport*`) are refused by `store.py` (`GENERATED`), with the script's name: needs a ticket.

**Coding** (changing Woodpecker itself): see below.

## Layout

- `woodpecker/model.py` — load + resolve a design into world-space convex solids (safe expression evaluator, params, rotate/ends/repeat/mirror, components, joint cuts, checks). Python is the single source of geometry; the viewer draws `mesh` as sent.
- `woodpecker/geometry.py` — matrices, convex solids, volume/centroid, SAT overlap
- Placed designs: a part spec `{"design": "<name>"}` puts a whole other design in this one, live (`_resolve_design` in `model.py`; parts become `component` `design:<name>`, colours carried over, `at` = its min corner, cycles refused). `store.mtime` includes placed designs so the viewer reloads. Viewer: `+ Add` → Your designs; Duplicate = New with `copy_from`; Delete asks first, warns with `store.placed_in()`, and removes the design for good: file, `.woodpecker/history/<name>/` and its Magpie page (`magpie.delete_page`). Several selected parts move together (`POST /move-parts`, one undo); `Group…` sets `group` on their specs (`POST /group`); clicking a group name in the part list selects it. Turning: R / Shift+R or the Part tab's ↺ 90°, ↻ 90°, Turn… (`POST /rotate-parts`, `store.rotate_parts`): about z, about the selection's footprint middle, merged into a trailing z turn, one undo.
- Room view and tape measure: a design may carry `rooms` (`woodpecker/rooms.py`: rect, floor height band, plain-words `walls` per Top-view side, `marks` like a doorway, `hide_groups`). The house gets them from `room_entries()` in `scripts/house_model.py`, names from `room_labels` in `scripts/house_measurements.json` (HJ's words, with source/date: new names are data, not ids). Viewer: room picker (header) crops to the Top view of the room, names the walls, shows cm and which way is up, `Picture` = `GET /api/designs/<n>/render/top?room=<id>`; agent: `wp_export_images(name, room=)`, `wp_list_rooms`. Measure (M): two clicks snapping to corners/edges/faces (`static/measure.js`), kept until Esc, never saved; two selected parts show their clear gap (`GET /api/designs/<n>/measure?a=&b=`, `wp_measure(name, a, b)` via `woodpecker/measure.py`). `wp_design_for_page(page_id)` maps a Magpie page to its design (`.woodpecker/magpie.json`): in a Talk the page decides "this design".
- `woodpecker/options.py` — options: named variants of a design as real designs (`option_of`, `option_label`, `option_note`; `make`, `list_options`, `compare` = per option aisle widths / zone conflicts / failed reach / other warnings / size as table `rows`). Viewer: header Options menu (switch, New option = copy of the current one, Compare…, Publish) and the Compare dialog (`static/options.js`: 2–4 server-rendered pictures with the same view/room + the table). Agent: `wp_make_option`, `wp_list_options`, `wp_set_option`, `wp_compare_options`, `wp_publish_options`, `wp_show_option`. One Magpie page per set (`magpie.publish_options`, state key `options:<base>` in `.woodpecker/magpie.json`, project of the base design's page, rewritten above `## Notes`; each rewrite is a Magpie page revision); options get no page of their own. Which option a placing design shows (house → kitchen) is `.woodpecker/options.json` (`shown`), read by `model.shown_option` in `_resolve_design`, so generated hosts need no edit; part ids stay the same.
- `woodpecker/zones.py` — zones and small items. A part spec with `"zone": "aisle|reach|door_swing|keep_clear|person|stool"` (no material; kind `zone`, group `Zones`) is drawn see-through, never in the cut list, bounds or tip check; `"item": true` is a plain solid box (kind `item`), in Bought items only with `price_eur`. `zones.check` (called from `model.check`) says in cm and part names: aisle narrower than its target (90 cm one cook / 120 cm two, Woodpecker defaults from HJ's brief WOOD-22, each message names its source), door swing hitting a part, part inside a keep-clear, person/stool overlapping a part. Quick-add: `store.add_zone/add_item` (`POST /api/designs/<n>/zone|item`, viewer `Zones…` menu and `+ Item`, MCP `wp_add_zone`, `wp_add_item`); `zones.item_order` (`GET .../items?room=`, `wp_list_items`) gives front-to-back order, and the room picture/viewer label each item with its distance from the front. `catalog/household/` holds typical (assumed, URL-less) sizes. Placed designs keep their zones as zones
- `woodpecker/catalog.py` + `catalog/<brand>/*.json` — bought products (published dims + `assumed`), panel generators (`cube_grid`, `carcass`, `table`, `block`)
- `woodpecker/render.py` — server-side PNG drawings (numpy z-buffer, 5 views)
- `woodpecker/magpie.py` — one Magpie page per design, rewritten above `## Notes`; background sync in the server; off without `MAGPIE_API_TOKEN`
- `deploy/` — droplet deploy (port 8514, data in `~/woodpecker/data`, `deploy/deploy.sh`)
- `woodpecker/ikea.py` — IKEA search/import through IKEA's unofficial web endpoints (see https://ingmar.dels.ink/ikea-openapi/), read from the local database first; imports are saved to `catalog/ikea/`. A combination's page lists its sub-products: `plan_combination` lays the modules out (only if they add up to the published size) as a `catalog.py` `assembly` of `sofa` modules; otherwise a labelled block
- `woodpecker/ikea_db.py` + `ikea_sync.py` — SQLite copy of IKEA data (`.woodpecker/ikea.sqlite`: products from sitemap + search, parsed pages). IKEA blocks the droplet, so it is filled on the Mac with `woodpecker ikea sync` and shipped by `deploy/deploy.sh`. Tests get their own empty database (`tests/conftest.py`)
- `woodpecker/cutlist.py` — cut list, stock (lumber first-fit, sheets guillotine layouts), bought items, hardware, cost (only given prices), tip check (floor hull)
- Ask tab (`app.js`): no chat of its own; links to the design's Magpie page Talk (`talk_url` from `magpie.info`, `#/talk/page/<id>`, no embed) and shows the selection the agent will see. Generated designs and designs without a page say so instead. Magpie runs the agent with `.mcp.talk.json` (`talk_mcp` in `.magpie.toml`)
- `woodpecker/store.py` — the only writer: validated edits, atomic writes, undo history in `.woodpecker/history/`, selection in `.woodpecker/selection.json`
- `woodpecker/server.py` — stdlib HTTP server + CLI (`woodpecker serve|cutlist|check`)
- `woodpecker/mcp_server.py` — MCP tools (mcp 2.x `MCPServer`)
- `woodpecker/static/` — viewer: `app.js` (views, tools, panels, Ask tab; Layers panel = part groups × materials, remembered per design in localStorage; nav pad, arrow/+/−/F/H keys and double-click focus move the camera and OrbitControls target together), `scene.js` (meshes, Manifold holes), `dims.js` (dimension lines), `units.js`, `layouts.js` (cut diagrams), `print.html/js` (build sheet). Vendored, no npm: three.js 0.170.0 (+ OrbitControls, TransformControls), manifold-3d 3.5.4 (WASM)
- `designs/` — design files (committed; they are the user's work)
- `scripts/house_model.py` → `designs/house.json` — our house (Magpie: House > Digital Twin, project 38), traced from the floor-plan photos. Generated: change the script and re-run it (`python3 scripts/house_model.py designs/`), never edit the design with the tools. `tests/test_house.py` checks the file is current and every room matches the plan's area. Furniture is `FURNITURE` in `house_model.py`: other designs placed live (the TV cart in the living room); `at` there is in Woodpecker's frame, not the plan's. **Generated vs editable:** the shell (walls, windows, doors, rooms, stair, built-in wardrobe, fireplace, electrical) is generated and refused by the tools. The kitchen (`kitchen` design: window counter, oven cabinet, sink, drainer, island, hob, return, fridge) is an ordinary design, written once by `scripts/kitchen_seed.py` (which refuses to overwrite) and placed in the house through `FURNITURE` at `KITCHEN_AT` (its bounding-box min corner, so keep the island/south-west extent in place or move `KITCHEN_AT`); edit it with the tools or from Talk, never regenerate it. `house-carport*` place the same `kitchen` design turned 90°. Measured numbers (kitchen walls, window sill/head, HJ's kitchen measurements) are data in `scripts/house_measurements.json` (value, source, date): a new measurement changes that file, then re-run the three scripts. `deploy.sh` copies `designs/` with `--ignore-existing` except `house.json`, so a `kitchen` edited on the site survives deploys (`--force` on the seed would discard those edits). Electrical fixtures (sockets, switches, lights, outlets, thermostats, each with its circuit row from House > Electricity) are data in `scripts/house_electrical.py`, traced from the 2006 wiring drawings; `placed()` snaps wall items to the nearest real wall face of their room, clear of doors and windows. A design's `magpie_project` sends its page to that project instead of Woodpecker's. `shell_on_pad()` is the exterior massing for the garage/carport designs; after changing the house, also re-run `python3 scripts/garage_options.py designs/`
- `scripts/site_survey.py` (+ `dxf_extract.py`, data in `site_survey_data.py`) — the plot, surveyed house outline and outdoor services (gas, water, sewer, cables, fittings) from the 2019 as-built survey, in `house.json` on layers Gas / Water / Sewer / Outdoor services. `fit()` is the rigid L-EST97 → site-frame fit to the 8 house corners (residuals printed by `house_model.py`, on the Digital Twin page); `to_house_frame()` turns site frame into house.json's. Buried parts carry `"underground": true` (no "below the floor" warning). Water/sewer/cable depths are GUESSES; gas cover is from the surveyor's profile. Re-extract with `python3 -I scripts/dxf_extract.py G617_Tiskre3c.dxf > scripts/site_survey_data.py`.
- `scripts/garage_options.py` → `designs/carport-*.json`, `garage-2car.json` — the four House > Garage (Proposed) options, including the house shell and the pad. Site frame is north-up like Google Maps: origin = pad SW = house SE, +x east, +y north (road at the top of Top view). Catalog cars are rotated 180° so noses point north; after that flip `at` is `cx + width/2`.
- `scripts/house_carport.py` → `designs/house-carport.json`, `house-carport-side-entrance.json` — the whole house (`interior_parts()`, no electrical, rotated by `to_site()`) beside option 1. The side-entrance design is a ground-floor concept (back hall, corridor, plant cupboard, smaller WC) passed in as a changed layout; `house_model.WALLS/ROOMS` stay the traced house. Re-run after changing either other script.

## Rules

- Keep deps minimal: Python stdlib + `mcp`. No npm, no bundler. Vendor JS files by URL with an exact version.
- UI is restrained dark Metro (black canvas, charcoal panels, cyan `#1ba1e2` only for selection/actions, no rounded corners, shadows or gradients).
- The viewer, the MCP server and the CLI all go through `store.py`; never write design files any other way.
- New design-file features must be reflected in: `model.py` (resolve + checks), the viewer (render), `INSTRUCTIONS`, and a test.

## Run

```bash
cd ~/Personal/Woodpecker
python3.12 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/woodpecker serve          # http://127.0.0.1:8790
.venv/bin/pytest
node tests/ui_smoke.mjs             # with the server running; drives the viewer in headless Chrome (CHROME=... if not found)
.venv/bin/woodpecker cutlist tv-cart
```

Restart `woodpecker serve` after Python changes (no auto-reload). The user's shell aliases
`claude` to a warning; the real command is `claude-home` (CLAUDE_CONFIG_DIR=~/.claude-home).

## Catalog rule

Only the maker's published numbers go in `catalog/`, with `url` and `retrieved`. Anything
else (panel thickness, shelf positions) goes in `assumed`. Never invent prices.

## Running the viewer locally

Start it with `env -u MAGPIE_API_TOKEN ...`: a server that sees the token publishes a Magpie page for every
design in the checkout (duplicates of the droplet's pages).
