"""The whole integration in a real Home Assistant core, against a pretend thermostat."""

from datetime import datetime
from unittest.mock import patch

import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER, ConfigEntryState
from homeassistant.core import Context
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry, MockUser

import custom_components.hi_thermostat as integration
from custom_components.hi_thermostat import config_flow, coordinator, protocol
from custom_components.hi_thermostat.diagnostics import async_get_config_entry_diagnostics

from ..fake import FakeThermostat

DEVICE = protocol.Device("device-1", "02:00:00:00:00:01", "04020037")
CLIMATE, SWITCH = "climate.bathroom", "switch.bathroom_zone_2"
MODE = "select.bathroom_zone_2_mode"
LAYOUT = "select.bathroom_schedule_layout"


@pytest.fixture(autouse=True)
def setup(hass, enable_custom_integrations, socket_enabled):
    """Allow the integration and the local socket."""


@pytest.fixture
async def unit():
    async with FakeThermostat() as fake:
        real = protocol.connect
        port = fake.port
        with (
            patch.object(coordinator, "connect", lambda host, **kw: real("127.0.0.1", port, **kw)),
            patch.object(protocol, "SCHEDULE_WAIT", 0.05),
            patch.object(config_flow, "connect", lambda host: real("127.0.0.1", port)),
            patch.object(config_flow, "identify", return_value=DEVICE),
        ):
            yield fake


