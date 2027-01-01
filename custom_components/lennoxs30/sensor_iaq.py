"""Support for Lennoxs30 outdoor temperature sensor."""

import logging

from lennoxs30api import LennoxBle, lennox_system

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.typing import StateType

from . import Manager
from .base_entity import S30BaseEntityMixin
from .const import LENNOX_DOMAIN, UNIQUE_ID_SUFFIX_BLE
from .device import helper_create_ble_device_id
from .helpers import helper_create_system_unique_id

_LOGGER = logging.getLogger(__name__)


class S40IAQSensor(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S40 BLE Sensors."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
        ble_device: LennoxBle,
        sensor_dict: dict,
    ) -> None:
        """Initialize the IAQ sensor."""
        super().__init__(manager, system)
        self._hass: HomeAssistant = hass
        self._ble_device = ble_device
        self._attr_name = sensor_dict["name"]
        self._attr_translation_key = sensor_dict.get("translation_key")
        self._sensor_dict: dict = sensor_dict
        self._system_attr: str = sensor_dict["input"]
        self._status_attr: str | None = sensor_dict.get("status")
        self._attr_native_unit_of_measurement = sensor_dict.get("uom")
        self._attr_state_class = sensor_dict.get("state_class")
        self._attr_device_class = sensor_dict.get("device_class")
        self._attr_entity_category = sensor_dict.get("entity_category")
        self._precision: int = sensor_dict.get("precision", 1)
        self._attr_unique_id = helper_create_system_unique_id(
            system,
            f"{UNIQUE_ID_SUFFIX_BLE}_{ble_device.ble_id}_{self._system_attr}",
        )
        self._attr_device_info = {
            "identifiers": {(LENNOX_DOMAIN, helper_create_ble_device_id(system, ble_device))},
        }

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S40IAQSensor entity [%s]", self.log_name)
        attribs = []
        attribs.append(self._system_attr)
        if self._status_attr is not None:
            attribs.append(self._status_attr)

        self._system.registerOnUpdateCallback(self.sensor_value_update, attribs)
        await super().async_added_to_hass()

    def sensor_value_update(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("sensor_value_update S40IAQSensor entity [%s]", self.log_name)
        self.schedule_update_ha_state()

    @property
    def native_value(self) -> StateType:
        """Return the sensor value, rounded to the configured precision."""
        value = getattr(self._system, self._system_attr)
        if self._attr_state_class is None:
            return value
        try:
            return round(float(value), self._precision)
        except (TypeError, ValueError) as e:
            _LOGGER.warning(
                "native_value entity [%s] sensor value [%s] exception: [%s]",
                self.log_name,
                value,
                e,
            )
        return None

    @property
    def available(self) -> bool:
        """Return entity availability."""
        if self._status_attr is not None and getattr(self._system, self._status_attr) is not True:
            return False
        return super().available
