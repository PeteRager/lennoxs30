"""Lennox BLE Repeater."""

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT, UnitOfTime
from homeassistant.helpers.entity import EntityCategory

# Appended to the system and device name to form the BLE device name
lennox_22v26_device_suffix = "Repeater"

lennox_22v26_sensors = [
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
        # The repeater reports this input with unit "none"
        "uom": UnitOfTime.SECONDS,
    },
    {
        "input_id": 4004,
        "name": "BLE RSSI",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.SIGNAL_STRENGTH,
        "entity_category": EntityCategory.DIAGNOSTIC,
        "uom": SIGNAL_STRENGTH_DECIBELS_MILLIWATT,
    },
]

lennox_22v26_binary_sensors = [
    {"input_id": 4001, "name": "Alarm status", "entity_category": EntityCategory.DIAGNOSTIC, "translation_key": "alarm_status"},
    {"input_id": 4002, "name": "Device state", "entity_category": EntityCategory.DIAGNOSTIC},
]
