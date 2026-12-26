"""Read and change the weekly schedules kept in the thermostat."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL, POLICY_READ
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .const import DOMAIN
from .coordinator import HiThermostatCoordinator
from .protocol import SCHEDULE_LIMIT, Period, Session, Settings

WEEK = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
WEEKDAYS = {"mon", "tue", "wed", "thu", "fri"}
WEEKEND = {"sat", "sun"}
PERIODS = ("wake", "leave", "return", "sleep")
TARGET = {
    vol.Required(ATTR_DEVICE_ID): cv.string,
    vol.Required("zone", default=1): vol.All(vol.Coerce(int), vol.In((1, 2))),
}
PERIOD = vol.Schema(
    {
        vol.Required("time"): cv.time,
        vol.Exclusive("temperature", "value"): vol.Coerce(float),
        vol.Exclusive("on", "value"): cv.boolean,
        vol.Optional("enabled", default=True): cv.boolean,
        vol.Optional("period"): cv.string,
    }
)


async def _check_permission(
    hass: HomeAssistant, call: ServiceCall, unique_id: str, policy: str
) -> None:
    """Ask of the caller what the thermostat's own actions ask.

    Home Assistant checks this for entity actions only. A call with no user, such as from an
    automation, is allowed.
    """
    if call.context.user_id is None:
        return
    user = await hass.auth.async_get_user(call.context.user_id)
    entity_id = er.async_get(hass).async_get_entity_id("climate", DOMAIN, f"{unique_id}_climate")
    if user is None or not user.permissions.check_entity(entity_id or "", policy):
        raise Unauthorized(context=call.context, entity_id=entity_id, permission=policy)


async def _coordinator(
    hass: HomeAssistant, call: ServiceCall, policy: str
) -> HiThermostatCoordinator:
    device = dr.async_get(hass).async_get(call.data[ATTR_DEVICE_ID])
    entry = hass.config_entries.async_get_entry(device.config_entry_id) if device else None
    if not entry or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="unknown_device")
    await _check_permission(hass, call, entry.unique_id, policy)
    coordinator: HiThermostatCoordinator = entry.runtime_data
    if call.data["zone"] > coordinator.settings.zones:
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="no_zone_2")
    return coordinator


def _names(count: int) -> tuple[str, ...]:
    return PERIODS if count == len(PERIODS) else tuple(f"period_{i + 1}" for i in range(count))


def _can_skip(day: str, index: int) -> bool:
    """Leave and return can be left out at the weekend, as in the phone app."""
    return day in WEEKEND and index in (1, 2)


def _describe(zone: int, day: str, steps: list[Period]) -> list[dict[str, Any]]:
    return [
        {
            "period": name,
            "time": f"{step.hour:02d}:{step.minute:02d}",
            **({"temperature": step.value / 10} if zone == 1 else {"on": bool(step.value)}),
            **({"enabled": not step.skipped} if _can_skip(day, index) else {}),
        }
        for index, (name, step) in enumerate(zip(_names(len(steps)), steps, strict=True))
    ]


def _day(call: ServiceCall, settings: Settings, day: str, current: list[Period]) -> list[Period]:
    """Turn the caller's periods into one day."""
    zone, wanted = call.data["zone"], call.data["periods"]
    key = "temperature" if zone == 1 else "on"
    times = [step["time"] for step in wanted]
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
    if any(not s["enabled"] and not _can_skip(day, i) for i, s in enumerate(wanted)):
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="cannot_skip")
    return [
        Period(
            hour=step["time"].hour,
            minute=step["time"].minute,
            value=round(step[key] * 2) * 5 if zone == 1 else int(step[key]),
            skipped=not step["enabled"],
        )
        for step in wanted
    ]


def _check_layout(settings: Settings, days: set[str]) -> None:
    """In the 5+2 layout, weekdays belong together and so does the weekend."""
    if not settings.seven_day and any(
        days & group and not group <= days for group in (WEEKDAYS, WEEKEND)
    ):
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="five_two")


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register both actions."""

    async def get_schedule(call: ServiceCall) -> dict[str, Any]:
        coordinator = await _coordinator(hass, call, POLICY_READ)
        zone = call.data["zone"]
        week = await coordinator.async_command(zone, Session.schedule)
        settings = coordinator.settings
        return {
            "layout": "seven_day" if settings.seven_day else "five_two",
            "minimum": settings.minimum,
            "maximum": settings.maximum,
            "days": {
                name: _describe(zone, name, day) for name, day in zip(WEEK, week, strict=True)
            },
        }

    async def set_schedule(call: ServiceCall) -> None:
        coordinator = await _coordinator(hass, call, POLICY_CONTROL)
        settings = coordinator.settings
        _check_layout(settings, set(call.data["days"]))

        async def action(session: Session) -> None:
            week = await session.schedule()
            for name in call.data["days"]:
                index = WEEK.index(name)
                week[index] = _day(call, settings, name, week[index])
            await session.set_schedule(week)

        await coordinator.async_command(call.data["zone"], action, SCHEDULE_LIMIT)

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
