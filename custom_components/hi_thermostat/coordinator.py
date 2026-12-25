"""Polls one thermostat and sends it commands."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import CLOCK_TOLERANCE_MINUTES, CONF_KEEP_CLOCK, DOMAIN, SCAN_INTERVAL
from .protocol import (
    SESSION_LIMIT,
    Session,
    Setting,
    Settings,
    Status,
    ThermostatError,
    connect,
)

_LOGGER = logging.getLogger(__name__)

RETRY_DELAY = 1
MISSED_UPDATES_ALLOWED = 2  # the Wi-Fi drops out now and then

type HiThermostatEntry = ConfigEntry[HiThermostatCoordinator]


@dataclass(frozen=True, slots=True)
class Data:
    """The latest status, plus the last status seen for each zone."""

    latest: Status
    settings: Settings
    zones: dict[int, Status] = field(default_factory=dict)


class HiThermostatCoordinator(DataUpdateCoordinator[Data]):
    """One thermostat.

    A two-zone thermostat only reports the zone it is showing. The other zone is
    looked up once at startup and after each command, never on every poll,
    because that changes the wall panel for a moment.
    """

    config_entry: HiThermostatEntry

    def __init__(self, hass: HomeAssistant, entry: HiThermostatEntry) -> None:
        """Set up polling."""
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=entry.title, update_interval=SCAN_INTERVAL
        )
        self.host: str = entry.data[CONF_HOST]
        self._lock = asyncio.Lock()
        self._missed = 0

    @property
    def settings(self) -> Settings:
        """Return the thermostat's settings."""
        return self.data.settings

    async def _run[T](
        self, action: Callable[[Session], Awaitable[T]], limit: float = SESSION_LIMIT
    ) -> T:
        """Run an action on the thermostat, trying short ones again on a new connection."""
        attempts = 1 if limit > SESSION_LIMIT else 2
        async with self._lock:
            while True:
                attempts -= 1
                try:
                    async with connect(self.host, limit=limit) as session:
                        return await action(session)
                except ThermostatError:
                    if not attempts:
                        raise
                await asyncio.sleep(RETRY_DELAY)

    async def _async_update_data(self) -> Data:
        try:
            settings, latest, zones = await self._run(self._read)
        except ThermostatError as err:
            self._missed += 1
            if self.data and self._missed <= MISSED_UPDATES_ALLOWED:
                _LOGGER.debug("%s missed an update: %s", self.name, err)
                return self.data
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="no_answer") from err
        self._missed = 0
        if settings.fahrenheit:
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="fahrenheit")
        return Data(latest, settings, zones)

    async def _read(self, session: Session) -> tuple[Settings, Status, dict[int, Status]]:
        settings = await session.settings()
        latest = await session.status()
        await self._check_clock(session, latest)
        zones = dict(self.data.zones) if self.data else {}
        zones[latest.zone] = latest
        if len(zones) < settings.zones:
            zones |= await self._other_zone(session, latest)
        return settings, latest, zones

    async def _other_zone(self, session: Session, shown: Status) -> dict[int, Status]:
        other = 3 - shown.zone
        await session.select_zone(other)
        try:
            return {other: await session.status()}
        finally:
            await session.select_zone(shown.zone)

    async def _check_clock(self, session: Session, status: Status) -> None:
        """Correct the clock: the phone app sets it to the phone's own time zone."""
        if not self.config_entry.options.get(CONF_KEEP_CLOCK, True):
            return
        now = dt_util.now()
        week = 7 * 24 * 60
        shown = (status.weekday * 24 + status.hour) * 60 + status.minute
        actual = ((now.isoweekday() % 7) * 24 + now.hour) * 60 + now.minute
        drift = abs(shown - actual)
        if min(drift, week - drift) > CLOCK_TOLERANCE_MINUTES:
            _LOGGER.info("Correcting the clock of %s", self.name)
            await session.set_clock(now)

    async def async_command[T](
        self,
        zone: int,
        action: Callable[[Session], Awaitable[T]],
        limit: float = SESSION_LIMIT,
    ) -> T:
        """Run an action on one zone, put the wall panel back, and refresh."""

        async def run(session: Session) -> tuple[T, Status, Status]:
            before = await session.status()
            switch = self.settings.zones > 1 and before.zone != zone
            if switch:
                await session.select_zone(zone)
            try:
                result = await action(session)
                changed = await session.status()
            finally:
                if switch:
                    await session.select_zone(before.zone)
            return result, changed, await session.status()

        try:
            result, changed, latest = await self._run(run, limit)
        except ThermostatError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed"
            ) from err
        zones = {**self.data.zones, zone: changed, latest.zone: latest}
        self.async_set_updated_data(Data(latest, self.settings, zones))
        return result

    async def async_change_setting(self, setting: Setting, value: int) -> None:
        """Change one setting of the thermostat."""
        try:
            settings = await self._run(lambda session: session.change_setting(setting, value))
        except ThermostatError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="command_failed"
            ) from err
        self.async_set_updated_data(replace(self.data, settings=settings))

    async def async_set_clock(self) -> None:
        """Set the thermostat's clock to Home Assistant's time."""
        zone = self.data.latest.zone
        await self.async_command(zone, lambda session: session.set_clock(dt_util.now()))
