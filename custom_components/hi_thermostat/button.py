"""Set the thermostat's clock now."""

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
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
    """Add the button."""
    async_add_entities([SetClock(entry.runtime_data)])


class SetClock(HiThermostatEntity, ButtonEntity):
    """Set the clock to Home Assistant's time."""

    _attr_entity_category = EntityCategory.CONFIG
    _attr_translation_key = "set_clock"

    def __init__(self, coordinator: HiThermostatCoordinator) -> None:
        """Set up the button."""
        super().__init__(coordinator, "set_clock")

    async def async_press(self) -> None:
        """Set the clock."""
        await self.coordinator.async_set_clock()
