"""Diagnostics without addresses or device IDs."""

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import HiThermostatEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HiThermostatEntry
) -> dict[str, Any]:
    """Return the decoded state."""
    coordinator = entry.runtime_data
    return {
        "firmware": entry.data["firmware"],
        "settings": coordinator.settings.raw.hex(" "),
        "latest": asdict(coordinator.data.latest),
        "zones": {str(zone): asdict(status) for zone, status in coordinator.data.zones.items()},
        "last_update_success": coordinator.last_update_success,
    }
