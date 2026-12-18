"""Support for Lennoxs30 outdoor temperature sensor."""

# pylint: disable=global-statement
# pylint: disable=broad-except
# pylint: disable=unused-argument
# pylint: disable=line-too-long
# pylint: disable=invalid-name
import logging
from typing import Any, ClassVar

from lennoxs30api import (
    LENNOX_BAD_STATUS,
    LENNOX_STATUS_NOT_EXIST,
    lennox_equipment,
    lennox_equipment_diagnostic,
    lennox_system,
    lennox_zone,
)
from lennoxs30api.lennox_ble import LennoxBle

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import Manager
from .base_entity import S30BaseEntityMixin
from .ble_device_21p02 import lennox_21p02_sensors, lennox_iaq_sensors
from .ble_device_22v25 import lennox_22v25_sensors
from .ble_device_22v26 import lennox_22v26_sensors
from .const import (
    MANAGER,
    SIGNAL_BLE_DEVICES_UPDATED,
    UNIQUE_ID_SUFFIX_ACTIVE_ALERTS_SENSOR,
    UNIQUE_ID_SUFFIX_ALERT_SENSOR,
    UNIQUE_ID_SUFFIX_DIAG_SENSOR,
    UNIQUE_ID_SUFFIX_ZONE_DEMAND,
    UNIQUE_ID_SUFFIX_ZONE_HUMIDITY_OPERATION,
)
from .helpers import helper_ble_device_ready, helper_create_system_unique_id, helper_get_equipment_device_info, lennox_uom_to_ha_uom
from .sensor_ble import S40BleSensor
from .sensor_iaq import S40IAQSensor
from .sensor_reminder import S30ReminderSensor
from .sensor_wifi import WifiRSSISensor
from .sensor_wt_env import WTEnvSensor, lennox_wt_env_sensors, lennox_wt_env_sensors_metric, lennox_wt_env_sensors_us

_LOGGER = logging.getLogger(__name__)

DOMAIN = "lennoxs30"


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback) -> None:
    """Set up the home assistant entities."""
    sensor_list = []
    created_ble_devices: set[tuple[str, int]] = set()
    manager: Manager = hass.data[DOMAIN][entry.unique_id][MANAGER]
    for system in manager.api.system_list:
        sensor_list.extend(_create_system_sensors(hass, manager, system, created_ble_devices))

    @callback
    def async_add_ble_sensors(system: lennox_system) -> None:
        """Add sensors for BLE devices discovered after setup."""
        new_sensors = _create_new_ble_sensors(hass, manager, system, created_ble_devices)
        if len(new_sensors) != 0:
            _LOGGER.debug("sensor:async_add_ble_sensors system [%s] adding [%d] sensors", system.sysId, len(new_sensors))
            async_add_entities(new_sensors, update_before_add=True)

    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_BLE_DEVICES_UPDATED.format(entry.entry_id), async_add_ble_sensors))

    if len(sensor_list) != 0:
        async_add_entities(sensor_list, update_before_add=True)


def _create_system_sensors(hass: HomeAssistant, manager: Manager, system: lennox_system, created_ble_devices: set[tuple[str, int]]) -> list:
    """Create all sensors for a system."""
    sensor_list = []
    if system.outdoorTemperatureStatus != LENNOX_STATUS_NOT_EXIST:
        _LOGGER.debug("Create S30OutdoorTempSensor system [%s]", system.sysId)
        sensor_list.append(S30OutdoorTempSensor(hass, manager, system))

    if manager.create_inverter_power:
        sensor_list.extend(_create_inverter_power_sensors(hass, manager, system))

    if manager.create_diagnostic_sensors:
        sensor_list.extend(_create_diagnostic_sensors(hass, manager, system))

    if system.is_s40:
        sensor_list.extend(_create_wt_env_sensors(hass, manager, system))

    sensor_list.extend(_create_zone_sensors(hass, manager, system))

    sensor_list.append(S30AlertSensor(hass, manager, system))
    sensor_list.append(S30ActiveAlertsList(hass, manager, system))

    sensor_list.extend(_create_new_ble_sensors(hass, manager, system, created_ble_devices))

    if manager.api.isLANConnection:
        sensor_list.append(WifiRSSISensor(hass, manager, system))

    sensor_list.extend(_create_reminder_sensors(hass, manager, system))
    return sensor_list