async def add(hass, **options):
    entry = MockConfigEntry(
        domain="hi_thermostat",
        title="Bathroom",
        unique_id="device-1",
        data={"host": "192.0.2.1", "mac": DEVICE.mac, "firmware": DEVICE.firmware},
        options=options,
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def act(hass, domain, service, entity, **data):
    await hass.services.async_call(domain, service, {"entity_id": entity, **data}, blocking=True)


async def test_two_zones(hass, unit):
    entry = await add(hass)
    state = hass.states.get(CLIMATE)
    assert state.state == "off"
    assert state.attributes["current_temperature"] == 26
    assert state.attributes["temperature"] == 26
    assert (state.attributes["min_temp"], state.attributes["max_temp"]) == (5, 40)
    assert hass.states.get("sensor.bathroom_floor_temperature").state == "14.0"
    assert unit.zone == 1  # put back after looking at zone 2

    # Zone 2 must not start zone 1's heating
    with pytest.raises(HomeAssistantError):
        await act(hass, "switch", "turn_on", SWITCH)
    assert unit.power == 0

    await act(hass, "climate", "set_hvac_mode", CLIMATE, hvac_mode="heat")
    await act(hass, "switch", "turn_on", SWITCH)
    assert (unit.power, unit.value, unit.zone) == (1, {1: 260, 2: 1}, 1)
    assert hass.states.get(SWITCH).state == "on"
    assert hass.states.get("binary_sensor.bathroom_zone_2_heating").state == "on"
    assert hass.states.get(CLIMATE).attributes["hvac_action"] == "heating"

    await act(hass, "climate", "set_temperature", CLIMATE, temperature=22.5)
    assert unit.value == {1: 225, 2: 1}
    await act(hass, "select", "select_option", MODE, option="schedule")
    assert unit.manual == {1: 1, 2: 0}
    await act(hass, "climate", "set_hvac_mode", CLIMATE, hvac_mode="auto")
    assert unit.manual == {1: 0, 2: 0} and hass.states.get(CLIMATE).state == "auto"

    await act(hass, "switch", "turn_off", SWITCH)
    await act(hass, "climate", "turn_off", CLIMATE)
    assert unit.power == 0 and unit.value[2] == 0
    assert hass.states.get(SWITCH).state == "off"

    text = str(await async_get_config_entry_diagnostics(hass, entry))
    assert "192.0.2.1" not in text and DEVICE.mac not in text and "device-1" not in text
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_panel_left_on_zone_2(hass, unit):
    unit.zone, unit.power = 2, 1
    await add(hass)
    assert hass.states.get(CLIMATE).attributes["temperature"] == 26
    await act(hass, "climate", "set_temperature", CLIMATE, temperature=20)
    assert unit.value == {1: 200, 2: 0} and unit.zone == 2
    assert hass.states.get(CLIMATE).attributes["temperature"] == 20


async def test_one_zone(hass, unit):
    unit.settings[12] = 1
    await add(hass)
    assert hass.states.get(CLIMATE) and not hass.states.get(SWITCH)
    assert not any(command[0] == protocol.ZONE for command in unit.commands)


async def test_refusal_and_silence(hass, unit):
    entry = await add(hass)
    unit.refuse = True
    with pytest.raises(HomeAssistantError):
        await act(hass, "climate", "turn_on", CLIMATE)
    unit.refuse, unit.silent = False, True
    with patch.object(protocol.asyncio, "timeout", lambda _, t=protocol.asyncio.timeout: t(0.2)):
        for expected in ("off", "off", "unavailable"):  # short dropouts are ridden out
            await entry.runtime_data.async_refresh()
            await hass.async_block_till_done()
            assert hass.states.get(CLIMATE).state == expected
    unit.silent = False
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(CLIMATE).state == "off"


@pytest.mark.parametrize(
    ("minutes", "keep", "corrected"), [(3, True, False), (60, True, True), (60, False, False)]
)
async def test_clock(hass, unit, minutes, keep, corrected):
    now = datetime(2026, 12, 27, 0, minutes % 60, tzinfo=dt_util.DEFAULT_TIME_ZONE)
    now = now.replace(hour=minutes // 60)
    unit.clock = [0, 59, 23, 26, 6, 12, 26]  # Saturday night, so the week wraps
    with patch.object(coordinator.dt_util, "now", return_value=now):
        await add(hass, keep_clock=keep)
    assert any(c[0] == protocol.CLOCK for c in unit.commands) is corrected


async def test_schedule(hass, unit):
    entry = await add(hass)
    device = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0].id

    async def call(service, response=False, **data):
        return await hass.services.async_call(
            "hi_thermostat",
            service,
            {"device_id": device, **data},
            blocking=True,
            return_response=response,
        )

    async def days(zone):
        return (await call("get_schedule", True, zone=zone))["days"]

    week = await days(2)
    assert week["mon"][0] == {"period": "wake", "time": "05:30", "on": True}
    assert week["sun"][1] == {"period": "leave", "time": "08:30", "on": False, "enabled": True}

    steps = [("06:00", True), ("07:00", False), ("18:00", True), ("20:00", False)]
    periods = [{"time": time, "on": on} for time, on in steps]
    weekdays = ["mon", "tue", "wed", "thu", "fri"]
    with pytest.raises(HomeAssistantError):  # 5+2: weekdays go together
        await call("set_schedule", zone=2, days=["mon"], periods=periods)
    await call("set_schedule", zone=2, days=weekdays, periods=periods)
    week = await days(2)
    assert [step["time"] for step in week["fri"]] == [time for time, _ in steps]
    assert week["sat"][0]["time"] == "05:30"
    assert (await days(1))["mon"][0]["temperature"] == 23
    assert unit.zone == 1

    await act(hass, "select", "select_option", LAYOUT, option="seven_day")
    skip = [dict(step) for step in periods]
    skip[1]["enabled"] = skip[2]["enabled"] = False
    await call("set_schedule", zone=2, days=["sun"], periods=skip)
    week = await days(2)
    assert [step.get("enabled") for step in week["sun"]] == [None, False, False, None]
    assert week["sat"][1]["enabled"]

    hot = [{"time": f"0{hour}:00", "temperature": 90} for hour in range(1, 5)]
    bad = ((2, periods[:3]), (2, periods[::-1]), (1, periods), (1, hot), (2, skip))
    for zone, wrong in bad:
        with pytest.raises(HomeAssistantError):
            await call("set_schedule", zone=zone, days=["mon"], periods=wrong)


async def test_schedule_needs_the_callers_permission(hass, unit):
    entry = await add(hass)
    device = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)[0].id
    weekend = {
        "days": ["sat", "sun"],
        "periods": [{"time": f"0{hour}:00", "temperature": 20} for hour in range(1, 5)],
    }

    async def call(service, group=None, response=False, **data):
        context = None
        if group:
            user = MockUser(groups=[await hass.auth.async_get_group(group)]).add_to_hass(hass)
            context = Context(user_id=user.id)
        return await hass.services.async_call(
            "hi_thermostat",
            service,
            {"device_id": device, **data},
            blocking=True,
            return_response=response,
            context=context,
        )

    with pytest.raises(Unauthorized):
        await call("set_schedule", GROUP_ID_READ_ONLY, **weekend)
    with pytest.raises(Unauthorized):  # a user who is gone
        await hass.services.async_call(
            "hi_thermostat",
            "set_schedule",
            {"device_id": device, **weekend},
            blocking=True,
            context=Context(user_id="nobody"),
        )
    assert (await call("get_schedule", GROUP_ID_READ_ONLY, True))["days"]
    for group in (None, GROUP_ID_USER, GROUP_ID_ADMIN):  # no user is an automation
        await call("set_schedule", group, **weekend)

    stranger = MockUser().add_to_hass(hass)  # no groups: may not even look
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "hi_thermostat",
            "get_schedule",
            {"device_id": device},
            blocking=True,
            return_response=True,
            context=Context(user_id=stranger.id),
        )


