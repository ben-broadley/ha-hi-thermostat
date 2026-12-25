"""The protocol, against bytes captured from real thermostats."""

from datetime import datetime

import pytest

from custom_components.hi_thermostat import protocol as p

from ..fake import SETTINGS, FakeThermostat


def status(text):
    return p.parse_status(bytes.fromhex(text))


def test_status_zone_1():
    got = status("000b0201040104000520260 08c".replace(" ", ""))
    assert (got.power, got.manual, got.zone, got.zone_1_output) == (True, True, 1, True)
    assert (got.target_temperature, got.air_temperature, got.floor_temperature) == (26, 26, 14)
    assert (got.weekday, got.hour, got.minute) == (5, 20, 26)


def test_status_zone_2():
    on = status("005b02010e00010005202800 8c".replace(" ", ""))
    off = status("004b02010e00000005202800 82".replace(" ", ""))
    assert on.zone == off.zone == 2
    assert on.switched_on and on.zone_2_output
    assert not off.switched_on and not off.zone_2_output and off.zone_1_output


def test_sensor_fault_and_below_zero():
    assert status("000002" + "7fff" + "0000" + "0006" + "0718" + "7cff").air_temperature is None
    assert status("000002" + "fff6" + "0000" + "0006" + "0718" + "008c").air_temperature == -1


def test_settings():
    got = p.parse_settings(b"\x01" + bytes.fromhex(SETTINGS))
    assert (got.zones, got.minimum, got.maximum, got.fahrenheit) == (2, 5, 40, False)
    assert (got.get(p.SENSOR_USED), got.get(p.DIFFERENTIAL), got.get(p.FLOOR_LIMIT)) == (2, 10, 400)
    assert got.offers(p.KEY_LOCK) and got.offers(p.FROST_PROTECTION)
    assert not got.offers(p.KEY_SOUND) and not got.offers(p.PREHEAT)


def test_schedule_round_trip_with_skipped_period():
    raw = b"\x02" + bytes.fromhex("053000e6083080a0170000e622000032") * 7
    week = p.parse_schedule(raw)
    assert week[0][0] == p.Period(5, 30, 230)
    assert week[0][1] == p.Period(8, 30, 160, skipped=True)
    assert p.build_schedule(week) == b"\x04" + raw[1:]


@pytest.mark.parametrize("data", [b"", b"\x00", b"\x01" + bytes(12), bytes(12)])
def test_bad_answers(data):
    for parse in (p.parse_status, p.parse_settings, p.parse_schedule):
        with pytest.raises(p.ThermostatError):
            parse(data)


def test_frames():
    assert p.frame(3).hex() == "0000000303000003"
    assert p.frame(0x93, bytes(200))[4:6] == bytes((203 & 0x7F | 0x80, 1))


def test_discovery():
    fields = b"\x00\x02id\x00\x06\x02\x00\x00\x00\x00\x01\x00\x08" + b"04020037"
    head = b"\x00\x00\x00\x03\x20\x00\x00\x04"
    assert p.parse_discovery(head + fields) == p.Device("id", "02:00:00:00:00:01", "04020037")
    for bad in (b"", head, head + fields[:9]):
        with pytest.raises(p.ThermostatError):
            p.parse_discovery(bad)


async def test_session(monkeypatch):
    monkeypatch.setattr(p, "SCHEDULE_WAIT", 0.05)
    async with FakeThermostat() as unit, p.connect("127.0.0.1", unit.port) as session:
        await session.set_clock(datetime(2026, 12, 27, 7, 29, 51))
        assert unit.commands[-1].hex() == "0d51290727001226"
        await session.set_target(-5)
        assert unit.commands[-1].hex() == "0efffb"
        await session.select_zone(2)
        week = await session.schedule()
        week[1][0] = p.Period(6, 0, 1)
        await session.set_schedule(week)
        assert (await session.schedule())[1][0].hour == 6
        assert unit.drop_long == 0  # it was sent again until it got through
        unit.drop_long = 99
        with pytest.raises(p.ThermostatError):
            await session.set_schedule([[p.Period(1, 0, 0)] * 4] * 7)
        unit.drop_long = 0
        before = bytes(unit.settings)
        settings = await session.change_setting(p.FLOOR_CALIBRATION, -20)
        assert settings.get(p.FLOOR_CALIBRATION) == -20 and unit.settings[3] == 0xEC
        assert unit.settings[:3] == before[:3] and unit.settings[4:] == before[4:]
        unit.refuse = True
        with pytest.raises(p.ThermostatError):
            await session.change_setting(p.KEY_LOCK, 1)
        with pytest.raises(p.ThermostatError):
            await session.set_power(True)
        with pytest.raises(p.ThermostatError):
            await session.set_schedule([[p.Period(1, 0, 0)] * 4] * 7)


async def test_nobody_there(unused_tcp_port):
    with pytest.raises(p.ThermostatError):
        async with p.connect("127.0.0.1", unused_tcp_port):
            pass
    with pytest.raises(p.ThermostatError):
        await p.identify("127.0.0.1", unused_tcp_port, attempts=1)
