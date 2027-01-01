"""Lennox BLE Air Quality Sensor."""

from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import SIGNAL_STRENGTH_DECIBELS_MILLIWATT, UnitOfDensity, UnitOfRatio
from homeassistant.helpers.entity import EntityCategory

# Appended to the system and device name to form the BLE device name (None adds nothing)
lennox_21p02_device_suffix = None

lennox_21p02_sensors = [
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
        "input_id": 4100,
        "status_id": 4102,
        "name": "PM25",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.PM25,
        "uom": UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
    },
    {
        "input_id": 4103,
        "status_id": 4104,
        "name": "CO2",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.CO2,
        "uom": UnitOfRatio.PARTS_PER_MILLION,
    },
    {
        "input_id": 4105,
        "status_id": 4106,
        "name": "VOC",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS,
        "uom": UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
        "precision": 2,
    },
]

lennox_21p02_binary_sensors = [
    {"input_id": 4001, "name": "Alarm status", "entity_category": EntityCategory.DIAGNOSTIC, "translation_key": "alarm_status"},
    {"input_id": 4002, "name": "Device state", "entity_category": EntityCategory.DIAGNOSTIC},
    {"input_id": 4107, "name": "Idle switch", "entity_category": EntityCategory.DIAGNOSTIC},
]

lennox_iaq_sensors = [
    {
        "input": "iaq_mitigation_action",
        "name": "Mitigation action",
        "translation_key": "iaq_mitigation_action",
    },
    {
        "input": "iaq_mitigation_state",
        "name": "Mitigation state",
        "translation_key": "iaq_mitigation_state",
    },
    {
        "input": "iaq_overall_index",
        "name": "Overall index",
        "translation_key": "iaq_overall_index",
    },
    {
        "input": "iaq_pm25_sta",
        "status": "iaq_pm25_sta_valid",
        "name": "PM25 sta",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.PM25,
        "uom": UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
        "precision": 4,
    },
    {
        "input": "iaq_pm25_lta",
        "status": "iaq_pm25_lta_valid",
        "name": "PM25 lta",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.PM25,
        "uom": UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
        "precision": 4,
    },
    {
        "input": "iaq_pm25_component_score",
        "name": "PM25 component score",
        "translation_key": "iaq_pm25_component_score",
    },
    {
        "input": "iaq_voc_sta",
        "status": "iaq_voc_sta_valid",
        "name": "VOC sta",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS,
        "uom": UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
        "precision": 2,
    },
    {
        "input": "iaq_voc_lta",
        "status": "iaq_voc_lta_valid",
        "name": "VOC lta",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.VOLATILE_ORGANIC_COMPOUNDS,
        "uom": UnitOfDensity.MICROGRAMS_PER_CUBIC_METER,
        "precision": 2,
    },
    {
        "input": "iaq_voc_component_score",
        "name": "VOC component score",
        "translation_key": "iaq_voc_component_score",
    },
    {
        "input": "iaq_co2_lta",
        "status": "iaq_co2_lta_valid",
        "name": "CO2 lta",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.CO2,
        "uom": UnitOfRatio.PARTS_PER_MILLION,
        "precision": 1,
    },
    {
        "input": "iaq_co2_sta",
        "status": "iaq_co2_sta_valid",
        "name": "CO2 sta",
        "state_class": SensorStateClass.MEASUREMENT,
        "device_class": SensorDeviceClass.CO2,
        "uom": UnitOfRatio.PARTS_PER_MILLION,
        "precision": 1,
    },
    {
        "input": "iaq_co2_component_score",
        "name": "CO2 component score",
        "translation_key": "iaq_co2_component_score",
    },
]
