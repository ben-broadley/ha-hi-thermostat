"""Whether each zone's output is on."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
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
    """Add one sensor per zone."""
    coordinator = entry.runtime_data
    async_add_entities(
        ZoneOutput(coordinator, zone) for zone in range(1, coordinator.settings.zones + 1)
    )


class ZoneOutput(HiThermostatEntity, BinarySensorEntity):
    """One zone's heating output."""

    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, coordinator: HiThermostatCoordinator, zone: int) -> None:
        """Set up the sensor."""
        super().__init__(coordinator, f"zone_{zone}_output")
        self._attr_translation_key = f"zone_{zone}_output"
        self._zone = zone

    @property
    def is_on(self) -> bool:
        """Say whether the output is on."""
        latest = self.coordinator.data.latest
        return latest.zone_1_output if self._zone == 1 else latest.zone_2_output
