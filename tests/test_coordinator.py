"""Serialized executor access, cancellation, merging and shutdown."""

import asyncio
import threading

import pytest

from homeassistant.exceptions import HomeAssistantError

from custom_components.olimpia_vertigo.coordinator import VertigoCoordinator
from custom_components.olimpia_vertigo.diagnostics import async_get_config_entry_diagnostics


async def test_status_then_partial_command(hass, entry, transport):
    coordinator = VertigoCoordinator(hass, entry)
    coordinator.data = await coordinator._async_update_data()
    transport.status.return_value = {"dps": {"107": False}}
    await coordinator.command({"107": False})
    assert coordinator.data["107"] is False
    assert coordinator.data["10"] == 23
    await coordinator.close()


async def test_cancelled_io_keeps_lock(hass, entry, transport):
    started, release = threading.Event(), threading.Event()

    def slow_status():
        started.set()
        assert release.wait(5)
        return {"dps": {"1": False}}

    transport.status.side_effect = slow_status
    coordinator = VertigoCoordinator(hass, entry)
    task = asyncio.create_task(coordinator._async_update_data())
    await hass.async_add_executor_job(started.wait, 5)
    task.cancel()
    await asyncio.sleep(0)
    assert coordinator.lock.locked()
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert not coordinator.lock.locked()
    await coordinator.close()


async def test_failed_command_marks_unavailable(hass, entry, transport):
    coordinator = VertigoCoordinator(hass, entry)
    transport.set_multiple_values.return_value = {"Error": "offline"}
    with pytest.raises(HomeAssistantError):
        await coordinator.command({"1": True})
    assert not coordinator.last_update_success
    await coordinator.close()


async def test_closed_coordinator_rejects_commands(hass, entry, transport):
    coordinator = VertigoCoordinator(hass, entry)
    await coordinator.close()
    with pytest.raises(HomeAssistantError):
        await coordinator.command({"103": True})
    transport.set_multiple_values.assert_not_called()


async def test_diagnostics_omit_credentials(hass, entry, transport):
    coordinator = VertigoCoordinator(hass, entry)
    coordinator.data = await coordinator._async_update_data()
    entry.runtime_data = coordinator
    result = await async_get_config_entry_diagnostics(hass, entry)
    text = str(result)
    for value in entry.data.values():
        assert value not in text
    await coordinator.close()


async def test_shutdown_cools_before_power_off(hass, entry, transport, monkeypatch):
    from unittest.mock import call

    from custom_components.olimpia_vertigo import coordinator as module

    coordinator = VertigoCoordinator(hass, entry)
    clock = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    transport.status.side_effect = [
        {"dps": {"1": True, "103": True}},
        {"dps": {"1": True, "103": False}},
        {"dps": {"1": True, "103": False}},
        {"dps": {"1": False, "103": False}},
    ]

    async def sleep(delay):
        assert delay == 30
        assert transport.set_multiple_values.call_args_list == [call({"103": False})]
        clock[0] += delay

    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    await coordinator.command({"1": False})
    assert transport.set_multiple_values.call_args_list == [
        call({"103": False}), call({"1": False})
    ]
    await coordinator.close()


async def test_shutdown_refuses_unconfirmed_heater_off(hass, entry, transport):
    transport.status.return_value = {"dps": {"1": True, "103": True}}
    coordinator = VertigoCoordinator(hass, entry)
    with pytest.raises(HomeAssistantError, match="Cannot confirm heater off"):
        await coordinator.command({"1": False})
    transport.set_multiple_values.assert_called_once_with({"103": False})
    await coordinator.close()


async def test_heater_off_delayed_confirmation(hass, entry, transport, monkeypatch):
    from custom_components.olimpia_vertigo import coordinator as module

    monkeypatch.setattr(module, "HEATER_CONFIRM_INTERVAL", 0)
    transport.status.side_effect = [
        {"dps": {"1": True, "103": True}},
        {"dps": {"1": True}},
        {"dps": {"1": True, "103": False}},
    ]
    coordinator = VertigoCoordinator(hass, entry)
    await coordinator.command({"103": False})
    transport.set_multiple_values.assert_called_once_with({"103": False})
    assert coordinator.data["103"] is False
    await coordinator.close()


async def test_fan_off_delayed_confirmation(hass, entry, transport, monkeypatch):
    from unittest.mock import call
    from custom_components.olimpia_vertigo import coordinator as module

    coordinator = VertigoCoordinator(hass, entry)
    clock = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    transport.status.side_effect = [
        {"dps": {"1": True, "103": True}},
        {"dps": {"103": False}},
        {"dps": {"1": True, "103": False}},
        {"dps": {"1": True, "103": False}},
        {"dps": {"1": False, "103": False}},
    ]

    async def sleep(delay):
        assert delay in (1, 30)
        assert transport.set_multiple_values.call_args_list == [call({"103": False})]
        clock[0] += delay

    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    await coordinator.command({"1": False})
    assert clock[0] == 131
    assert transport.set_multiple_values.call_args_list == [
        call({"103": False}), call({"1": False})
    ]
    await coordinator.close()


