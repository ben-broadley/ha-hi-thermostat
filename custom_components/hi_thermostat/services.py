"""Read and change the weekly schedules kept in the thermostat."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .coordinator import HiThermostatCoordinator
from .protocol import Period, Session

WEEK = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
TARGET = {
    vol.Required(ATTR_DEVICE_ID): cv.string,
    vol.Required("zone", default=1): vol.All(vol.Coerce(int), vol.In((1, 2))),
}
PERIOD = vol.Schema(
    {
        vol.Required("time"): cv.time,
        vol.Exclusive("temperature", "value"): vol.Coerce(float),
        vol.Exclusive("on", "value"): cv.boolean,
    }
)


def _coordinator(hass: HomeAssistant, call: ServiceCall) -> HiThermostatCoordinator:
    device = dr.async_get(hass).async_get(call.data[ATTR_DEVICE_ID])
    for entry_id in device.config_entries if device else ():
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry and entry.domain == DOMAIN and entry.state is ConfigEntryState.LOADED:
            coordinator: HiThermostatCoordinator = entry.runtime_data
            if call.data["zone"] <= coordinator.settings.zones:
                return coordinator
            raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_zone_2")
    raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_device")


def _describe(zone: int, step: Period) -> dict[str, Any]:
    value = {"temperature": step.value / 10} if zone == 1 else {"on": bool(step.value)}
    return {"time": f"{step.hour:02d}:{step.minute:02d}", **value}


def _day(call: ServiceCall, coordinator: HiThermostatCoordinator, current: list[Period]):
    """Turn the caller's steps into one day of the same length."""
    zone, wanted = call.data["zone"], call.data["periods"]
    key = "temperature" if zone == 1 else "on"
    times = [step["time"] for step in wanted]
    settings = coordinator.settings
    if (
        len(wanted) != len(current)
        or times != sorted(set(times))
        or any(key not in step for step in wanted)
        or (zone == 1 and any(not settings.minimum <= s[key] <= settings.maximum for s in wanted))
    ):
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="bad_periods",
            translation_placeholders={"count": str(len(current)), "key": key},
        )
    return [
        replace(
            old,
            hour=new["time"].hour,
            minute=new["time"].minute,
            value=round(new[key] * 2) * 5 if zone == 1 else int(new[key]),
            skipped=False,
        )
        for old, new in zip(current, wanted, strict=True)
    ]


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register both actions."""

    async def get_schedule(call: ServiceCall) -> dict[str, Any]:
        coordinator, zone = _coordinator(hass, call), call.data["zone"]
        week = await coordinator.async_command(zone, Session.schedule)
        return {
            name: [_describe(zone, step) for step in day if not step.skipped]
            for name, day in zip(WEEK, week, strict=True)
        }

    async def set_schedule(call: ServiceCall) -> None:
        coordinator = _coordinator(hass, call)

        async def action(session: Session) -> None:
            week = await session.schedule()
            for name in call.data["days"]:
                index = WEEK.index(name)
                week[index] = _day(call, coordinator, week[index])
            await session.set_schedule(week)

        await coordinator.async_command(call.data["zone"], action)

    hass.services.async_register(
        DOMAIN,
        "get_schedule",
        get_schedule,
        vol.Schema(TARGET),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        "set_schedule",
        set_schedule,
        vol.Schema(
            {
                **TARGET,
                vol.Required("days"): vol.All(cv.ensure_list, [vol.In(WEEK)], vol.Length(min=1)),
                vol.Required("periods"): vol.All(cv.ensure_list, [PERIOD], vol.Length(min=1)),
            }
        ),
    )
