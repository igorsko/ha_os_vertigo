"""Sanitized diagnostics without connection credentials or network identity."""

from .dashboard import build_view


async def async_get_config_entry_diagnostics(hass, entry):
    coordinator = entry.runtime_data
    return {
        "integration_version": "0.3.0",
        "protocol": "3.3",
        "dashboard_view": build_view(hass, entry),
        "poll_interval": coordinator.update_interval.total_seconds(),
        "available": coordinator.last_update_success,
        "energy_method": "estimated_not_metered",
        "energy_totals": list(coordinator.energy.totals),
        "cooldown_uncertain": coordinator.cooldown_uncertain,
        "connection": {
            "consecutive_failures": coordinator.consecutive_failures,
            "last_success": coordinator.last_success,
            "last_failure": coordinator.last_failure,
            "last_error_kind": coordinator.last_error_kind,
            "last_frame_dp_ids": sorted(coordinator.last_frame_keys),
            "stale_dp_ids": sorted(
                dp for dp in (coordinator.data or {}) if not coordinator.parameter_is_fresh(dp)
            ),
        },
        "parameters": {
            dp: value for dp, value in (coordinator.data or {}).items()
            if dp in coordinator.parameter_seen and coordinator.parameter_is_fresh(dp)
        },
    }