def _create_inverter_power_sensors(hass: HomeAssistant, manager: Manager, system: lennox_system) -> list:
    """Create the power inverter sensor for a system."""
    _LOGGER.debug("Create S30InverterPowerSensor system [%s]", system.sysId)
    if system.diagLevel != 2:
        _LOGGER.warning("Power Inverter Sensor requires S30 to be in diagLevel 2, currently in [%s]", system.diagLevel)
    if system.internetStatus or system.relayServerConnected:
        _LOGGER.warning(
            "To prevent S30 instability - Power Inverter Sensor requires S30 to be isolated from internet - "
            "internetStatus [%s] relayServerConnected [%s] - https://github.com/PeteRager/lennoxs30/blob/master/docs/diagnostics.md",
            system.internetStatus,
            system.relayServerConnected,
        )
    return [S30InverterPowerSensor(hass, manager, system)]


def _create_diagnostic_sensors(hass: HomeAssistant, manager: Manager, system: lennox_system) -> list:
    """Create the diagnostic sensors for a system."""
    sensor_list = []
    _LOGGER.debug("Create Diagnostic Sensors system [%s]", system.sysId)
    if system.diagLevel != 2:
        _LOGGER.warning("Diagnostics requires S30 to be in diagLevel 2, currently in [%s]", system.diagLevel)
    if system.internetStatus or system.relayServerConnected:
        _LOGGER.warning(
            "To prevent S30 instability - diagnostics requires S30 to be isolated from internet - "
            "internetStatus [%s] relayServerConnected [%s] - https://github.com/PeteRager/lennoxs30/blob/master/docs/diagnostics.md",
            system.internetStatus,
            system.relayServerConnected,
        )

    for eq in system.equipment.values():
        equip: lennox_equipment = eq
        if equip.equipment_id != 0:
            for diagnostic in equip.diagnostics.values():
                if diagnostic.valid:
                    _LOGGER.debug(
                        "Create Diagsensor system [%s] eid [%s] did [%s] name [%s]",
                        system.sysId,
                        equip.equipment_id,
                        diagnostic.diagnostic_id,
                        diagnostic.name,
                    )
                    sensor_list.append(S30DiagSensor(hass, manager, system, equip, diagnostic))
    return sensor_list


def _create_wt_env_sensors(hass: HomeAssistant, manager: Manager, system: lennox_system) -> list:
    """Create the wall thermostat environment sensors for an S40 system."""
    unit_sensors = lennox_wt_env_sensors_metric if manager.is_metric else lennox_wt_env_sensors_us
    return [WTEnvSensor(hass, manager, system, env) for env in [*lennox_wt_env_sensors, *unit_sensors]]


def _create_zone_sensors(hass: HomeAssistant, manager: Manager, system: lennox_system) -> list:
    """Create the temperature, humidity, operation and demand sensors for each active zone."""
    sensor_list = []
    for zone in system.zone_list:
        if not zone.is_zone_active():
            continue
        if manager.create_sensors:
            _LOGGER.debug("Create S30TempSensor sensor system [%s] zone [%s]", system.sysId, zone.id)
            sensor_list.append(S30TempSensor(hass, manager, system, zone))
            _LOGGER.debug("Create S30HumSensor sensor system [%s] zone [%s]", system.sysId, zone.id)
            sensor_list.append(S30HumiditySensor(hass, manager, system, zone))
        if zone.humidificationOption or zone.dehumidificationOption:
            sensor_list.append(S30ZoneHumidityOperationSensor(hass, manager, system, zone))
        sensor_list.append(S30ZoneDemandSensor(hass, manager, system, zone))
    return sensor_list