async def test_connection_recovers_without_replaying_commands(hass, entry, transport):
    from homeassistant.helpers.update_coordinator import UpdateFailed

    coordinator = VertigoCoordinator(hass, entry)
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.last_success
    assert coordinator.parameter_is_fresh("10")
    transport.status.return_value = {"Error": "offline"}
    for count in (1, 2):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()
        assert coordinator.consecutive_failures == count
        assert not coordinator.parameter_is_fresh("10")
    transport.status.return_value = {"dps": {"1": False}}
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.consecutive_failures == 0
    assert coordinator.last_error_kind is None
    assert coordinator.last_failure
    assert "10" not in coordinator.data
    transport.set_multiple_values.assert_not_called()
    await coordinator.close()


async def test_partial_status_expires_old_parameters(hass, entry, transport, monkeypatch):
    from custom_components.olimpia_vertigo import coordinator as module

    clock = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    coordinator = VertigoCoordinator(hass, entry)
    coordinator.data = await coordinator._async_update_data()
    clock[0] += 31
    transport.status.return_value = {"dps": {"1": False}}
    coordinator.data = await coordinator._async_update_data()
    assert coordinator.parameter_is_fresh("1")
    assert not coordinator.parameter_is_fresh("10")
    entry.runtime_data = coordinator
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert "10" in result["connection"]["stale_dp_ids"]
    assert "10" not in result["parameters"]
    await coordinator.close()


async def test_restart_requires_full_cooling_before_fan_off(hass, entry, transport, monkeypatch):
    from custom_components.olimpia_vertigo import coordinator as module

    first = VertigoCoordinator(hass, entry)
    await first._mark_cooldown_pending()
    await first.close()
    coordinator = VertigoCoordinator(hass, entry)
    clock = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    await coordinator.async_load_cooldown()
    transport.status.side_effect = [
        {"dps": {"1": True, "103": False}},
        {"dps": {"1": True, "103": False}},
        {"dps": {"1": False, "103": False}},
    ]

    async def sleep(delay):
        assert delay == 30
        transport.set_multiple_values.assert_not_called()
        clock[0] += delay

    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    await coordinator.command({"1": False})
    transport.set_multiple_values.assert_called_once_with({"1": False})
    assert not coordinator.cooldown_uncertain
    await coordinator.close()


async def test_disconnect_during_cooling_blocks_power_off(hass, entry, transport, monkeypatch):
    from custom_components.olimpia_vertigo import coordinator as module

    coordinator = VertigoCoordinator(hass, entry)
    clock = [100.0]
    monkeypatch.setattr(module, "monotonic", lambda: clock[0])
    transport.status.side_effect = [
        {"dps": {"1": True, "103": True}},
        {"dps": {"1": True, "103": False}},
    ]

    async def sleep(delay):
        coordinator._record_failure("status_read_failed")
        clock[0] += delay

    monkeypatch.setattr(module.asyncio, "sleep", sleep)
    with pytest.raises(HomeAssistantError, match="Cooling period changed"):
        await coordinator.command({"1": False})
    transport.set_multiple_values.assert_called_once_with({"103": False})
    await coordinator.close()


async def test_master_off_requires_confirmation(hass, entry, transport, monkeypatch):
    from custom_components.olimpia_vertigo import coordinator as module

    coordinator = VertigoCoordinator(hass, entry)
    coordinator.cooldown_uncertain = False
    monkeypatch.setattr(module, "HEATER_CONFIRM_INTERVAL", 0)
    transport.status.return_value = {"dps": {"1": True, "103": False}}
    with pytest.raises(HomeAssistantError, match="Appliance shutdown was not confirmed"):
        await coordinator.command({"1": False})
    transport.set_multiple_values.assert_called_once_with({"1": False})
    assert coordinator.cooldown_uncertain
    assert coordinator.last_error_kind == "power_off_unconfirmed"
    await coordinator.close()


async def test_master_off_delayed_confirmation(hass, entry, transport, monkeypatch):
    from custom_components.olimpia_vertigo import coordinator as module

    coordinator = VertigoCoordinator(hass, entry)
    coordinator.cooldown_uncertain = False
    monkeypatch.setattr(module, "HEATER_CONFIRM_INTERVAL", 0)
    transport.status.side_effect = [
        {"dps": {"1": True, "103": False}},
        {"dps": {"103": False}},
        {"dps": {"1": False, "103": False}},
    ]
    await coordinator.command({"1": False})
    transport.set_multiple_values.assert_called_once_with({"1": False})
    assert coordinator.data["1"] is False
    assert not coordinator.cooldown_uncertain
    await coordinator.close()
