"""Support for Lennox BLE Remote Sensor."""

from homeassistant.components.binary_sensor import BinarySensorDeviceClass
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT
from homeassistant.helpers.entity import EntityCategory

# Appended to the system and device name to form the BLE device name
lennox_22v25_device_suffix = "Sensor"

lennox_22v25_sensors = [
    {
        "input_id": 4000,
        "name": "RSSI",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.SIGNAL_STRENGTH,
        "entity_category": EntityCategory.DIAGNOSTIC,
        "uom": SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    },
    {
        "input_id": 4003,
        "name": "Total powered time",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.DURATION,
        "entity_category": EntityCategory.DIAGNOSTIC,
    },
    {
        "input_id": 4004,
        "name": "BLE RSSI",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.SIGNAL_STRENGTH,
        "entity_category": EntityCategory.DIAGNOSTIC,
        "uom": SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    },
    {
        "input_id": 4050,
        "status_id": 4051,
        "name": "Temperature",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.TEMPERATURE,
    },
    {
        "input_id": 4052,
        "status_id": 4053,
        "name": "Humidity",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.HUMIDITY,
    },
    {
        "input_id": 4054,
        "status_id": 4055,
        "name": "Battery",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.BATTERY,
        "entity_category": EntityCategory.DIAGNOSTIC,
    },
    {
        "input_id": 4058,
        "status_id": 4059,
        "name": "Digital temperature",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.TEMPERATURE,
    },
    {
        "input_id": 4060,
        "status_id": 4061,
        "name": "Analog temperature",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.TEMPERATURE,
    },
]

lennox_22v25_binary_sensors = [
    {"input_id": 4001, "name": "Alarm status", "entity_category": EntityCategory.DIAGNOSTIC, "translation_key": "alarm_status"},
    {"input_id": 4002, "name": "Device state", "entity_category": EntityCategory.DIAGNOSTIC},
    {"input_id": 4056, "status_id": 4057, "name": "Occupancy", "device_class": BinarySensorDeviceClass.OCCUPANCY},
]