def _create_reminder_sensors(hass: HomeAssistant, manager: Manager, system: lennox_system) -> list:
    """Create a reminder sensor for each valid reminder slot of a system."""
    sensor_list = []
    for reminder in system.reminders.values():
        # Slots the thermostat marks invalid (e.g. ventilation reminders without a ventilator) are skipped
        if reminder.kind is not None and reminder.is_valid is not False:
            _LOGGER.debug("Create S30ReminderSensor system [%s] kind [%s]", system.sysId, reminder.kind)
            sensor_list.append(S30ReminderSensor(hass, manager, system, reminder))
    return sensor_list


def _create_new_ble_sensors(
    hass: HomeAssistant, manager: Manager, system: lennox_system, created_ble_devices: set[tuple[str, int]]
) -> list:
    """Create sensors for ready BLE devices that do not have sensors yet."""
    sensor_list = []
    for ble_device in system.ble_devices.values():
        key = (system.sysId, ble_device.ble_id)
        if key in created_ble_devices or not helper_ble_device_ready(ble_device):
            continue
        created_ble_devices.add(key)
        sensor_list.extend(_create_ble_sensors(hass, manager, system, ble_device))
    return sensor_list


def _create_ble_sensors(hass: HomeAssistant, manager: Manager, system: lennox_system, ble_device: LennoxBle) -> list:
    """Create the sensors for a BLE device."""
    sensor_list = []
    ble_sensors: dict = None
    if ble_device.controlModelNumber == "22V25":
        ble_sensors = lennox_22v25_sensors
    elif ble_device.controlModelNumber == "22V26":
        ble_sensors = lennox_22v26_sensors
    elif ble_device.controlModelNumber == "21P02":
        sensor_list.extend(S40IAQSensor(hass, manager, system, ble_device, sensor_item) for sensor_item in lennox_iaq_sensors)
        ble_sensors = lennox_21p02_sensors
    if ble_sensors:
        for sensor_dict in ble_sensors:
            if sensor_dict["input_id"] not in ble_device.inputs:
                _LOGGER.error(
                    "Error S40BleSensor name [%s] sensor_name [%s] no input_id [%d]",
                    ble_device.deviceName,
                    sensor_dict["name"],
                    sensor_dict["input_id"],
                )
                continue
            sensor_value = ble_device.inputs[sensor_dict["input_id"]]
            status_value = None
            if "status_id" in sensor_dict:
                if sensor_dict["status_id"] not in ble_device.inputs:
                    _LOGGER.error(
                        "Error S40BleSensor name [%s] sensor_name [%s] no status_id [%d]",
                        ble_device.deviceName,
                        sensor_dict["name"],
                        sensor_dict["status_id"],
                    )
                    continue
                status_value = ble_device.inputs[sensor_dict["status_id"]]
            sensor_list.append(S40BleSensor(hass, manager, system, ble_device, sensor_value, status_value, sensor_dict))
    else:
        _LOGGER.error(
            "Error unknown BLE sensor name [%s] deviceType [%s] controlModelNumber [%s]- please raise an issue",
            ble_device.deviceName,
            ble_device.deviceType,
            ble_device.controlModelNumber,
        )
    return sensor_list


