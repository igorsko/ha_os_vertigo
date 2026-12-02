"""Olimpia Splendid Vertigo local integration."""

import voluptuous as vol

from homeassistant.const import Platform
from homeassistant.core import SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv

from .coordinator import VertigoCoordinator
from .const import DOMAIN
from .dashboard import build_view

PLATFORMS = [Platform.FAN, Platform.CLIMATE, Platform.SWITCH, Platform.SELECT, Platform.SENSOR]


async def async_setup(hass, config):
    """Register a read-only dashboard export action."""
    async def export_dashboard(call):
        entry = hass.config_entries.async_get_entry(call.data["entry_id"])
        if entry is None or entry.domain != DOMAIN:
            raise HomeAssistantError("Unknown Vertigo configuration entry")
        return {"views": [build_view(hass, entry)]}

    hass.services.async_register(
        DOMAIN, "export_dashboard", export_dashboard,
        schema=vol.Schema({vol.Required("entry_id"): cv.string}),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass, entry):
    coordinator = VertigoCoordinator(hass, entry)
    try:
        await coordinator.async_load_energy()
        await coordinator.async_load_cooldown()
        await coordinator.async_config_entry_first_refresh()
        entry.runtime_data = coordinator
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except BaseException:
        await coordinator.close()
        raise
    entry.async_on_unload(entry.add_update_listener(async_reload_entry))
    return True


async def async_unload_entry(hass, entry):
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.close()
        return True
    return False


async def async_reload_entry(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)
