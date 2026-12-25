"""Shared entity code."""

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import HiThermostatCoordinator


class HiThermostatEntity(CoordinatorEntity[HiThermostatCoordinator]):
    """An entity of one thermostat."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: HiThermostatCoordinator, key: str) -> None:
        """Tie the entity to its thermostat."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            connections={(CONNECTION_NETWORK_MAC, entry.data["mac"])},
            manufacturer="Insbud Controls",
            model=f"Hi Thermostat, {coordinator.settings.zones} zone"
            + ("s" if coordinator.settings.zones > 1 else ""),
            name=entry.title,
            sw_version=entry.data["firmware"],
        )