async def test_settings(hass, unit):
    await add(hass)
    limit, lowest = "number.bathroom_floor_temperature_limit", "number.bathroom_lowest_setting"
    assert hass.states.get(limit).state == "40.0"
    assert hass.states.get("select.bathroom_heats_by").state == "floor"
    assert hass.states.get("switch.bathroom_key_lock").state == "off"
    assert not hass.states.get("switch.bathroom_key_sound")  # not on this model

    await act(hass, "number", "set_value", limit, value=30)
    await act(hass, "number", "set_value", "number.bathroom_air_sensor_correction", value=-2)
    await act(hass, "number", "set_value", lowest, value=10)
    await act(hass, "switch", "turn_on", "switch.bathroom_key_lock")
    await act(hass, "select", "select_option", "select.bathroom_heats_by", option="air")
    assert unit.settings[:7].hex() == "000aec0001012c" and unit.settings[19] == 1
    assert hass.states.get(limit).state == "30.0"
    assert hass.states.get("number.bathroom_air_sensor_correction").state == "-2.0"
    assert hass.states.get(CLIMATE).attributes["min_temp"] == 10

    unit.commands.clear()
    await act(hass, "button", "press", "button.bathroom_set_clock")
    assert any(command[0] == protocol.CLOCK for command in unit.commands)


async def test_fahrenheit_is_refused(hass, unit):
    unit.settings[7] = 1
    entry = await add(hass)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_flows(hass, unit):
    assert integration.DOMAIN == "hi_thermostat"
    form = await hass.config_entries.flow.async_init(
        "hi_thermostat", context={"source": SOURCE_USER}
    )
    answers = {"name": "Bathroom", "host": "192.0.2.1"}
    with patch.object(config_flow, "identify", side_effect=protocol.ThermostatError):
        form = await hass.config_entries.flow.async_configure(form["flow_id"], answers)
    assert form["errors"] == {"base": "cannot_connect"}
    done = await hass.config_entries.flow.async_configure(form["flow_id"], answers)
    await hass.async_block_till_done()
    assert done["type"] is FlowResultType.CREATE_ENTRY
    entry = done["result"]
    assert entry.state is ConfigEntryState.LOADED

    flow = await hass.config_entries.flow.async_init(
        "hi_thermostat", context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    other = protocol.Device("device-2", DEVICE.mac, "1")
    with patch.object(config_flow, "identify", return_value=other):
        done = await hass.config_entries.flow.async_configure(
            flow["flow_id"], {"host": "192.0.2.9"}
        )
    assert done["reason"] == "different_thermostat"

    form = await hass.config_entries.options.async_init(entry.entry_id)
    await hass.config_entries.options.async_configure(form["flow_id"], {"keep_clock": False})
    await hass.async_block_till_done()
    assert entry.options == {"keep_clock": False} and entry.state is ConfigEntryState.LOADED
