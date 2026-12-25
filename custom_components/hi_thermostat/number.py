"""Settings that are temperatures."""

from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.const import EntityCategory, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HiThermostatCoordinator, HiThermostatEntry
from .entity import HiThermostatEntity
from .protocol import (
    AIR_CALIBRATION,
    DIFFERENTIAL,
    FLOOR_CALIBRATION,
    FLOOR_LIMIT,
    MAXIMUM,
    MINIMUM,
    Setting,
)

PARALLEL_UPDATES = 0

# The same ranges as the phone app
NUMBERS = {
    "differential": (DIFFERENTIAL, 1, 10),
    "air_calibration": (AIR_CALIBRATION, -5, 5),
    "floor_calibration": (FLOOR_CALIBRATION, -5, 5),
    "floor_limit": (FLOOR_LIMIT, 20, 40),
    "minimum": (MINIMUM, 5, 20),
    "maximum": (MAXIMUM, 40, 90),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HiThermostatEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the settings this model offers."""
    coordinator = entry.runtime_data
    async_add_entities(
        SettingNumber(coordinator, key, *spec)
        for key, spec in NUMBERS.items()
        if coordinator.settings.offers(spec[0])
    )


class SettingNumber(HiThermostatEntity, NumberEntity):
    """A temperature setting, in whole degrees."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_mode = NumberMode.BOX
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(
        self,
        coordinator: HiThermostatCoordinator,
        key: str,
        setting: Setting,
        lowest: int,
        highest: int,
    ) -> None:
        """Set up the number."""
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._attr_native_min_value = lowest
        self._attr_native_max_value = highest
        # Differences must not be converted like temperatures
        if setting.size == 2:
            self._attr_device_class = NumberDeviceClass.TEMPERATURE
        self._setting = setting

    @property
    def native_value(self) -> float:
        """Return the setting."""
        return self.coordinator.settings.get(self._setting) / 10

    async def async_set_native_value(self, value: float) -> None:
        """Change the setting."""
        await self.coordinator.async_change_setting(self._setting, round(value) * 10)
