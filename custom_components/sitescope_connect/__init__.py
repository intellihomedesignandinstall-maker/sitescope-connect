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
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform, __version__ as HA_VERSION
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers.storage import Store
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
                self.hass, "update", {"install": self.install_id, "have": have, "ha_version": HA_VERSION},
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

    if not hass.services.has_service(const.DOMAIN, "check_now"):
        hass.services.async_register(const.DOMAIN, "check_now", check_now)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Stop checking. The installed files stay."""
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        hass.services.async_remove(const.DOMAIN, "check_now")
    return ok
