"""Zone 2's mode, and settings with a list of choices."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HiThermostatCoordinator, HiThermostatEntry
from .entity import HiThermostatEntity
from .protocol import READOUT, SENSOR_USED, SEVEN_DAY, Setting

PARALLEL_UPDATES = 0

# The options are in the thermostat's own order: the position is the value
SELECTS = {
    "sensor_used": (SENSOR_USED, ["air", "air_and_floor", "floor"]),
    "temperature_shown": (READOUT, ["air", "floor"]),
    "schedule_layout": (SEVEN_DAY, ["five_two", "seven_day"]),
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HiThermostatEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add zone 2's mode where there is a zone 2."""
    coordinator = entry.runtime_data
    entities: list[SelectEntity] = [
        SettingSelect(coordinator, key, setting, options)
        for key, (setting, options) in SELECTS.items()
        if coordinator.settings.offers(setting)
    ]
    if coordinator.settings.zones > 1:
        entities.append(ZoneTwoMode(coordinator))
    async_add_entities(entities)


class ZoneTwoMode(HiThermostatEntity, SelectEntity):
    """Manual, or following zone 2's schedule."""

    _attr_translation_key = "zone_2_mode"
    _attr_options = ["manual", "schedule"]

    def __init__(self, coordinator: HiThermostatCoordinator) -> None:
        """Set up the choice."""
        super().__init__(coordinator, "zone_2_mode")

    @property
    def current_option(self) -> str:
        """Return the mode."""
        return "manual" if self.coordinator.data.zones[2].manual else "schedule"

    async def async_select_option(self, option: str) -> None:
        """Change the mode."""
        await self.coordinator.async_command(
            2, lambda session: session.set_manual(option == "manual")
        )


class SettingSelect(HiThermostatEntity, SelectEntity):
    """A setting with a list of choices."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self, coordinator: HiThermostatCoordinator, key: str, setting: Setting, options: list[str]
    ) -> None:
        """Set up the choice."""
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._attr_options = options
        self._setting = setting

    @property
    def current_option(self) -> str | None:
        """Return the setting."""
        value = self.coordinator.settings.get(self._setting)
        return self.options[value] if 0 <= value < len(self.options) else None

    async def async_select_option(self, option: str) -> None:
        """Change the setting."""
        await self.coordinator.async_change_setting(self._setting, self.options.index(option))
