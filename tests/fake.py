"""A pretend thermostat that speaks the real protocol on localhost."""

import asyncio
import contextlib

from custom_components.hi_thermostat.protocol import _bcd, _read_frame, frame

PASSCODE = b"\x00\x0aABCDEFGHIJ"
# Real answers from a two-zone and a one-zone unit
SETTINGS = "020a0000010190000000000105003201900 21e0000000104000032 7f9f0000".replace(" ", "")
TEMPERATURES = "053000e6083000a0170000e622000032"
SWITCHES = "05300001083000001700000122000000"


class FakeThermostat:
    """Keeps one shared power, and a mode, value and week per zone."""

    def __init__(self, hardware=5):
        self.power, self.zone = 0, 1
        self.settings = bytearray.fromhex(SETTINGS)
        self.settings[12] = hardware
        self.manual, self.value = {1: 1, 2: 1}, {1: 260, 2: 0}
        self.week = {1: bytes.fromhex(TEMPERATURES * 7), 2: bytes.fromhex(SWITCHES * 7)}
        self.clock = [0, 18, 7, 26, 6, 12, 26]
        self.commands, self.refuse, self.silent = [], False, False
        self.drop_long = 3  # long messages are often lost

    async def __aenter__(self):
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]
        return self

    async def __aexit__(self, *args):
        self.server.close()

    def status(self):
        flags = self.power | self.manual[self.zone] << 1 | (self.zone == 2) << 6
        flags |= (self.power and 1) << 3 | (self.power and self.value[2]) << 4
        value = self.value[self.zone]
        head = bytes((0, flags, 2, 1, 4, value >> 8, value & 255, 0, self.clock[4]))
        return head + bytes((_bcd(self.clock[2]), _bcd(self.clock[1]), 0, 0x8C))

    def answer(self, data):
        self.commands.append(data)
        code, rest = data[0], data[1:]
        if code == 0x00:
            return self.status()
        if code == 0x01:
            return b"\x01" + self.settings
        if code == 0x02:
            return b"\x02" + self.week[self.zone]
        if self.refuse:
            return bytes((code, 0xEE))
        if code == 0x03:
            assert len(rest) == 27
            self.settings[:27] = rest
        elif code == 0x04:
            self.week[self.zone] = rest
        elif code == 0x0A:
            self.power = rest[0]
        elif code == 0x0C:
            self.manual[self.zone] = rest[0]
        elif code == 0x0D:
            self.clock = [(b >> 4) * 10 + (b & 15) for b in rest]
        elif code == 0x0E:
            self.value[self.zone] = rest[0] << 8 | rest[1]
        elif code == 0x0F:
            self.zone = rest[0] + 1
        return data

    async def _serve(self, reader, writer):
        with contextlib.suppress(asyncio.IncompleteReadError, ConnectionError):
            while True:
                command, data = await _read_frame(reader)
                if self.silent:
                    continue
                if command == 0x06:
                    writer.write(frame(0x07, PASSCODE))
                elif command == 0x08:
                    writer.write(frame(0x09, b"\x00" if data == PASSCODE else b"\x01"))
                elif command == 0x93:
                    if len(data) > 100 and self.drop_long:
                        self.drop_long -= 1
                        continue
                    # Real units also push status in between
                    writer.write(frame(0x91, b"\x06" + self.status()))
                    writer.write(frame(0x94, data[:4] + b"\x06" + self.answer(data[5:])))
        writer.close()
