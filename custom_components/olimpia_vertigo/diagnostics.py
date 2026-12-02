"""Sanitized diagnostics without connection credentials or network identity."""


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    return {
        "integration_version": "0.2.2",
        "protocol": "3.3",
        "poll_interval": coordinator.update_interval.total_seconds(),
        "available": coordinator.last_update_success,
        "energy_method": "estimated_not_metered",
        "energy_totals": list(coordinator.energy.totals),
        "parameters": dict(coordinator.data or {}),
    }
