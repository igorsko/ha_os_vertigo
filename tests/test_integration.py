"""Offline smoke test using HA's real loader, config entries and platforms."""

from pathlib import Path
import shutil

from homeassistant import bootstrap, config_entries, loader
from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component

from custom_components.olimpia_vertigo.const import DOMAIN


async def prepare(hass):
    source = Path(__file__).parents[1] / "custom_components"
    await hass.async_add_executor_job(
        shutil.copytree, source, Path(hass.config.config_dir) / "custom_components"
    )
    loader.async_setup(hass)
    hass.config.skip_pip = True
    hass.config_entries = config_entries.ConfigEntries(hass, {})
    await bootstrap.async_load_base_functionality(hass)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "persistent_notification", {})


async def test_load_all_platforms_and_unload(hass, entry, transport):
    await prepare(hass)
    hass.config_entries._entries[entry.entry_id] = entry
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state == ConfigEntryState.LOADED
    states = [
        state
        for state in hass.states.async_all()
        if state.entity_id.startswith(
            (
                "fan.test_vertigo_",
                "climate.test_vertigo_",
                "switch.test_vertigo_",
                "select.test_vertigo_",
                "sensor.test_vertigo_",
            )
        )
    ]
    assert len(states) == 17
    by_id = {state.entity_id: state for state in states}
    for suffix, device_class, unit, state_class in (
        ("potenza_elettrica_stimata", "power", "W", "measurement"),
        ("potenza_termica_stimata", "power", "W", "measurement"),
        ("consumo_energetico_stimato", "energy", "kWh", "total_increasing"),
        ("energia_termica_stimata", "energy", "kWh", "total_increasing"),
        ("ore_riscaldamento", "duration", "h", "total_increasing"),
        ("ore_ventilazione", "duration", "h", "total_increasing"),
    ):
        state = by_id[f"sensor.test_vertigo_{suffix}"]
        assert state.attributes["device_class"] == device_class
        assert state.attributes["unit_of_measurement"] == unit
        assert state.attributes["state_class"] == state_class
        assert state.state != "unavailable"
    assert all(
        state.state not in ("unknown", "unavailable")
        for state in states
        if not state.entity_id.endswith(("potenza_elettrica_stimata", "potenza_termica_stimata"))
    )
    coordinator = entry.runtime_data
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert coordinator.closed
    transport.close.assert_called()


async def test_config_flow_validates_without_commands(hass, transport):
    await prepare(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] == "form"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            "name": "Test Vertigo",
            "device_id": "test-device",
            "host": "192.0.2.10",
            "local_key": "0123456789abcdef",
        },
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    transport.set_multiple_values.assert_not_called()
    duplicate = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "user"},
        data={
            "name": "Duplicate",
            "device_id": "test-device",
            "host": "192.0.2.10",
            "local_key": "0123456789abcdef",
        },
    )
    assert duplicate["type"] == "abort"
    assert duplicate["reason"] == "already_configured"
    await hass.config_entries.async_unload(result["result"].entry_id)


async def test_config_flow_invalid_key_and_failed_connection(hass, transport):
    await prepare(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    data = {"name": "Test", "device_id": "test-device", "host": "192.0.2.10", "local_key": "short"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["errors"] == {"base": "invalid_credentials"}
    transport.status.assert_not_called()
    data["local_key"] = "0123456789abcdef"
    transport.status.return_value = {"Error": "offline"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], data)
    assert result["errors"] == {"base": "cannot_connect"}
    transport.close.assert_called()
    hass.config_entries.flow.async_abort(result["flow_id"])


async def test_reconfigure_and_options_reload(hass, entry, transport):
    await prepare(hass)
    hass.config_entries._entries[entry.entry_id] = entry
    assert await hass.config_entries.async_setup(entry.entry_id)
    old = entry.runtime_data
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "192.0.2.11", "local_key": "fedcba9876543210"}
    )
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert old.closed
    assert entry.data["host"] == "192.0.2.11"
    assert entry.data["device_id"] == "test-device"
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(result["flow_id"], {"poll_interval": 30})
    await hass.async_block_till_done()
    assert entry.runtime_data.update_interval.total_seconds() == 30
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_dashboard_uses_registered_entity_ids(hass, entry, transport):
    from homeassistant.helpers import entity_registry as er

    from custom_components.olimpia_vertigo.dashboard import build_view

    await prepare(hass)
    hass.config_entries._entries[entry.entry_id] = entry
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    fan_id = registry.async_get_entity_id("fan", DOMAIN, "test-device_fan")
    registry.async_update_entity(fan_id, new_entity_id="fan.renamed_vertigo")
    view = build_view(hass, entry)
    response = await hass.services.async_call(
        DOMAIN, "export_dashboard", {"entry_id": entry.entry_id},
        blocking=True, return_response=True,
    )
    assert response == {"views": [view]}
    entities = [entity for card in view["cards"] for entity in card["entities"]]
    assert len(entities) == 17
    assert "fan.renamed_vertigo" in entities
    assert fan_id not in entities
    assert all(not card["show_header_toggle"] for card in view["cards"])
    transport.set_multiple_values.assert_not_called()
    assert await hass.config_entries.async_unload(entry.entry_id)
