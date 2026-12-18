"""Set up Flightwall: nothing to ask but an optional FlightAware key; the home position comes from Home Assistant."""
from __future__ import annotations

import secrets
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import callback
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .const import CONF_AEROAPI_KEY, CONF_NEW_LINK, CONF_TOKEN, DOMAIN

_KEY = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _schema(default: str = "", options: bool = False) -> vol.Schema:
    fields = {vol.Optional(CONF_AEROAPI_KEY, description={"suggested_value": default}): _KEY}
    if options:
        fields[vol.Optional(CONF_NEW_LINK, default=False)] = bool
    return vol.Schema(fields)


class FlightwallConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        lat, lon = self.hass.config.latitude, self.hass.config.longitude
        if lat is None or lon is None or (abs(lat) < 1e-6 and abs(lon) < 1e-6):
            return self.async_abort(reason="no_home")
        if user_input is not None:
            return self.async_create_entry(
                title="Flightwall",
                data={CONF_TOKEN: secrets.token_urlsafe(16)},
                options={CONF_AEROAPI_KEY: (user_input.get(CONF_AEROAPI_KEY) or "").strip()},
            )
        return self.async_show_form(step_id="user", data_schema=_schema())

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return FlightwallOptionsFlow()


class FlightwallOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            if user_input.get(CONF_NEW_LINK):      # the old page address stops working; cards ask for the new one
                self.hass.config_entries.async_update_entry(
                    self.config_entry, data={**self.config_entry.data, CONF_TOKEN: secrets.token_urlsafe(16)}
                )
            return self.async_create_entry(data={CONF_AEROAPI_KEY: (user_input.get(CONF_AEROAPI_KEY) or "").strip()})
        return self.async_show_form(
            step_id="init", data_schema=_schema(self.config_entry.options.get(CONF_AEROAPI_KEY, ""), options=True)
        )
