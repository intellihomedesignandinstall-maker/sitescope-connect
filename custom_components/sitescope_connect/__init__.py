"""SiteScope Connect.

Keeps this house's Home Assistant setup in step with the job in SiteScope. Every 6 hours (or on "Check now") it asks
SiteScope for a newer published version. A new version shows as an update; installing it writes the configuration
package to /config/packages/sitescope.yaml (and the room list and README to /config/sitescope/), then reloads scripts
and automations.

What's installed is ordinary Home Assistant configuration on this box. If SiteScope can't be reached, the internet is
out, or the license is revoked or lapsed, nothing is removed or turned off: only new updates stop. Removing this
integration also leaves the files in place.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging
import re
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform, __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.storage import Store
import voluptuous as vol
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from . import api, const

_LOGGER = logging.getLogger(__name__)
PLATFORMS = [Platform.SENSOR, Platform.UPDATE]


@dataclass
class State:
    """What the last check found."""

    status: str = "unknown"          # active, revoked, lapsed, unpaired, offline
    message: str = ""
    company: str = ""
    latest: int = 0                  # newest version SiteScope has published for this job
    pending: dict[str, Any] | None = None  # a verified build waiting to be installed
    checked: datetime | None = None
    rejected: int = 0                # builds that failed the signature check
    extra: dict[str, Any] = field(default_factory=dict)


def remote_url(hass: HomeAssistant) -> str:
    """This house's address from outside: its Nabu Casa remote address, else its own external https address, else "".

    Sent with each check so the installer's SiteScope can open this Home Assistant ("Connect") without anyone typing
    the address. Only the address: never a token or password.
    """
    try:
        return get_url(hass, allow_internal=False, allow_ip=False, require_ssl=True, require_standard_port=True, prefer_cloud=True)
    except NoURLAvailableError:
        return ""


class Coordinator(DataUpdateCoordinator[State]):
    """Asks SiteScope for updates. Never raises: a failed check is a state, not an outage."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(hass, _LOGGER, name=const.DOMAIN, update_interval=const.CHECK_EVERY, config_entry=entry)
        self.entry = entry
        self.store: Store[dict[str, Any]] = Store(hass, 1, f"{const.DOMAIN}.pending")
        self.state = State()

    @property
    def install_id(self) -> str:
        return self.entry.data[const.CONF_INSTALL]

    @property
    def installed(self) -> int:
        return int(self.entry.data.get(const.CONF_INSTALLED) or 0)

    async def load(self) -> None:
        saved = await self.store.async_load()
        if saved and int(saved.get("version", 0)) > self.installed and api.verify(self.install_id, saved.get("job", ""), saved):
            self.state.pending = saved
            self.state.latest = int(saved["version"])

    async def _async_update_data(self) -> State:
        s = self.state
        s.checked = dt_util.utcnow()
        have = max(self.installed, int(s.pending["version"]) if s.pending else 0)
        try:
            r = await api.call(
                self.hass, "update", {"install": self.install_id, "have": have, "ha_version": HA_VERSION, "remote_url": remote_url(self.hass)},
                self.entry.data[const.CONF_SECRET],
            )
        except api.SiteScopeError as err:
            s.status, s.message = err.status, err.message
            return s
        # the next secret: saved before anything else, so a restart never loses it
        if isinstance(r.get("secret"), str):
            self.hass.config_entries.async_update_entry(self.entry, data={**self.entry.data, const.CONF_SECRET: r["secret"]})
        s.status, s.message = "active", ""
        s.company = str(r.get("company") or s.company)
        s.latest = max(int(r.get("version") or 0), self.installed)
        build = r.get("build")
        if isinstance(build, dict):
            if api.verify(self.install_id, str(build.get("job", "")), build):
                s.pending = build
                await self.store.async_save(build)
            else:
                s.rejected += 1
                _LOGGER.warning("SiteScope sent version %s with a bad signature; not installing it", build.get("version"))
        return s


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Start checking for updates. Doesn't wait on SiteScope: the house starts the same with or without it."""
    coord = Coordinator(hass, entry)
    await coord.load()
    coord.async_set_updated_data(coord.state)
    entry.runtime_data = coord
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_create_background_task(hass, coord.async_refresh(), "sitescope_connect first check")

    async def check_now(call: ServiceCall) -> None:
        await coord.async_refresh()

    # IntelliHome alerts: the IntelliHome app registers each phone here; alerts go through SiteScope to Apple, so
    # they arrive as IntelliHome (name and icon), and only while this house's SiteScope license is active.
    def devices() -> dict[str, str]:
        return dict(entry.options.get("devices", {}))

    async def register_device(call: ServiceCall) -> None:
        token = str(call.data["token"]).strip().lower()
        if not re.fullmatch(r"[0-9a-f]{64,200}", token):
            raise HomeAssistantError("That isn't an iPhone push address.")
        hass.config_entries.async_update_entry(entry, options={**entry.options, "devices": {**devices(), token: str(call.data.get("name") or "iPhone")[:60]}})

    async def forget_device(call: ServiceCall) -> None:
        d = devices(); d.pop(str(call.data["token"]).strip().lower(), None)
        hass.config_entries.async_update_entry(entry, options={**entry.options, "devices": d})

    async def notify(call: ServiceCall) -> ServiceResponse:
        d = devices()
        if not d:
            raise HomeAssistantError("No phones have the IntelliHome app set up for alerts yet.")
        body = {"install": coord.install_id, "tokens": list(d), "title": call.data.get("title") or "IntelliHome",
                "body": call.data["message"], "url": call.data.get("url") or "", "category": call.data.get("category") or "",
                "urgent": call.data.get("urgent", True)}
        try:
            r = await api.call(hass, "push", body, entry.data[const.CONF_SECRET])
        except api.SiteScopeError as err:
            if err.status != "unpaired":
                raise HomeAssistantError(err.message) from err
            # an update check changed the secret at the same moment: once more with the new one
            r = await api.call(hass, "push", body, entry.data[const.CONF_SECRET])
        gone = [t for t in r.get("gone", []) if t in d]
        if gone:
            hass.config_entries.async_update_entry(entry, options={**entry.options, "devices": {t: n for t, n in d.items() if t not in gone}})
        return {"sent": int(r.get("sent", 0)), "forgotten": len(gone)}

    if not hass.services.has_service(const.DOMAIN, "check_now"):
        hass.services.async_register(const.DOMAIN, "check_now", check_now)
        hass.services.async_register(const.DOMAIN, "register_device", register_device, schema=vol.Schema({vol.Required("token"): str, vol.Optional("name"): str}))
        hass.services.async_register(const.DOMAIN, "forget_device", forget_device, schema=vol.Schema({vol.Required("token"): str}))
        hass.services.async_register(
            const.DOMAIN, "notify", notify,
            schema=vol.Schema({vol.Required("message"): str, vol.Optional("title"): str, vol.Optional("url"): str, vol.Optional("category"): str, vol.Optional("urgent"): bool}),
            supports_response=SupportsResponse.OPTIONAL,
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop checking. The installed files stay."""
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        for name in ("check_now", "register_device", "forget_device", "notify"):
            hass.services.async_remove(const.DOMAIN, name)
    return ok
