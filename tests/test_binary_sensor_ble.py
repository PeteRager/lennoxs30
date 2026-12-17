"""Tests the BLE occupancy binary sensor."""

from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_BLE_COMMSTATUS_AVAILABLE, LENNOX_BLE_STATUS_INPUT_AVAILABLE
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender

UNIQUE_ID = "HD21212121_BLE_513_4056"
BLE_ID = 513
OCCUPANCY_INPUT_ID = 4056
OCCUPANCY_STATUS_INPUT_ID = 4057


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


def ble_device_message(comm_status: str = LENNOX_BLE_COMMSTATUS_AVAILABLE, inputs: dict[int, str] | None = None) -> dict:
    """PropertyChange data updating the BLE device's comm status and/or input values."""
    # The library only reads inputsStatus when commStatus is present in the same devStatus.
    dev_status: dict = {"commStatus": comm_status}
    if inputs:
        dev_status["inputsStatus"] = [{"status": {"vid": vid, "values": [{"value": value}]}} for vid, value in inputs.items()]
    return {"ble": {"devices": [{"device": {"wdn": BLE_ID, "devStatus": dev_status}}]}}


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_occupancy_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The occupancy sensor follows the BLE occupancy input."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message(ble_device_message(inputs={OCCUPANCY_INPUT_ID: "1"}))
    assert hass.states.get(entity_id).state == STATE_ON

    await send_lennox_message(ble_device_message(inputs={OCCUPANCY_INPUT_ID: "0"}))
    assert hass.states.get(entity_id).state == STATE_OFF


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_occupancy_availability(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The occupancy sensor is unavailable while the BLE device comm status or the status input is not available."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message(ble_device_message(inputs={OCCUPANCY_INPUT_ID: "1"}))
    assert hass.states.get(entity_id).state == STATE_ON

    await send_lennox_message(ble_device_message(comm_status="unavailable"))
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    await send_lennox_message(ble_device_message(comm_status=LENNOX_BLE_COMMSTATUS_AVAILABLE))
    assert hass.states.get(entity_id).state == STATE_ON

    await send_lennox_message(ble_device_message(inputs={OCCUPANCY_STATUS_INPUT_ID: "1"}))
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE
    await send_lennox_message(ble_device_message(inputs={OCCUPANCY_STATUS_INPUT_ID: LENNOX_BLE_STATUS_INPUT_AVAILABLE}))
    assert hass.states.get(entity_id).state == STATE_ON