class S30DiagSensor(S30BaseEntityMixin, SensorEntity):
    """Diagnostic Data Sensor."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
        equipment: lennox_equipment,
        diagnostic: lennox_equipment_diagnostic,
    ) -> None:
        """Initialize the diagnostic sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._equipment: lennox_equipment = equipment
        self._diagnostic: lennox_equipment_diagnostic = diagnostic

        self.uom = diagnostic.unit.strip()
        if self.uom == "" and self._diagnostic.name.endswith("RPM"):
            self.uom = REVOLUTIONS_PER_MINUTE

        if self.uom == "":
            self._state_class = None
        else:
            self._state_class = SensorStateClass.MEASUREMENT

        suffix = str(self._equipment.equipment_id)
        if self._equipment.equipment_id == 1:
            suffix = "ou"
        elif self._equipment.equipment_id == 2:
            suffix = "iu"
        self._myname = f"{self._system.name}_{suffix}_{self._diagnostic.name}".replace(" ", "_")
        _LOGGER.debug("Create S30DiagSensor myname [%s]", self._myname)

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S30DiagSensor myname [%s]", self._myname)
        self._system.registerOnUpdateCallbackDiag(
            self.update_callback,
            [f"{self._equipment.equipment_id}_{self._diagnostic.diagnostic_id}"],
        )
        self._system.registerOnUpdateCallback(self.system_update_callback, ["diagLevel"])
        await super().async_added_to_hass()

    def update_callback(self, _eid_did: str, newval: object) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("update_callback S30DiagSSensor myname [%s] value [%s]", self._myname, newval)
        self.schedule_update_ha_state()

    def system_update_callback(self) -> None:
        """Call back to execute on system data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("system_update_callback S30DiagSSensor myname [%s]", self._myname)
        self.schedule_update_ha_state()

    @property
    def available(self) -> bool:
        """Return availability of the diagnostic sensor."""
        if self._diagnostic.value == "waiting...":
            return False
        if self._system.diagLevel not in (1, 2):
            return False
        return super().available

    @property
    def native_value(self) -> StateType:
        """Return native value of the sensor."""
        if self._state_class == SensorStateClass.MEASUREMENT:
            try:
                _ = float(self._diagnostic.value)
            except ValueError:
                return None
        return self._diagnostic.value

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        # HA fails with dashes in IDs
        return (f"{self._system.unique_id}_{UNIQUE_ID_SUFFIX_DIAG_SENSOR}_{self._equipment.equipment_id}_{self._diagnostic.name}").replace(
            "-", ""
        )

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def native_unit_of_measurement(self) -> str | None:
        """Return the native unit of measurement."""
        return lennox_uom_to_ha_uom(self.uom)

    @property
    def device_class(self) -> SensorDeviceClass | None:
        """Return the device class derived from the unit of measurement."""
        uom = self.native_unit_of_measurement
        if uom in (UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.CELSIUS):
            return SensorDeviceClass.TEMPERATURE
        if uom == UnitOfElectricPotential.VOLT:
            return SensorDeviceClass.VOLTAGE
        if uom == UnitOfElectricCurrent.AMPERE:
            return SensorDeviceClass.CURRENT
        if uom == UnitOfFrequency.HERTZ:
            return SensorDeviceClass.FREQUENCY
        return None

    @property
    def state_class(self) -> SensorStateClass | None:
        """Return the state class."""
        return self._state_class

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        equip_device_map = self._manager.system_equip_device_map.get(self._system.sysId)
        if equip_device_map is not None:
            device = equip_device_map.get(self._equipment.equipment_id)
            if device is not None:
                return {
                    "identifiers": {(DOMAIN, device.unique_name)},
                }
            _LOGGER.warning(
                "Unable to find equipment in device map [%s] [%s] [%s] [%s], please raise an issue and post a message log",
                self._equipment.equipment_id,
                self._equipment.equipment_name,
                self._equipment.equipment_type_name,
                self._equipment.equipType,
            )
        else:
            _LOGGER.error(
                "No equipment device map found for sysId [%s] equipment [%s] [%s] [%s] [%s], please raise an issue and post a message log",
                self._system.sysId,
                self._equipment.equipment_id,
                self._equipment.equipment_name,
                self._equipment.equipment_type_name,
                self._equipment.equipType,
            )
        return {
            "identifiers": {(DOMAIN, self._system.unique_id)},
        }

    @property
    def entity_category(self) -> EntityCategory:
        """Return the entity category."""
        return EntityCategory.DIAGNOSTIC


class S30OutdoorTempSensor(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S30 thermostat."""

    def __init__(self, hass: HomeAssistant, manager: Manager, system: lennox_system) -> None:
        """Initialize the outdoor temperature sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._myname = self._system.name + "_outdoor_temperature"

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S30OutdoorTempSensor myname [%s]", self._myname)
        self._system.registerOnUpdateCallback(
            self.update_callback,
            ["outdoorTemperature", "outdoorTemperatureC", "outdoorTemperatureStatus"],
        )
        await super().async_added_to_hass()

    def update_callback(self) -> None:
        """Call back to execute on data change."""
        _LOGGER.debug("update_callback S30OutdoorTempSensor myname [%s]", self._myname)
        self.schedule_update_ha_state()

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        # HA fails with dashes in IDs
        return (self._system.unique_id + "_OT").replace("-", "")

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def available(self) -> bool:
        """Return availability of the outdoor temperature sensor."""
        if self._system.outdoorTemperatureStatus in LENNOX_BAD_STATUS:
            _LOGGER.warning(
                "S30OutdoorTempSensor [%s] has bad data quality [%s] returning Not Available",
                self._myname,
                self._system.outdoorTemperatureStatus,
            )
            return False
        return super().available

    @property
    def native_value(self) -> StateType:
        """Return the outdoor temperature."""
        if self._manager.is_metric is False:
            return self._system.outdoorTemperature
        return self._system.outdoorTemperatureC

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the native unit of measurement."""
        if self._manager.is_metric is False:
            return UnitOfTemperature.FAHRENHEIT
        return UnitOfTemperature.CELSIUS

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class."""
        return SensorDeviceClass.TEMPERATURE

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class."""
        return SensorStateClass.MEASUREMENT

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return {
            "identifiers": {(DOMAIN, self._system.unique_id + "_ou")},
        }


