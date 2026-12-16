"""Tests for the BLE device comm status binary sensor."""

from unittest.mock import patch

from custom_components.lennoxs30 import DOMAIN
from lennoxs30api.s30api_async import LENNOX_BLE_COMMSTATUS_AVAILABLE
import pytest

from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from tests.conftest import LennoxMessageSender

UNIQUE_ID = "HD21212121_BLE_COMMSTATUS_513"
BLE_DEVICE_IDENTIFIER = "HD21212121_ble_513"
BLE_ID = 513


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


def ble_comm_status_message(comm_status: str) -> dict:
    """PropertyChange data reporting the comm status of the BLE device."""
    return {"ble": {"devices": [{"device": {"wdn": BLE_ID, "devStatus": {"commStatus": comm_status}}}]}}


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_commstatus_registered(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """The comm status sensor is on when the BLE device reports an active comm status and belongs to the BLE device."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["commStatus"] == LENNOX_BLE_COMMSTATUS_AVAILABLE

    entity_entry = entity_registry.async_get(entity_id)
    assert entity_entry is not None
    assert entity_entry.entity_category == EntityCategory.DIAGNOSTIC
    device = device_registry.async_get(entity_entry.device_id)
    assert device is not None
    assert (DOMAIN, BLE_DEVICE_IDENTIFIER) in device.identifiers


@pytest.mark.usefixtures("load_lennox_config_entry")
@pytest.mark.parametrize("comm_status", ["offline", "BAD_STATUS"])
async def test_ble_commstatus_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    comm_status: str,
) -> None:
    """The comm status sensor is off while the BLE device reports a status other than active, and on again when it recovers."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message(ble_comm_status_message(comm_status))
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.attributes["commStatus"] == comm_status

    await send_lennox_message(ble_comm_status_message(LENNOX_BLE_COMMSTATUS_AVAILABLE))
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["commStatus"] == LENNOX_BLE_COMMSTATUS_AVAILABLE
