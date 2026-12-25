"""Local protocol of the thermostats behind the "Hi Thermostat" app.

The Wi-Fi module speaks the Gizwits GAgent LAN protocol. The thermostat's own
commands travel inside it. This file has no Home Assistant imports.

The GAgent framing and the first commands were documented by
https://github.com/pradeepvemulakonda/ha-gizwits-thermostat (MIT).
"""

from __future__ import annotations

import asyncio
import contextlib
import struct
from dataclasses import dataclass
from datetime import datetime

TCP_PORT = 12416
UDP_PORT = 12414
PREFIX = b"\x00\x00\x00\x03"

DISCOVER, DISCOVER_REPLY = 0x03, 0x04
PASSCODE, PASSCODE_REPLY = 0x06, 0x07
LOGIN, LOGIN_REPLY = 0x08, 0x09
CONTROL, CONTROL_REPLY = 0x93, 0x94

STATUS, SETTINGS, READ_SCHEDULE, WRITE_SETTINGS, WRITE_SCHEDULE = 0x00, 0x01, 0x02, 0x03, 0x04
POWER, MODE, CLOCK, TARGET, ZONE, CANCEL_OVERRIDE = 0x0A, 0x0C, 0x0D, 0x0E, 0x0F, 0x10

TWO_ZONE_HARDWARE = (5, 6)
HARDWARE = 12  # position in the settings
SETTINGS_WRITTEN = 27  # the rest says which settings the model offers
SKIPPED = 0x80
DAYS = 7
MAX_FRAME = 4096

# A whole week is a long message: about 1 in 6 got through on real thermostats
SCHEDULE_ATTEMPTS = 35
SCHEDULE_WAIT = 2
SESSION_LIMIT = 20
SCHEDULE_LIMIT = 100


class ThermostatError(Exception):
    """The thermostat could not be reached or gave an unusable answer."""


@dataclass(frozen=True, slots=True)
class Status:
    """What the thermostat reports about itself and the zone it is showing."""

    power: bool
    manual: bool
    key_lock: bool
    zone_1_output: bool
    zone_2_output: bool
    frost_protection: bool
    zone: int
    override: bool
    air_temperature: float | None
    target_raw: int
    weekday: int
    hour: int
    minute: int
    floor_temperature: float | None

    @property
    def target_temperature(self) -> float:
        """Zone 1's target."""
        return self.target_raw / 10

    @property
    def switched_on(self) -> bool:
        """Zone 2's own on/off."""
        return self.target_raw != 0


@dataclass(frozen=True, slots=True)
class Setting:
    """Where one setting lives. The bit says whether this model offers it."""

    offset: int
    bit: int
    size: int = 1


SENSOR_USED = Setting(0, 0)
DIFFERENTIAL = Setting(1, 1)
AIR_CALIBRATION = Setting(2, 2)
FLOOR_CALIBRATION = Setting(3, 3)
READOUT = Setting(4, 4)
FLOOR_LIMIT = Setting(5, 5, 2)
UNIT = Setting(7, 6)
FROST_PROTECTION = Setting(9, 8)
SEVEN_DAY = Setting(10, 9)
MINIMUM = Setting(13, 11, 2)
MAXIMUM = Setting(15, 12, 2)
KEY_LOCK = Setting(19, 15)
KEY_SOUND = Setting(20, 16)
PREHEAT = Setting(21, 17)


