"""Support for Lennox S40 BLE sensors."""

import logging

from lennoxs30api import LENNOX_BLE_COMMSTATUS_AVAILABLE, LENNOX_BLE_STATUS_INPUT_AVAILABLE, LennoxBle, lennox_system
from lennoxs30api.lennox_ble import LennoxBleInput

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant

from . import DOMAIN, Manager
from .base_entity import S30BaseEntityMixin
from .const import UNIQUE_ID_SUFFIX_BLE
from .device import helper_create_ble_device_id
from .helpers import helper_create_system_unique_id, lennox_uom_to_ha_uom

_LOGGER = logging.getLogger(__name__)


class S40BleSensor(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S40 BLE Sensors."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
        ble_device: LennoxBle,
        sensor_value: LennoxBleInput,
        status_value: LennoxBleInput,
        sensor_dict: dict,
    ) -> None:
        """Initialize the BLE sensor."""
        super().__init__(manager, system)
        self._hass: HomeAssistant = hass
        self._attr_name = sensor_dict["name"]
        self._ble_device: LennoxBle = ble_device
        self._sensor_dict: dict = sensor_dict
        self._sensor_value: LennoxBleInput = sensor_value
        self._status_value: LennoxBleInput = status_value
        self._attr_native_unit_of_measurement = sensor_dict.get("uom", lennox_uom_to_ha_uom(sensor_value.unit))
        self._attr_state_class = sensor_dict.get("state_class")
        self._attr_device_class = sensor_dict.get("device_class")
        self._attr_entity_category = sensor_dict.get("entity_category")
        self._attr_unique_id = helper_create_system_unique_id(
            system,
            f"{UNIQUE_ID_SUFFIX_BLE}_{ble_device.ble_id}_{sensor_value.input_id}",
        )
        self._attr_device_info = {
            "identifiers": {(DOMAIN, helper_create_ble_device_id(system, ble_device))},
        }

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S40BleSensor entity [%s]", self.log_name)
        self._ble_device.register_on_update_callback(self.commstatus_update, ["commStatus"])
        self._sensor_value.register_on_update_callback(self.sensor_value_update)
        if self._status_value is not None:
            self._status_value.register_on_update_callback(self.status_value_update)

        await super().async_added_to_hass()

    def commstatus_update(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("commstatus_update S40BleSensor entity [%s]", self.log_name)
        self.schedule_update_ha_state()

    def sensor_value_update(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("sensor_value_update S40BleSensor entity [%s]", self.log_name)
        self.schedule_update_ha_state()

    def status_value_update(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("status_value_update S40BleSensor entity [%s]", self.log_name)
        self.schedule_update_ha_state()

    @property
    def native_value(self) -> float | None:
        """Return the sensor value as a rounded float."""
        try:
            return round(float(self._sensor_value.value), 1)
        except (ValueError, TypeError) as e:
            _LOGGER.warning(
                "native_value entity [%s] sensor value [%s] exception: [%s]",
                self.log_name,
                self._sensor_value.value,
                e,
            )
        return None

    @property
    def available(self) -> bool:
        """Return entity availability."""
        if self._ble_device.commStatus != LENNOX_BLE_COMMSTATUS_AVAILABLE:
            return False
        if self._status_value is not None and self._status_value.value != LENNOX_BLE_STATUS_INPUT_AVAILABLE:
            return False
        return super().available
