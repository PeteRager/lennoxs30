"""Tests the setup of binary sensors."""

from collections.abc import Callable
import logging
from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import CONF_CLOUD_CONNECTION
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import (
    LOCAL_SYSTEM_ID,
    LOCAL_SYSTEM_MESSAGE_FILES,
    create_lennox_config_entry,
    lennox_messages_heat_pump,
    lennox_messages_with_repeater,
    loadfile,
)

CLOUD_CONFIG_ENTRY = create_lennox_config_entry(
    **{CONF_CLOUD_CONNECTION: True, CONF_EMAIL: "cloud@example.com", CONF_PASSWORD: "test-password"}
)


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


def _messages_with(*data: dict) -> list[dict]:
    """Return the default system messages followed by messages carrying the given data."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    messages.extend({"SenderID": LOCAL_SYSTEM_ID, "MessageType": "PropertyChange", "Data": d} for d in data)
    return messages


@pytest.mark.parametrize(
    ("lennox_config_entry", "unique_id", "expected"),
    [
        (create_lennox_config_entry(), "HD21212121_INT_STAT", True),
        (create_lennox_config_entry(), "HD21212121_REL_STAT", True),
        (create_lennox_config_entry(), "HD21212121_CLOUD_STAT", False),
        (CLOUD_CONFIG_ENTRY, "HD21212121_INT_STAT", False),
        (CLOUD_CONFIG_ENTRY, "HD21212121_REL_STAT", False),
        (CLOUD_CONFIG_ENTRY, "HD21212121_CLOUD_STAT", True),
    ],
    ids=[
        "local_internet_status",
        "local_relay_server_status",
        "local_no_cloud_status",
        "cloud_no_internet_status",
        "cloud_no_relay_server_status",
        "cloud_connected_status",
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_connection_status_registered(entity_registry: er.EntityRegistry, unique_id: str, expected: bool) -> None:
    """Local entries register the internet and relay server status, cloud entries register the cloud connected status."""
    assert (entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, unique_id) is not None) is expected


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with(), False),
        (lennox_messages_heat_pump(), True),
    ],
    ids=["air_conditioner", "heat_pump"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_heat_pump_lockout_sensors_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The ambient lockout sensors are only registered when the outdoor unit is a heat pump."""
    for unique_id in ("HD21212121_HP_LOW_AMB_LO", "HD21212121_AUX_HI_AMB_LO"):
        assert (entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, unique_id) is not None) is expected


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_runtime_sensors_registered(entity_registry: er.EntityRegistry) -> None:
    """Fan running, auxiliary heat and defrost sensors are registered for each active zone."""
    for zone_id in range(3):
        for suffix in ("ZONE_FAN_RUNNING", "ZONE_AUX_HEAT", "ZONE_DEFROST"):
            assert entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, f"HD21212121_{zone_id}_T_{suffix}") is not None
    # Zone index 3 is not active so never gets the sensors.
    assert entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, "HD21212121_3_T_ZONE_FAN_RUNNING") is None


def _messages_with_ble_updates(*updates: tuple[int, Callable[[dict], None]]) -> list[dict]:
    """Return the default system messages with each update applied to the BLE device with the given wdn."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    ble_message = next(message for message in messages if "ble" in message["Data"])
    devices = {d["device"]["wdn"]: d["device"] for d in ble_message["Data"]["ble"]["devices"]}
    for wdn, update in updates:
        update(devices[wdn])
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


def _binary_sensor_errors(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.get_records("setup")
        if record.name == "custom_components.lennoxs30.binary_sensor" and record.levelno == logging.ERROR
    ]


@pytest.mark.parametrize(
    "lennox_messages",
    [_messages_with_ble_updates((512, _remove_ble_inputs(4057)), (513, _remove_ble_inputs(4056)))],
    ids=["missing_status_and_input"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_binary_sensor_missing_inputs(entity_registry: er.EntityRegistry, caplog: pytest.LogCaptureFixture) -> None:
    """BLE binary sensors whose input or status is missing are logged and skipped, the comm status sensors are still registered."""
    errors = _binary_sensor_errors(caplog)
    assert len(errors) == 2
    assert "Master Bedroom" in errors[0]
    assert "4057" in errors[0]
    assert "status_id" in errors[0]
    assert "Basement" in errors[1]
    assert "4056" in errors[1]
    assert "input_id" in errors[1]

    assert entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, "HD21212121_BLE_COMMSTATUS_512") is not None
    assert entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, "HD21212121_BLE_COMMSTATUS_513") is not None


@pytest.mark.parametrize(
    "lennox_messages",
    [_messages_with_ble_updates((513, _set_ble_model_number("SOME_NEW_DEVICE")))],
    ids=["basement_unknown_model"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_binary_sensor_unknown_model(
    entity_registry: er.EntityRegistry, caplog: pytest.LogCaptureFixture, lennox_config_entry: MockConfigEntry
) -> None:
    """A BLE device with an unknown model number is logged and gets no BLE binary sensors."""
    errors = _binary_sensor_errors(caplog)
    assert len(errors) == 1
    assert "Basement" in errors[0]
    assert "SOME_NEW_DEVICE" in errors[0]

    unique_ids = {entry.unique_id for entry in er.async_entries_for_config_entry(entity_registry, lennox_config_entry.entry_id)}
    assert not [unique_id for unique_id in unique_ids if unique_id.startswith("HD21212121_BLE_513_")]
    assert "HD21212121_BLE_COMMSTATUS_513" in unique_ids


@pytest.mark.parametrize("lennox_messages", [lennox_messages_with_repeater()], ids=["repeater_22v26"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_22v26_repeater_binary_sensors(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, caplog: pytest.LogCaptureFixture
) -> None:
    """The 22V26 repeater gets its comm status and alarm/device state binary sensors, all on."""
    assert not _binary_sensor_errors(caplog)
    for unique_id in ("HD21212121_BLE_COMMSTATUS_640", "HD21212121_BLE_640_4001", "HD21212121_BLE_640_4002"):
        entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, unique_id)
        assert entity_id is not None
        assert hass.states.get(entity_id).state == STATE_ON


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_binary_sensors_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the binary sensor entities created for a local S30."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