class S30TempSensor(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S30 thermostat temperature."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
        zone: lennox_zone,
    ) -> None:
        """Initialize the temperature sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._zone = zone
        self._myname = self._zone.system.name + "_" + self._zone.name + "_temperature"

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S30TempSensor myname [%s]", self._myname)
        self._zone.registerOnUpdateCallback(self.update_callback, ["temperature", "temperatureC", "temperatureStatus"])
        await super().async_added_to_hass()

    def update_callback(self) -> None:
        """Call back to execute on data change."""
        _LOGGER.debug("update_callback S30TempSensor myname [%s]", self._myname)
        self.schedule_update_ha_state()

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        # HA fails with dashes in IDs
        return (self._zone.system.unique_id + "_" + str(self._zone.id)).replace("-", "") + "_T"

    @property
    def available(self) -> bool:
        """Return availability of the temperature sensor."""
        if self._zone.temperatureStatus in LENNOX_BAD_STATUS:
            _LOGGER.warning(
                "S30TempSensor [%s] has bad data quality [%s] returning Not Available",
                self._myname,
                self._zone.temperatureStatus,
            )
            return False
        return super().available

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def native_value(self) -> StateType:
        """Return the temperature."""
        if self._manager.is_metric is False:
            return self._zone.getTemperature()
        return self._zone.getTemperatureC()

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the native unit of measurement."""
        if self._manager.is_metric is False:
            return UnitOfTemperature.FAHRENHEIT
        return UnitOfTemperature.CELSIUS

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class."""
        return SensorDeviceClass.TEMPERATURE

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class."""
        return SensorStateClass.MEASUREMENT

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return {
            "identifiers": {(DOMAIN, self._zone.unique_id)},
        }


class S30HumiditySensor(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S30 thermostat temperature."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
        zone: lennox_zone,
    ) -> None:
        """Initialize the humidity sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._zone = zone
        self._myname = self._zone.system.name + "_" + self._zone.name + "_humidity"

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S30TempSensor myname [%s]", self._myname)
        self._zone.registerOnUpdateCallback(self.update_callback, ["humidity", "humidityStatus"])
        await super().async_added_to_hass()

    def update_callback(self) -> None:
        """Call back to execute on data change."""
        _LOGGER.debug("update_callback S30HumiditySensor myname [%s]", self._myname)
        self.schedule_update_ha_state()

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        # HA fails with dashes in IDs
        return (self._zone.system.unique_id + "_" + str(self._zone.id)).replace("-", "") + "_H"

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def available(self) -> bool:
        """Return availability of the humidity sensor."""
        if self._zone.humidityStatus in LENNOX_BAD_STATUS:
            _LOGGER.warning(
                "S30HumiditySensor [%s] has bad data quality [%s] returning Not Available",
                self._myname,
                self._zone.humidityStatus,
            )
            return False
        return super().available

    @property
    def native_value(self) -> StateType:
        """Return the humidity."""
        return self._zone.getHumidity()

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the native unit of measurement."""
        return PERCENTAGE

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class."""
        return SensorDeviceClass.HUMIDITY

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class."""
        return SensorStateClass.MEASUREMENT

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return {
            "identifiers": {(DOMAIN, self._zone.unique_id)},
        }


