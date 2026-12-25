"""Zone 1: heating to a temperature."""

from __future__ import annotations

from typing import Any

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ClimateEntity,
    ClimateEntityFeature,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import HiThermostatCoordinator, HiThermostatEntry
from .entity import HiThermostatEntity
from .protocol import Session, Status

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HiThermostatEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the thermostat."""
    async_add_entities([HiThermostatClimate(entry.runtime_data)])


class HiThermostatClimate(HiThermostatEntity, ClimateEntity):
    """The thermostat's power, mode and zone 1 temperature."""

    _attr_name = None
    _attr_translation_key = "thermostat"
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_target_temperature_step = 0.5
    _attr_hvac_modes = [HVACMode.OFF, HVACMode.HEAT, HVACMode.AUTO]
    _attr_supported_features = (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )

    def __init__(self, coordinator: HiThermostatCoordinator) -> None:
        """Set up the thermostat."""
        super().__init__(coordinator, "climate")

    @property
    def min_temp(self) -> float:
        """Return the lowest temperature the thermostat allows."""
        return self.coordinator.settings.minimum

    @property
    def max_temp(self) -> float:
        """Return the highest temperature the thermostat allows."""
        return self.coordinator.settings.maximum

    @property
    def _zone(self) -> Status:
        return self.coordinator.data.zones[1]

    @property
    def hvac_mode(self) -> HVACMode:
        """Off, held by hand, or following the schedule."""
        if not self.coordinator.data.latest.power:
            return HVACMode.OFF
        return HVACMode.HEAT if self._zone.manual else HVACMode.AUTO

    @property
    def hvac_action(self) -> HVACAction:
        """Say whether zone 1 is heating."""
        latest = self.coordinator.data.latest
        if not latest.power:
            return HVACAction.OFF
        return HVACAction.HEATING if latest.zone_1_output else HVACAction.IDLE

    @property
    def native_current_temperature(self) -> float | None:
        """Return the air temperature."""
        return self.coordinator.data.latest.air_temperature

    @property
    def native_target_temperature(self) -> float:
        """Return zone 1's target."""
        return self._zone.target_temperature

    async def async_set_hvac_mode(self, hvac_mode: HVACMode) -> None:
        """Switch the power, and choose manual or schedule."""

        async def action(session: Session) -> None:
            if hvac_mode != HVACMode.OFF:
                await session.set_manual(hvac_mode == HVACMode.HEAT)
            await session.set_power(hvac_mode != HVACMode.OFF)

        await self.coordinator.async_command(1, action)

    async def async_turn_on(self) -> None:
        """Turn the power on and keep the mode."""
        await self.coordinator.async_command(1, lambda session: session.set_power(True))

    async def async_turn_off(self) -> None:
        """Turn the power off, for both zones."""
        await self.coordinator.async_command(1, lambda session: session.set_power(False))

    async def async_set_temperature(self, **kwargs: Any) -> None:
        """Set zone 1's temperature. This does not turn the power on."""
        if (mode := kwargs.get(ATTR_HVAC_MODE)) is not None:
            await self.async_set_hvac_mode(mode)
        raw = round(kwargs[ATTR_TEMPERATURE] * 2) * 5
        await self.coordinator.async_command(1, lambda session: session.set_target(raw))
