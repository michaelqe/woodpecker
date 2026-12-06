"""Layer names for the building systems (HOUSE-8). One part group per system, spelled here only.

Every script that draws a system imports SYSTEM_GROUPS / SYSTEM_MATERIALS from here, so the
viewer's Layers panel gets one switch per system. Colours are flat, chosen to stand apart from the
pale walls (#d6d4ce) and from each other. Electrical's fixtures keep their per-kind colours
(house_electrical.MATERIALS); `sys-electrical` is the system's own colour for later work.
"""
ELECTRICAL = "Electrical"
HEATING = "Heating"
HEATING_ALT = "Heating, alternative design"  # issue A upstairs; hidden by default
GAS = "Gas"
WATER = "Water"
SEWER = "Sewer"
VENTILATION = "Ventilation"
VENTILATION_SUPPLY = "Ventilation, supply"    # terminals and supply ducts (HOUSE-14)
VENTILATION_EXTRACT = "Ventilation, extract"  # terminals and extract ducts (HOUSE-14)
OUTDOOR_SERVICES = "Outdoor services"

# Extra layers of a system; names start with the system name so the Layers panel groups them.
SUBGROUPS = (HEATING_ALT, VENTILATION_SUPPLY, VENTILATION_EXTRACT)
SYSTEM_GROUPS = (ELECTRICAL, HEATING, GAS, WATER, SEWER, VENTILATION, OUTDOOR_SERVICES)

SYSTEM_COLORS = {
    ELECTRICAL: "#f2c94c",
    HEATING: "#d9473b",
    GAS: "#e8872b",
    WATER: "#2f7fd1",
    SEWER: "#7a5a3a",
    VENTILATION: "#4fb39a",
    OUTDOOR_SERVICES: "#9b6fc9",
}

SYSTEM_MATERIALS = {
    f"sys-{g.lower().replace(' ', '-')}": {"name": f"{g} (reference)", "kind": "reference", "color": c}
    for g, c in SYSTEM_COLORS.items()
}