class S30ZoneRuntimeSensor(S30BaseEntityMixin, SensorEntity):
    """Base class for zone runtime sensors."""

    _attr_entity_registry_enabled_default = False
    _zone_update_fields: ClassVar[list[str]] = []
    _unique_id_suffix: str = ""
    _name_suffix: str = ""

    def __init__(self, hass: HomeAssistant, manager: Manager, system: lennox_system, zone: lennox_zone) -> None:
        """Initialize the zone runtime sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._zone = zone
        self._myname = f"{self._zone.system.name}_{self._zone.name}_{self._name_suffix}"

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        self._zone.registerOnUpdateCallback(self.update_callback, self._zone_update_fields)
        await super().async_added_to_hass()

    def update_callback(self) -> None:
        """Call back to execute on data change."""
        self.schedule_update_ha_state()

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        return (self._zone.unique_id + self._unique_id_suffix).replace("-", "")

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return {"identifiers": {(DOMAIN, self._zone.unique_id)}}


class S30ZoneHumidityOperationSensor(S30ZoneRuntimeSensor):
    """Zone humidity operation sensor."""

    _zone_update_fields: ClassVar[list[str]] = ["humOperation"]
    _unique_id_suffix = UNIQUE_ID_SUFFIX_ZONE_HUMIDITY_OPERATION
    _name_suffix = "humidity_operation"

    @property
    def native_value(self) -> StateType:
        """Return native value of the sensor."""
        value = self._zone.humOperation
        return value if isinstance(value, str) else None


class S30ZoneDemandSensor(S30ZoneRuntimeSensor):
    """Zone demand sensor - the CFM demand from the zone as a percentage."""

    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_state_class = SensorStateClass.MEASUREMENT
    _zone_update_fields: ClassVar[list[str]] = ["demand"]
    _unique_id_suffix = UNIQUE_ID_SUFFIX_ZONE_DEMAND
    _name_suffix = "demand"

    @property
    def native_value(self) -> StateType:
        """Return native value of the sensor."""
        return self._zone.demand


class S30InverterPowerSensor(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S30 inverter power."""

    def __init__(self, hass: HomeAssistant, manager: Manager, system: lennox_system) -> None:
        """Initialize the inverter power sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._myname = self._system.name + "_inverter_energy"

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S30TempSensor myname [%s]", self._myname)
        self._system.registerOnUpdateCallback(
            self.update_callback,
            ["diagInverterInputVoltage", "diagInverterInputCurrent"],
        )
        self._system.registerOnUpdateCallback(self.system_update_callback, ["diagLevel"])
        await super().async_added_to_hass()

    def system_update_callback(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("system_update_callback S30InverterPowerSensor myname [%s]", self._myname)
        self.schedule_update_ha_state()

    def update_callback(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("update_callback S30InverterPowerSensor [%s]", self._myname)
        self.schedule_update_ha_state()

    @property
    def available(self) -> bool:
        """Return availability of the inverter power sensor."""
        if self._system.diagLevel not in (1, 2):
            return False
        if self._system.diagInverterInputVoltage is None or self._system.diagInverterInputCurrent is None:
            _LOGGER.debug("Values are None for diagnostic sensors  [%s]", self._myname)
            return False
        if self._system.diagInverterInputVoltage == "waiting..." or self._system.diagInverterInputCurrent == "waiting...":
            _LOGGER.debug("System is waiting for values for diagnostic sensors [%s]", self._myname)
            return False
        return super().available

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        # HA fails with dashes in IDs
        return (self._system.unique_id + "_IE").replace("-", "")

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def native_value(self) -> StateType:
        """Return the inverter power in watts."""
        try:
            return int(float(self._system.diagInverterInputVoltage) * float(self._system.diagInverterInputCurrent))
        except ValueError as e:
            _LOGGER.warning(
                "state myname [%s] diagInverterInputVoltage [%s] diagInverterInputCurrent [%s] exception: [%s]",
                self._myname,
                self._system.diagInverterInputVoltage,
                self._system.diagInverterInputCurrent,
                e,
            )
        return None

    @property
    def native_unit_of_measurement(self) -> str:
        """Return the native unit of measurement."""
        return UnitOfPower.WATT

    @property
    def device_class(self) -> SensorDeviceClass:
        """Return the device class."""
        return SensorDeviceClass.POWER

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class."""
        return SensorStateClass.MEASUREMENT

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return {
            "identifiers": {(DOMAIN, self._system.unique_id + "_ou")},
        }


