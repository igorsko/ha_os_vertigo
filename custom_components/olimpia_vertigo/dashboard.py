"""Generate an optional native Lovelace view without modifying user dashboards."""

from homeassistant.helpers import entity_registry as er

from .const import CONF_DEVICE_ID, DOMAIN

GROUPS = (
    ("Ventilazione", (("fan", "fan"), ("switch", "8"), ("select", "3"))),
    ("Riscaldamento", (("climate", "climate"), ("select", "106"), ("sensor", "10"))),
    ("Funzioni", (("switch", "107"), ("switch", "102"), ("select", "11"), ("sensor", "12"))),
    ("Energia stimata", (
        ("sensor", "electrical_power"), ("sensor", "thermal_power"),
        ("sensor", "electrical_energy"), ("sensor", "thermal_energy"),
        ("sensor", "heating_hours"), ("sensor", "fan_hours"),
    )),
    ("Diagnostica", (("sensor", "13"),)),
)


def build_view(hass, entry):
    """Resolve actual enabled registry entities, including renamed entities."""
    registry = er.async_get(hass)
    device_id = entry.data[CONF_DEVICE_ID]
    cards = []
    for title, specs in GROUPS:
        entities = []
        for platform, key in specs:
            entity_id = registry.async_get_entity_id(platform, DOMAIN, f"{device_id}_{key}")
            if entity_id is None:
                continue
            registered = registry.async_get(entity_id)
            if registered is not None and not registered.disabled and registered.config_entry_id == entry.entry_id:
                entities.append(entity_id)
        if entities:
            cards.append({
                "type": "entities", "title": title,
                "show_header_toggle": False, "entities": entities,
            })
    return {"title": entry.title, "path": f"vertigo-{entry.entry_id}", "icon": "mdi:fan", "cards": cards}
