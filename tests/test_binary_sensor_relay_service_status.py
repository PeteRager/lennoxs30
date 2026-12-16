"""Tests for the relay server status binary sensor, which follows whether the S30 is connected to the relay server."""

from unittest.mock import patch

from custom_components.lennoxs30 import DOMAIN
import pytest

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from tests.conftest import LennoxMessageSender

UNIQUE_ID = "HD21212121_REL_STAT"


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_relay_service_status_registered(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """The relay server status sensor is unavailable until the S30 reports its relay server connection and belongs to the system device."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE
    assert state.attributes["device_class"] == "connectivity"

    entity_entry = entity_registry.async_get(entity_id)
    assert entity_entry is not None
    assert entity_entry.entity_category == "diagnostic"
    device = device_registry.async_get(entity_entry.device_id)
    assert device is not None
    assert (DOMAIN, "HD21212121") in device.identifiers


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_relay_service_status_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The relay server status sensor follows the S30 relay server connection and is unavailable when it is unknown."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"rgw": {"status": {"relayServerConnected": True}}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON

    await send_lennox_message({"rgw": {"status": {"relayServerConnected": False}}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF

    await send_lennox_message({"rgw": {"status": {"relayServerConnected": None}}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE

    await send_lennox_message({"rgw": {"status": {"relayServerConnected": False}}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
