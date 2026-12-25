"""Zone 2 (plain on/off, such as a towel rail) and on/off settings."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import DOMAIN
from .coordinator import HiThermostatCoordinator, HiThermostatEntry
from .entity import HiThermostatEntity
from .protocol import FROST_PROTECTION, KEY_LOCK, KEY_SOUND, PREHEAT, Setting

PARALLEL_UPDATES = 0

SWITCHES = {
    "frost_protection": FROST_PROTECTION,
    "key_lock": KEY_LOCK,
    "key_sound": KEY_SOUND,
    "preheat": PREHEAT,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HiThermostatEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add zone 2 where there is one."""
    coordinator = entry.runtime_data
    entities: list[SwitchEntity] = [
        SettingSwitch(coordinator, key, setting)
        for key, setting in SWITCHES.items()
        if coordinator.settings.offers(setting)
    ]
    if coordinator.settings.zones > 1:
        entities.append(ZoneTwoSwitch(coordinator))
    async_add_entities(entities)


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


class SettingSwitch(HiThermostatEntity, SwitchEntity):
    """An on/off setting."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator: HiThermostatCoordinator, key: str, setting: Setting) -> None:
        """Set up the switch."""
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._setting = setting

    @property
    def is_on(self) -> bool:
        """Return the setting."""
        return self.coordinator.settings.get(self._setting) != 0

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Turn the setting on."""
        await self.coordinator.async_change_setting(self._setting, 1)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Turn the setting off."""
        await self.coordinator.async_change_setting(self._setting, 0)
