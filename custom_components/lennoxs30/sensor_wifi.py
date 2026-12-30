"""Support for Lennoxs30 WiFi RSSI sensor."""

import logging
from typing import Any

from lennoxs30api import lennox_system

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory

from . import Manager
from .base_entity import S30BaseEntityMixin
from .const import LENNOX_DOMAIN, UNIQUE_ID_SUFFIX_WIFI_RSSI

_LOGGER = logging.getLogger(__name__)


class WifiRSSISensor(S30BaseEntityMixin, SensorEntity):
    """WiFi RSSI diagnostic sensor."""

    _attr_name = "WiFi RSSI"
    _attr_native_unit_of_measurement = SIGNAL_STRENGTH_DECIBELS_MILLIWATT
    _attr_device_class = SensorDeviceClass.SIGNAL_STRENGTH
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hass: HomeAssistant, manager: Manager, system: lennox_system) -> None:
        """Initialize the WiFi RSSI sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._attr_unique_id = (system.unique_id + UNIQUE_ID_SUFFIX_WIFI_RSSI).replace("-", "")
        self._attr_device_info = {
            "identifiers": {(LENNOX_DOMAIN, system.unique_id)},
        }

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass WifiRSSISensor entity [%s]", self.log_name)
        self._system.registerOnUpdateCallback(
            self.update_callback,
            [
                "wifi_rssi",
                "wifi_macAddr",
                "wifi_ssid",
                "wifi_ip",
                "wifi_router",
                "wifi_dns",
                "wifi_dns2",
                "wifi_subnetMask",
                "wifi_bitRate",
            ],
        )
        await super().async_added_to_hass()

    def update_callback(self) -> None:
        """Handle a data change from the system."""
        _LOGGER.debug("update_callback WifiRSSISensor entity [%s]", self.log_name)
        self.schedule_update_ha_state()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        attrs: dict[str, Any] = {}
        attrs["macAddr"] = self._system.wifi_macAddr
        attrs["ssid"] = self._system.wifi_ssid
        attrs["ip"] = self._system.wifi_ip
        attrs["router"] = self._system.wifi_router
        attrs["dns"] = self._system.wifi_dns
        attrs["dns2"] = self._system.wifi_dns2
        attrs["subnetMask"] = self._system.wifi_subnetMask
        attrs["bitRate"] = self._system.wifi_bitRate
        return attrs

    @property
    def native_value(self) -> int | None:
        """Return the WiFi RSSI value."""
        return self._system.wifi_rssi
