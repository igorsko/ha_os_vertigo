"""Ambient temperature, countdown and raw fault bitmap."""

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, UnitOfEnergy, UnitOfPower, UnitOfTemperature, UnitOfTime

from .const import FAULT, REMAINING, TEMPERATURE
from .entity import VertigoEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            VertigoSensor(entry.runtime_data, dp, name, unit, device_class)
            for dp, name, unit, device_class in (
                (
                    TEMPERATURE,
                    "Temperatura ambiente",
                    UnitOfTemperature.CELSIUS,
                    SensorDeviceClass.TEMPERATURE,
                ),
                (REMAINING, "Timer residuo", UnitOfTime.MINUTES, SensorDeviceClass.DURATION),
                (FAULT, "Codice guasto", None, None),
            )
        ] + [VertigoEnergySensor(entry.runtime_data, index, *spec)
             for index, spec in enumerate(ENERGY_SENSORS)]
    )


class VertigoSensor(VertigoEntity, SensorEntity):
    def __init__(self, coordinator, dp, name, unit, device_class):
        super().__init__(coordinator, dp, name, (dp,))
        self.dp = dp
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        if dp == TEMPERATURE:
            self._attr_state_class = SensorStateClass.MEASUREMENT
        if dp == FAULT:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC

    @property
    def native_value(self):
        value = self.value(self.dp)
        return value if type(value) in (int, float) else None


ENERGY_SENSORS = (
    ("electrical_power", "Potenza elettrica stimata", UnitOfPower.WATT, SensorDeviceClass.POWER),
    ("thermal_power", "Potenza termica stimata", UnitOfPower.WATT, SensorDeviceClass.POWER),
    ("electrical_energy", "Consumo energetico stimato", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY),
    ("thermal_energy", "Energia termica stimata", UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY),
    ("heating_hours", "Ore riscaldamento", UnitOfTime.HOURS, SensorDeviceClass.DURATION),
    ("fan_hours", "Ore ventilazione", UnitOfTime.HOURS, SensorDeviceClass.DURATION),
)


class VertigoEnergySensor(VertigoEntity, SensorEntity):
    """Expose calibrated estimates and observed operating hours."""

    def __init__(self, coordinator, index, key, name, unit, device_class):
        super().__init__(coordinator, key, name, ())
        self.index = index
        self._attr_native_unit_of_measurement = unit
        self._attr_device_class = device_class
        self._attr_state_class = (
            SensorStateClass.MEASUREMENT if index < 2 else SensorStateClass.TOTAL_INCREASING
        )

    @property
    def native_value(self):
        energy = self.coordinator.energy
        value = energy.current[self.index] if self.index < 2 else energy.totals[self.index - 2]
        return round(value, 6) if value is not None else None

    @property
    def extra_state_attributes(self):
        return {"method": "estimated_not_metered" if self.index < 4 else "observed_runtime"}