class S30AlertSensor(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S30 thermostat temperature."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
    ) -> None:
        """Initialize the alert sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._myname = self._system.name + "_alert"

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S30AlertSensor myname [%s]", self._myname)
        self._system.registerOnUpdateCallback(self.update_callback, ["alert"])
        await super().async_added_to_hass()

    def update_callback(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("update_callback S30AlertSensor myname [%s]", self._myname)
        self.schedule_update_ha_state()

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        return helper_create_system_unique_id(self._system, UNIQUE_ID_SUFFIX_ALERT_SENSOR)

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def native_value(self) -> StateType:
        """Return the alert value."""
        return self._system.alert

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return helper_get_equipment_device_info(self._manager, self._system, 0)


class S30ActiveAlertsList(S30BaseEntityMixin, SensorEntity):
    """Class for Lennox S30 thermostat temperature."""

    def __init__(
        self,
        hass: HomeAssistant,
        manager: Manager,
        system: lennox_system,
    ) -> None:
        """Initialize the active alerts sensor."""
        super().__init__(manager, system)
        self._hass = hass
        self._myname = self._system.name + "_active_alerts"

    async def async_added_to_hass(self) -> None:
        """Run when entity about to be added to hass."""
        _LOGGER.debug("async_added_to_hass S30ActiveAlertList myname [%s]", self._myname)
        self._system.registerOnUpdateCallback(
            self.update_callback,
            [
                "active_alerts",
                "alerts_num_cleared",
                "alerts_last_cleared_id",
                "alerts_num_in_active_array",
            ],
        )
        await super().async_added_to_hass()

    def update_callback(self) -> None:
        """Call back to execute on data change."""
        if _LOGGER.isEnabledFor(logging.DEBUG):
            _LOGGER.debug("update_callback S30ActiveAlertList myname [%s]", self._myname)
        self.schedule_update_ha_state()

    @property
    def unique_id(self) -> str:
        """Return unique_id."""
        return helper_create_system_unique_id(self._system, UNIQUE_ID_SUFFIX_ACTIVE_ALERTS_SENSOR)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return the state attributes."""
        attrs: dict[str, Any] = {}
        attrs["alert_list"] = self._system.active_alerts
        val = self._system.alerts_num_cleared
        attrs["alerts_num_cleared"] = 0 if val is None else val
        val = self._system.alerts_last_cleared_id
        attrs["alerts_last_cleared_id"] = 0 if val is None else val
        val = self._system.alerts_num_in_active_array
        attrs["alerts_num_in_active_array"] = 0 if val is None else val
        return attrs

    @property
    def name(self) -> str:
        """Return the name of the sensor."""
        return self._myname

    @property
    def native_value(self) -> StateType:
        """Return the number of active alerts."""
        if not self._system.active_alerts:
            return 0
        return len(self._system.active_alerts)

    @property
    def state_class(self) -> SensorStateClass:
        """Return the state class."""
        return SensorStateClass.MEASUREMENT

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return helper_get_equipment_device_info(self._manager, self._system, 0)
