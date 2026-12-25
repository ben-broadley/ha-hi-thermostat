"""Zone 2's mode."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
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
    """Add zone 2's mode where there is a zone 2."""
    if entry.runtime_data.settings.zones > 1:
        async_add_entities([ZoneTwoMode(entry.runtime_data)])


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
