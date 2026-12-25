"""Add a thermostat by its address. No account is needed."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.core import callback

from .const import CONF_KEEP_CLOCK, DOMAIN
from .protocol import Device, Settings, ThermostatError, connect, identify


async def _check(host: str) -> tuple[Device, Settings]:
    device = await identify(host)
    async with connect(host) as session:
        return device, await session.settings()


class HiThermostatConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add or re-address a thermostat."""

    async def _try(self, host: str, errors: dict[str, str]) -> Device | None:
        try:
            device, settings = await _check(host)
        except ThermostatError:
            errors["base"] = "cannot_connect"
            return None
        if settings.fahrenheit:
            errors["base"] = "fahrenheit"
            return None
        await self.async_set_unique_id(device.device_id)
        return device

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a name and address."""
        errors: dict[str, str] = {}
        if user_input and (
            device := await self._try(host := user_input[CONF_HOST].strip(), errors)
        ):
            self._abort_if_unique_id_configured(updates={CONF_HOST: host})
            return self.async_create_entry(
                title=user_input[CONF_NAME],
                data={CONF_HOST: host, "mac": device.mac, "firmware": device.firmware},
            )
        schema = vol.Schema({vol.Required(CONF_NAME): str, vol.Required(CONF_HOST): str})
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address of the same thermostat."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input and await self._try(host := user_input[CONF_HOST].strip(), errors):
            self._abort_if_unique_id_mismatch(reason="different_thermostat")
            return self.async_update_reload_and_abort(entry, data_updates={CONF_HOST: host})
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_HOST): str}), user_input or entry.data
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options."""
        return OptionsFlow()


class OptionsFlow(OptionsFlowWithReload):
    """Whether to keep the clock right."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the options."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        keep = self.config_entry.options.get(CONF_KEEP_CLOCK, True)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema({vol.Required(CONF_KEEP_CLOCK, default=keep): bool}),
        )
