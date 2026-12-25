"""Zone 2: plain on/off, such as a towel rail."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import HiThermostatCoordinator, HiThermostatEntry
from .entity import HiThermostatEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HiThermostatEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add zone 2 where there is one."""
    if entry.runtime_data.settings.zones > 1:
        async_add_entities([ZoneTwoSwitch(entry.runtime_data)])


class ZoneTwoSwitch(HiThermostatEntity, SwitchEntity):
    """Zone 2 only runs while the thermostat's shared power is on."""

    _attr_translation_key = "zone_2"

    def __init__(self, coordinator: HiThermostatCoordinator) -> None:
        """Set up the switch."""
        super().__init__(coordinator, "zone_2")

    @property
    def is_on(self) -> bool:
        """Say whether zone 2 is on."""
        data = self.coordinator.data
        return data.latest.power and data.zones[2].switched_on

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn zone 2 on, but never start zone 1's heating as a side effect."""
        if not self.coordinator.data.latest.power:
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="power_off")
        await self.coordinator.async_command(2, lambda session: session.set_target(1))

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn zone 2 off."""
        await self.coordinator.async_command(2, lambda session: session.set_target(0))