@dataclass(frozen=True, slots=True)
class Settings:
    """The settings menu, kept as the bytes the thermostat sent."""

    raw: bytes

    def get(self, setting: Setting) -> int:
        """Return a setting's raw value. Temperatures are x10."""
        end = setting.offset + setting.size
        return int.from_bytes(self.raw[setting.offset : end], signed=True)

    def offers(self, setting: Setting) -> bool:
        """Say whether the phone app would show this setting for this model."""
        flags = self.raw[SETTINGS_WRITTEN:]
        return bool(flags[setting.bit // 8] >> setting.bit % 8 & 1)

    @property
    def zones(self) -> int:
        """Return how many zones the hardware has."""
        return 2 if self.raw[HARDWARE] in TWO_ZONE_HARDWARE else 1

    @property
    def minimum(self) -> float:
        """Return the lowest temperature that can be set."""
        return self.get(MINIMUM) / 10

    @property
    def maximum(self) -> float:
        """Return the highest temperature that can be set."""
        return self.get(MAXIMUM) / 10

    @property
    def fahrenheit(self) -> bool:
        """Say whether it is set to Fahrenheit."""
        return self.get(UNIT) != 0

    @property
    def seven_day(self) -> bool:
        """Say whether each day has its own schedule, rather than 5+2."""
        return self.get(SEVEN_DAY) != 0


@dataclass(frozen=True, slots=True)
class Period:
    """One schedule step. The value is a raw temperature (x10) or 0/1 for zone 2."""

    hour: int
    minute: int
    value: int
    skipped: bool = False


@dataclass(frozen=True, slots=True)
class Device:
    """Identity from discovery."""

    device_id: str
    mac: str
    firmware: str


def _bcd(value: int) -> int:
    return value // 10 * 16 + value % 10


def _from_bcd(value: int) -> int:
    return (value >> 4) * 10 + (value & 0x0F)


def _signed(high: int, low: int) -> int:
    return struct.unpack(">h", bytes((high, low)))[0]


def _temperature(high: int, low: int) -> float | None:
    if high in (0x7B, 0x7C, 0x7F) and low == 0xFF:  # too low, too high, sensor fault
        return None
    return _signed(high, low) / 10


def frame(command: int, payload: bytes = b"") -> bytes:
    """Wrap a payload, with the length as a variable-length integer."""
    body = bytes((0, 0, command)) + payload
    size, encoded = len(body), bytearray()
    while True:
        size, part = size >> 7, size & 0x7F
        encoded.append(part | (0x80 if size else 0))
        if not size:
            return PREFIX + bytes(encoded) + body


def parse_status(data: bytes) -> Status:
    """Parse the answer to a status request."""
    if len(data) != 13 or data[0] != STATUS:
        raise ThermostatError(f"unexpected status answer ({len(data)} bytes)")
    flags = data[1]
    return Status(
        power=bool(flags & 0x01),
        manual=bool(flags & 0x02),
        key_lock=bool(flags & 0x04),
        zone_1_output=bool(flags & 0x08),
        zone_2_output=bool(flags & 0x10),
        frost_protection=bool(flags & 0x20),
        zone=2 if flags & 0x40 else 1,
        override=bool(flags & 0x80),
        air_temperature=_temperature(data[3], data[4]),
        target_raw=_signed(data[5], data[6]),
        weekday=data[8],
        hour=_from_bcd(data[9]),
        minute=_from_bcd(data[10]),
        floor_temperature=_temperature(data[11], data[12]),
    )


def parse_settings(data: bytes) -> Settings:
    """Parse the answer to a settings request."""
    if len(data) != 32 or data[0] != SETTINGS:
        raise ThermostatError(f"unexpected settings answer ({len(data)} bytes)")
    return Settings(data[1:])


def parse_schedule(data: bytes) -> list[list[Period]]:
    """Parse a week, Sunday first."""
    body = data[1:]
    if data[:1] != bytes((READ_SCHEDULE,)) or not body or len(body) % (DAYS * 4):
        raise ThermostatError(f"unexpected schedule answer ({len(data)} bytes)")
    steps = [
        Period(
            hour=_from_bcd(body[i]),
            minute=_from_bcd(body[i + 1]),
            value=(body[i + 2] & 0x7F) << 8 | body[i + 3],
            skipped=bool(body[i + 2] & SKIPPED),
        )
        for i in range(0, len(body), 4)
    ]
    per_day = len(steps) // DAYS
    return [steps[i : i + per_day] for i in range(0, len(steps), per_day)]


def build_schedule(week: list[list[Period]]) -> bytes:
    """Build the command that writes a whole week, Sunday first."""
    data = bytearray((WRITE_SCHEDULE,))
    for day in week:
        for step in day:
            data += bytes(
                (
                    _bcd(step.hour),
                    _bcd(step.minute),
                    step.value >> 8 | (SKIPPED if step.skipped else 0),
                    step.value & 0xFF,
                )
            )
    return bytes(data)


async def _read_frame(reader: asyncio.StreamReader) -> tuple[int, bytes]:
    if await reader.readexactly(4) != PREFIX:
        raise ThermostatError("unexpected data")
    size = shift = 0
    while True:
        byte = (await reader.readexactly(1))[0]
        size |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            break
        if shift > 21:
            raise ThermostatError("unexpected length")
    if not 3 <= size <= MAX_FRAME:
        raise ThermostatError("unexpected length")
    body = await reader.readexactly(size)
    return body[2], body[3:]


class Session:
    """One logged-in connection."""

    def __init__(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        """Use an open connection."""
        self._reader = reader
        self._writer = writer
        self._sequence = 0

    async def _exchange(self, command: int, payload: bytes, reply: int, head: bytes = b"") -> bytes:
        self._writer.write(frame(command, payload))
        await self._writer.drain()
        while True:
            got, data = await _read_frame(self._reader)
            if got == reply and data.startswith(head):
                return data[len(head) :]

    async def login(self) -> None:
        """Use the passcode the thermostat hands out on the local network."""
        passcode = await self._exchange(PASSCODE, b"", PASSCODE_REPLY)
        result = await self._exchange(LOGIN, passcode, LOGIN_REPLY)
        if not result or result[-1]:
            raise ThermostatError("the thermostat refused the connection")

    async def request(self, data: bytes, attempts: int = 3, wait: float = 2.5) -> bytes:
        """Send one thermostat command and return the matching answer.

        The thermostat drops messages at random, long ones most of the time, so
        they are sent again. That is safe: every command states a final value.
        """
        self._sequence += 1
        head = struct.pack(">I", self._sequence)
        for attempt in range(attempts):
            with contextlib.suppress(*([] if attempt == attempts - 1 else [TimeoutError])):
                async with asyncio.timeout(wait):
                    answer = await self._exchange(
                        CONTROL, head + b"\x05" + data, CONTROL_REPLY, head
                    )
                break
        if len(answer) < 2 or answer[0] != 0x06 or answer[1] != data[0]:
            raise ThermostatError("unexpected answer")
        return answer[1:]

    async def _set(self, data: bytes) -> None:
        if await self.request(data) != data:
            raise ThermostatError("the thermostat did not accept the change")

    async def status(self) -> Status:
        """Read the status of the zone being shown."""
        return parse_status(await self.request(bytes((STATUS, 0))))

    async def settings(self) -> Settings:
        """Read the settings."""
        return parse_settings(await self.request(bytes((SETTINGS, 0))))

    async def change_setting(self, setting: Setting, value: int) -> Settings:
        """Change one setting, leave the others as they are now, and check it."""
        raw = bytearray((await self.settings()).raw[:SETTINGS_WRITTEN])
        end = setting.offset + setting.size
        raw[setting.offset : end] = value.to_bytes(setting.size, signed=True)
        await self.request(bytes((WRITE_SETTINGS,)) + raw)
        settings = await self.settings()
        if settings.raw[:SETTINGS_WRITTEN] != raw:
            raise ThermostatError("the thermostat did not keep the new setting")
        return settings

    async def select_zone(self, zone: int) -> None:
        """Choose the zone that is shown and that commands apply to."""
        await self._set(bytes((ZONE, zone - 1)))

    async def set_power(self, on: bool) -> None:
        """Turn the whole thermostat on or off."""
        await self._set(bytes((POWER, on)))

    async def set_manual(self, manual: bool) -> None:
        """Choose manual or schedule for the selected zone."""
        await self._set(bytes((MODE, manual)))

    async def set_target(self, raw: int) -> None:
        """Set the selected zone's temperature (x10), or 0/1 for zone 2."""
        await self._set(struct.pack(">Bh", TARGET, raw))

    async def cancel_override(self) -> None:
        """Go back to the schedule."""
        await self.request(bytes((CANCEL_OVERRIDE, 1)))

    async def set_clock(self, now: datetime) -> None:
        """Set the clock. Sunday is day 0."""
        values = (now.second, now.minute, now.hour, now.day)
        values += (now.isoweekday() % 7, now.month, now.year % 100)
        await self._set(bytes((CLOCK, *map(_bcd, values))))

    async def schedule(self) -> list[list[Period]]:
        """Read the selected zone's week."""
        return parse_schedule(await self.request(bytes((READ_SCHEDULE, 0))))

    async def set_schedule(self, week: list[list[Period]]) -> None:
        """Write the selected zone's week, then read it back to be sure."""
        with contextlib.suppress(TimeoutError):
            await self.request(build_schedule(week), SCHEDULE_ATTEMPTS, SCHEDULE_WAIT)
        if await self.schedule() != week:
            raise ThermostatError("the thermostat did not keep the new schedule")


@contextlib.asynccontextmanager
async def connect(host: str, port: int = TCP_PORT, limit: float = SESSION_LIMIT):
    """Open a short session, so the app and wall panel are never locked out."""
    writer = None
    try:
        async with asyncio.timeout(limit):
            async with asyncio.timeout(6):
                reader, writer = await asyncio.open_connection(host, port)
                session = Session(reader, writer)
                await session.login()
            yield session
    except (OSError, TimeoutError, asyncio.IncompleteReadError) as err:
        raise ThermostatError(f"no answer from {host}") from err
    finally:
        if writer:
            writer.close()
            with contextlib.suppress(OSError):
                await writer.wait_closed()


def parse_discovery(data: bytes) -> Device:
    """Parse a discovery answer."""
    fields, position = [], 8
    try:
        if data[:4] != PREFIX or data[7] != DISCOVER_REPLY:
            raise ThermostatError("not a thermostat")
        for _ in range(3):
            size = struct.unpack_from(">H", data, position)[0]
            value = data[position + 2 : position + 2 + size]
            if len(value) != size:
                raise ThermostatError("not a thermostat")
            fields.append(value)
            position += 2 + size
        return Device(fields[0].decode("ascii"), fields[1].hex(":"), fields[2].decode("ascii"))
    except (IndexError, struct.error, UnicodeDecodeError) as err:
        raise ThermostatError("not a thermostat") from err


async def identify(host: str, port: int = UDP_PORT, attempts: int = 4) -> Device:
    """Ask one address who it is."""
    loop = asyncio.get_running_loop()
    answer: asyncio.Future[bytes] = loop.create_future()

    class _Protocol(asyncio.DatagramProtocol):
        def datagram_received(self, data: bytes, addr) -> None:
            if not answer.done():
                answer.set_result(data)

        def error_received(self, exc: Exception) -> None:
            """Keep trying."""

    try:
        transport, _ = await loop.create_datagram_endpoint(_Protocol, remote_addr=(host, port))
    except OSError as err:
        raise ThermostatError(f"no answer from {host}") from err
    try:
        for _ in range(attempts):
            transport.sendto(frame(DISCOVER))
            done, _ = await asyncio.wait({answer}, timeout=1.5)
            if done:
                return parse_discovery(answer.result())
    finally:
        transport.close()
    raise ThermostatError(f"no answer from {host}")
