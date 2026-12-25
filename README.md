# Hi Thermostat for Home Assistant

Local control of Wi-Fi floor heating thermostats that use the **Hi Thermostat**
phone app. No account or cloud: Home Assistant talks to them on your own network.
The phone app and the wall panel keep working.

Unofficial. Needs Home Assistant 2026.12 or newer.

## What you get

| | |
|---|---|
| Thermostat | Off, manual (heat) or schedule (auto), and zone 1's temperature |
| Zone 2 switch and mode | On two-zone models: a plain on/off output, such as a towel rail |
| Heating sensors | Whether each zone's output is on now |
| Floor temperature | As the thermostat reports it |
| Get / Set schedule | Actions that read and change the weekly schedule of either zone |

- **Both zones share one power switch.** Turning the thermostat on for zone 2 can
  also start zone 1. Turning zone 2 on is refused while the power is off, so the
  floor never heats by surprise.
- **Clock.** The phone app sets the thermostat's clock to the phone's time zone,
  which shifts schedules while you travel. The integration puts it back. You can
  turn that off in the options.
- The thermostat only reports the zone on its wall panel. A change to the other
  zone made in the app or on the panel shows up when that zone is next displayed.

## Install

1. In HACS, add this repository as a custom repository (type: integration) and
   install it, or copy `custom_components/hi_thermostat` into your `custom_components`.
2. Restart Home Assistant.
3. Give the thermostat a fixed address in your router.
4. Settings → Devices & services → Add integration → **Hi Thermostat**.

## Limits

- Celsius only.
- Safety limits are the thermostat's own. This does not replace its floor probe
  or an electrician's checks.
- Tested on one-zone (type 1) and two-zone (type 5) units, firmware 04020037.

## Development

```bash
pip install -r requirements-test.txt
ruff check . && pytest
pip install homeassistant==2026.12.3 && python tests/run_core.py
```

## Credits

The local connection and first commands were worked out by
[ha-gizwits-thermostat](https://github.com/pradeepvemulakonda/ha-gizwits-thermostat) (MIT).
