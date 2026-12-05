"""SiteScope license status for this house."""

from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import Coordinator

STATES = ["unknown", "active", "revoked", "lapsed", "unpaired", "offline", "refused"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, add: AddEntitiesCallback) -> None:
    add([LicenseSensor(entry.runtime_data)])


class LicenseSensor(CoordinatorEntity[Coordinator], SensorEntity):
    """active: updates come in. Anything else: updates are paused; what's installed keeps working."""

    _attr_has_entity_name = True
    _attr_name = "SiteScope license"
    _attr_icon = "mdi:license"
    _attr_device_class = SensorDeviceClass.ENUM
    _attr_options = STATES

    def __init__(self, coord: Coordinator) -> None:
        super().__init__(coord)
        self._attr_unique_id = f"{coord.install_id}_license"

    @property
    def native_value(self) -> str:
        s = self.coordinator.state.status
        return s if s in STATES else "refused"

    @property
    def extra_state_attributes(self) -> dict:
        st, data = self.coordinator.state, self.coordinator.entry.data
        return {
            "message": st.message or ("Updates are on." if st.status == "active" else ""),
            "company": st.company or data.get("company", ""),
            "client": data.get("client", ""),
            "install_id": self.coordinator.install_id,
            "installed_version": self.coordinator.installed,
            "latest_version": st.latest,
            "last_check": st.checked.isoformat() if st.checked else None,
        }

    @callback
    def _handle_coordinator_update(self) -> None:
        self.async_write_ha_state()
