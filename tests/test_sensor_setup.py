"""Tests the setup of sensors."""

import logging
from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_STATUS_GOOD, LENNOX_STATUS_NOT_EXIST
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import (
    CONF_CLOUD_CONNECTION,
    CONF_CREATE_DIAGNOSTICS_SENSORS,
    CONF_CREATE_INVERTER_POWER,
    CONF_CREATE_SENSORS,
)
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from tests.conftest import (
    LOCAL_SYSTEM_ID,
    LOCAL_SYSTEM_MESSAGE_FILES,
    create_lennox_config_entry,
    lennox_messages_s40_with_weather,
    lennox_messages_with_repeater,
    loadfile,
)


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize(
    "lennox_config_entry",
    [create_lennox_config_entry(**{CONF_CLOUD_CONNECTION: True, CONF_EMAIL: "cloud@example.com", CONF_PASSWORD: "test-password"})],
    ids=["cloud"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_wifi_rssi_sensor_not_registered_for_cloud(entity_registry: er.EntityRegistry) -> None:
    """Cloud entries register zone sensors but not the local-only Wi-Fi RSSI sensor."""
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_0_T_ZONE_DEMAND") is not None
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_WIFI_RSSI") is None


@pytest.mark.parametrize(
    ("lennox_config_entry", "create_sensors"),
    [
        (create_lennox_config_entry(**{CONF_CREATE_SENSORS: False}), False),
        (create_lennox_config_entry(**{CONF_CREATE_SENSORS: True}), True),
    ],
    ids=["create_sensors_off", "create_sensors_on"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_sensors_registered(entity_registry: er.EntityRegistry, create_sensors: bool) -> None:
    """Zone temperature and humidity sensors depend on create_sensors."""
    for zone_id in range(3):
        for suffix in ("T", "H"):
            entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_{suffix}")
            assert (entity_id is not None) is create_sensors
        assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T_ZONE_DEMAND") is not None


def _messages_with(*data: dict) -> list[dict]:
    """Return the default system messages followed by messages carrying the given data."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    messages.extend({"SenderID": LOCAL_SYSTEM_ID, "MessageType": "PropertyChange", "Data": d} for d in data)
    return messages


def _messages_with_diag_status(diag_level: int, internet_status: bool, relay_server_connected: bool) -> list[dict]:
    """Return the default system messages with the S30 diagnostic level and internet connectivity set."""
    return _messages_with(
        {"systemControl": {"diagControl": {"level": diag_level}}},
        {"rgw": {"status": {"internetStatus": internet_status, "relayServerConnected": relay_server_connected}}},
    )


INVERTER_POWER_UNIQUE_ID = "HD21212121_IE"
DIAGNOSTIC_UNIQUE_ID = "HD21212121_DS_1_Ambient Temp"


@pytest.mark.parametrize(
    ("lennox_config_entry", "unique_id", "expected"),
    [
        (create_lennox_config_entry(**{CONF_CREATE_INVERTER_POWER: False}), INVERTER_POWER_UNIQUE_ID, False),
        (create_lennox_config_entry(**{CONF_CREATE_INVERTER_POWER: True}), INVERTER_POWER_UNIQUE_ID, True),
        (create_lennox_config_entry(**{CONF_CREATE_DIAGNOSTICS_SENSORS: False}), DIAGNOSTIC_UNIQUE_ID, False),
        (create_lennox_config_entry(**{CONF_CREATE_DIAGNOSTICS_SENSORS: True}), DIAGNOSTIC_UNIQUE_ID, True),
    ],
    ids=["inverter_power_off", "inverter_power_on", "diagnostics_off", "diagnostics_on"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_optional_sensor_registered(entity_registry: er.EntityRegistry, unique_id: str, expected: bool) -> None:
    """Optional sensors are only registered when enabled in the configuration."""
    assert (entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, unique_id) is not None) is expected


@pytest.mark.parametrize(
    "lennox_messages",
    [_messages_with({"equipments": [{"id": 1, "equipment": {"diagnostics": [{"id": 1, "diagnostic": {"valid": False}}]}}]})],
    ids=["cooling_rate_invalid"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_invalid_diagnostic_not_registered(entity_registry: er.EntityRegistry) -> None:
    """Diagnostics the S30 reports as invalid do not get a sensor."""
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_DS_1_Cooling Rate") is None
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, DIAGNOSTIC_UNIQUE_ID) is not None


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with({"system": {"status": {"outdoorTemperatureStatus": LENNOX_STATUS_GOOD}}}), True),
        (_messages_with({"system": {"status": {"outdoorTemperatureStatus": LENNOX_STATUS_NOT_EXIST}}}), False),
    ],
    ids=["outdoor_sensor_good", "outdoor_sensor_not_exist"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_outdoor_temperature_sensor_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The outdoor temperature sensor is only registered when the system has an outdoor sensor."""
    assert (entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_OT") is not None) is expected


DIAG_LEVEL_WARNING = "diagLevel 2"
ISOLATION_WARNING = "isolated from internet"


@pytest.mark.parametrize(
    ("lennox_config_entry", "feature"),
    [
        (create_lennox_config_entry(**{CONF_CREATE_INVERTER_POWER: True, CONF_CREATE_DIAGNOSTICS_SENSORS: False}), "Power Inverter Sensor"),
        (create_lennox_config_entry(**{CONF_CREATE_INVERTER_POWER: False, CONF_CREATE_DIAGNOSTICS_SENSORS: True}), "Diagnostics"),
    ],
    ids=["inverter_power", "diagnostics"],
)
@pytest.mark.parametrize(
    ("lennox_messages", "expected_warnings"),
    [
        (_messages_with_diag_status(2, False, False), []),
        (_messages_with_diag_status(0, False, False), [DIAG_LEVEL_WARNING]),
        (_messages_with_diag_status(2, True, False), [ISOLATION_WARNING]),
        (_messages_with_diag_status(2, False, True), [ISOLATION_WARNING]),
        (_messages_with_diag_status(0, True, True), [DIAG_LEVEL_WARNING, ISOLATION_WARNING]),
    ],
    ids=["ready", "diag_level_0", "internet_connected", "relay_server_connected", "diag_level_0_and_connected"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostic_feature_warnings(caplog: pytest.LogCaptureFixture, feature: str, expected_warnings: list[str]) -> None:
    """Inverter power and diagnostics warn when the S30 is not in diagLevel 2 or is connected to the internet."""
    warnings = [
        record.getMessage()
        for record in caplog.get_records("setup")
        if record.name == "custom_components.lennoxs30.sensor" and record.levelno == logging.WARNING
    ]
    assert len(warnings) == len(expected_warnings)
    for message, expected in zip(warnings, expected_warnings, strict=True):
        assert feature.lower() in message.lower()
        assert expected in message


def _messages_with_ble_device(wdn: int, update) -> list[dict]:
    """Return the default system messages with update applied to the BLE device with the given wdn."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    ble_message = next(message for message in messages if "ble" in message["Data"])
    update(next(d["device"] for d in ble_message["Data"]["ble"]["devices"] if d["device"]["wdn"] == wdn))
    return messages


def _remove_ble_inputs(*input_ids: int):
    def _update(device: dict) -> None:
        inputs_status = device["devStatus"]["inputsStatus"]
        device["devStatus"]["inputsStatus"] = [s for s in inputs_status if s.get("status", {}).get("vid") not in input_ids]

    return _update


def _set_ble_model_number(model_number: str):
    def _update(device: dict) -> None:
        for feature in device["config"]["features"]:
            if feature["feature"]["fid"] == 3000:
                feature["feature"]["values"][0]["value"] = model_number

    return _update


def _sensor_errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.get_records("setup")
        if record.name == "custom_components.lennoxs30.sensor" and record.levelno == logging.ERROR
    ]


@pytest.mark.parametrize(
    "lennox_messages", [_messages_with_ble_device(512, _remove_ble_inputs(4000, 4051))], ids=["master_bedroom_missing_inputs"]
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_sensor_missing_inputs(entity_registry: er.EntityRegistry, caplog: pytest.LogCaptureFixture) -> None:
    """BLE sensors whose input or status is missing are logged and skipped, the device's other sensors are registered."""
    errors = _sensor_errors(caplog)
    assert len(errors) == 2
    assert "Master Bedroom" in errors[0]
    assert "Rssi" in errors[0]
    assert "input_id [4000]" in errors[0]
    assert "Master Bedroom" in errors[1]
    assert "Temperature" in errors[1]
    assert "status_id [4051]" in errors[1]

    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_BLE_512_4000") is None
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_BLE_512_4050") is None
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_BLE_512_4003") is not None


@pytest.mark.parametrize(
    "lennox_messages", [_messages_with_ble_device(513, _set_ble_model_number("SOME_NEW_DEVICE"))], ids=["basement_unknown_model"]
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_sensor_unknown_model(
    entity_registry: er.EntityRegistry, caplog: pytest.LogCaptureFixture, lennox_config_entry: MockConfigEntry
) -> None:
    """A BLE device with an unknown model number is logged and gets no sensors."""
    errors = _sensor_errors(caplog)
    assert len(errors) == 1
    assert "Basement" in errors[0]
    assert "SOME_NEW_DEVICE" in errors[0]

    unique_ids = {entry.unique_id for entry in er.async_entries_for_config_entry(entity_registry, lennox_config_entry.entry_id)}
    assert not [unique_id for unique_id in unique_ids if unique_id.startswith("HD21212121_BLE_513_")]
    assert "HD21212121_BLE_512_4000" in unique_ids


@pytest.mark.parametrize("lennox_messages", [lennox_messages_with_repeater()], ids=["repeater_22v26"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_22v26_repeater_sensors(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, caplog: pytest.LogCaptureFixture
) -> None:
    """The 22V26 repeater gets its RSSI, powered time and BLE RSSI diagnostic sensors with the values it reports."""
    assert not _sensor_errors(caplog)
    for input_id, expected_state in (("4000", "-47.0"), ("4003", "12891840.0"), ("4004", "-47.0")):
        entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_BLE_640_{input_id}")
        assert entity_id is not None
        assert entity_registry.async_get(entity_id).entity_category == EntityCategory.DIAGNOSTIC
        assert hass.states.get(entity_id).state == expected_state


S40_UNIQUE_ID = "KL20H56000"


@pytest.mark.parametrize("unit_system", [US_CUSTOMARY_SYSTEM], ids=["us_customary"])
@pytest.mark.parametrize("lennox_messages", [lennox_messages_s40_with_weather()], ids=["s40_weather"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_weather_sensors_us_customary_units(entity_registry: er.EntityRegistry) -> None:
    """With US customary units the weather sensors use the imperial inputs instead of the metric ones."""
    for us_input, metric_input in (("wt_env_windSpeed", "wt_env_windSpeedK"), ("wt_env_dewpoint", "wt_env_dewpointC")):
        assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"{S40_UNIQUE_ID}{us_input}") is not None
        assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"{S40_UNIQUE_ID}{metric_input}") is None


def _messages_with_zone_humidity_options(humidification_option: bool, dehumidification_option: bool) -> list[dict]:
    """Return the default system messages with the humidity options set on every zone."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    for message in messages:
        for zone in message["Data"].get("zones", []):
            zone["config"]["humidificationOption"] = humidification_option
            zone["config"]["dehumidificationOption"] = dehumidification_option
    return messages


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with_zone_humidity_options(False, False), False),
        (_messages_with_zone_humidity_options(True, False), True),
        (_messages_with_zone_humidity_options(False, True), True),
        (_messages_with_zone_humidity_options(True, True), True),
    ],
    ids=["none", "humidification", "dehumidification", "both"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_humidity_operation_sensor_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The humidity operation sensor is only registered for active zones that can humidify or dehumidify."""
    for zone_id in range(3):
        entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T_ZONE_HUM_OP")
        assert (entity_id is not None) is expected
    # Zone 4 is not active so never gets the sensor.
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_3_T_ZONE_HUM_OP") is None


@pytest.mark.parametrize(
    "lennox_messages",
    [[loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES], lennox_messages_s40_with_weather()],
    ids=["s30", "s40_weather"],
)
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_sensors_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the sensor entities created for a local S30, and an S40 that also reports weather."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
