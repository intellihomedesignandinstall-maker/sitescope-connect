"""Pairing: the installer enters the one-time code from SiteScope."""

from __future__ import annotations

from typing import Any
import uuid

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import __version__ as HA_VERSION

from . import api, const

SCHEMA = vol.Schema({vol.Required("code"): str})


class SiteScopeFlow(ConfigFlow, domain=const.DOMAIN):
    """Pair this Home Assistant with a job in SiteScope."""

    VERSION = 1

    async def _pair(self, code: str, install_id: str) -> tuple[dict[str, Any] | None, dict[str, str], dict[str, str]]:
        try:
            r = await api.call(self.hass, "pair", {"code": code, "install": install_id, "name": self.hass.config.location_name, "ha_version": HA_VERSION})
        except api.SiteScopeError as err:
            if err.status == "offline":
                return None, {"base": "cannot_connect"}, {"message": ""}
            if err.status == "bad_code":
                return None, {"base": "bad_code"}, {"message": ""}
            return None, {"base": "refused"}, {"message": err.message}
        if not isinstance(r.get("secret"), str):
            return None, {"base": "cannot_connect"}, {"message": ""}
        return r, {}, {}

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders = {"message": ""}
        if user_input is not None:
            # this Home Assistant's own install ID: random, made once, not tied to any network hardware
            install_id = str(uuid.uuid4())
            r, errors, placeholders = await self._pair(user_input["code"], install_id)
            if r:
                await self.async_set_unique_id(install_id)
                title = "SiteScope: " + (r.get("client") or "this house")
                return self.async_create_entry(
                    title=title,
                    data={const.CONF_INSTALL: install_id, const.CONF_SECRET: r["secret"], "company": r.get("company", ""), "client": r.get("client", ""), "job": r.get("job", "")},
                )
        return self.async_show_form(step_id="user", data_schema=SCHEMA, errors=errors, description_placeholders=placeholders)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pair again (after a revoke, a transfer, or a restored backup), keeping this install ID."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        placeholders = {"message": ""}
        if user_input is not None:
            r, errors, placeholders = await self._pair(user_input["code"], entry.data[const.CONF_INSTALL])
            if r:
                return self.async_update_reload_and_abort(
                    entry,
                    title="SiteScope: " + (r.get("client") or "this house"),
                    data={**entry.data, const.CONF_SECRET: r["secret"], "company": r.get("company", ""), "client": r.get("client", ""), "job": r.get("job", "")},
                )
        return self.async_show_form(step_id="reconfigure", data_schema=SCHEMA, errors=errors, description_placeholders=placeholders)
