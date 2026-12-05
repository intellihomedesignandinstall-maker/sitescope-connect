"""The job's Home Assistant setup as an update: SiteScope publishes, the installer (or homeowner) presses Install."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from homeassistant.components import persistent_notification
from homeassistant.components.update import UpdateEntity, UpdateEntityFeature
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import Coordinator, api, const
from .rooms import apply_rooms, describe, retarget

# the only files a build may write, and where
ALLOWED = {"packages/sitescope.yaml": const.PACKAGE_FILE, "README.txt": f"{const.DOCS_DIR}/README.txt", "sitescope-home.json": f"{const.DOCS_DIR}/sitescope-home.json"}


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    add([SetupUpdate(entry.runtime_data)])


def write_files(config_dir: str, files: dict[str, str]) -> bool:
    """Write the build. The package is checked as YAML first; the old files are kept in sitescope/previous/.
    Returns whether configuration.yaml already loads packages."""
    root = Path(config_dir)
    pkg = files.get("packages/sitescope.yaml", "")
    try:
        parsed = yaml.safe_load(pkg) if pkg else {}
    except yaml.YAMLError as err:
        raise HomeAssistantError(f"The configuration package isn't valid YAML: {err}") from err
    if parsed is not None and not isinstance(parsed, dict):
        raise HomeAssistantError("The configuration package isn't a Home Assistant package.")
    prev = root / const.DOCS_DIR / "previous"
    for src, rel in ALLOWED.items():
        if src not in files:
            continue
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            prev.mkdir(parents=True, exist_ok=True)
            (prev / dest.name).write_bytes(dest.read_bytes())
        tmp = dest.with_suffix(dest.suffix + ".new")
        tmp.write_text(files[src], encoding="utf-8")
        tmp.replace(dest)
    conf = root / "configuration.yaml"
    return conf.exists() and "packages" in conf.read_text(encoding="utf-8", errors="ignore")


class SetupUpdate(CoordinatorEntity[Coordinator], UpdateEntity):
    """Installed version vs the newest version SiteScope has published for this job."""

    _attr_has_entity_name = True
    _attr_name = "Home Assistant setup"
    _attr_supported_features = UpdateEntityFeature.INSTALL | UpdateEntityFeature.RELEASE_NOTES

    def __init__(self, coord: Coordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.install_id}_setup"
        self._attr_title = "SiteScope setup"

    @property
    def installed_version(self) -> str:
        return str(self.coordinator.installed)

    @property
    def latest_version(self) -> str:
        p = self.coordinator.state.pending
        return str(max(self.coordinator.installed, int(p["version"]) if p else 0))

    @property
    def release_summary(self) -> str | None:
        p = self.coordinator.state.pending
        if not p or int(p["version"]) <= self.coordinator.installed:
            return None
        return f"Published in SiteScope {str(p.get('made_at', ''))[:10]}. Adds the job's floors and rooms that are missing, and installs the configuration package (Good night, Away, Welcome home, outside lights)."

    async def async_release_notes(self) -> str | None:
        p = self.coordinator.state.pending
        return p["files"].get("README.txt") if p else None

    async def async_install(self, version: str | None, backup: bool, **kwargs: Any) -> None:
        c = self.coordinator
        p = c.state.pending
        if not p or int(p["version"]) <= c.installed:
            raise HomeAssistantError("Nothing new to install.")
        # checked again right before writing anything
        if not api.verify(c.install_id, str(p.get("job", "")), p):
            raise HomeAssistantError("This update isn't signed by SiteScope for this house. Not installed.")
        # the job's floors and rooms first, so the scripts have rooms to reach (only adds; nothing renamed or removed)
        done = apply_rooms(self.hass, p["files"].get("sitescope-home.json", ""))
        files = dict(p["files"])
        if done["mismatch"] and "packages/sitescope.yaml" in files:
            files["packages/sitescope.yaml"] = retarget(files["packages/sitescope.yaml"], done["mismatch"])
        has_packages = await self.hass.async_add_executor_job(write_files, self.hass.config.config_dir, files)
        message = describe(done)
        if has_packages:
            for domain in ("script", "automation"):
                if self.hass.services.has_service(domain, "reload"):
                    await self.hass.services.async_call(domain, "reload", blocking=True)
        else:
            message = (
                "SiteScope put its setup in /config/packages/sitescope.yaml. To load it, add this to configuration.yaml once, then restart:\n\n"
                "```yaml\nhomeassistant:\n  packages: !include_dir_named packages\n```\n\n" + message
            )
        persistent_notification.async_create(
            self.hass, message, title=f"SiteScope setup version {int(p['version'])} installed", notification_id=f"{const.DOMAIN}_installed"
        )
        version_now = int(p["version"])
        self.hass.config_entries.async_update_entry(c.entry, data={**c.entry.data, const.CONF_INSTALLED: version_now})
        c.state.pending = None
        await c.store.async_remove()
        try:
            await api.call(self.hass, "installed", {"install": c.install_id, "version": version_now}, c.entry.data[const.CONF_SECRET])
        except api.SiteScopeError:
            pass  # only for SiteScope's list; the install itself is done
        self.async_write_ha_state()

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()
