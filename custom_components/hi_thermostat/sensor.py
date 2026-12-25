"""Floor temperature."""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HiThermostatCoordinator, HiThermostatEntry
from .entity import HiThermostatEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HiThermostatEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the floor temperature."""
    async_add_entities([FloorTemperature(entry.runtime_data)])


class FloorTemperature(HiThermostatEntity, SensorEntity):
    """The floor probe, as the thermostat reports it."""

    _attr_translation_key = "floor_temperature"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: HiThermostatCoordinator) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, "floor_temperature")

    @property
    def native_value(self) -> float | None:
        """Return the floor temperature."""
        return self.coordinator.data.latest.floor_temperature
