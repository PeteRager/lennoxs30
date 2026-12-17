"""Tests for the wifi RSSI sensor."""

from unittest.mock import patch

import pytest
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender, lennox_messages_with_files


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize(
    "lennox_messages",
    [lennox_messages_with_files("wifi_interface_status.json")],
    ids=["wifi_interface_status"],
)
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_wifi_rssi_attributes(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """The wifi RSSI sensor reports the signal strength and the connection details."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_WIFI_RSSI")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "-68"
    assert dict(state.attributes) == snapshot


@pytest.mark.parametrize(
    "lennox_messages",
    [lennox_messages_with_files("wifi_interface_status.json")],
    ids=["wifi_interface_status"],
)
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
@pytest.mark.parametrize(
    ("status", "expected_state", "expected_attributes"),
    [
        ({"rssi": -60}, "-60", {}),
        ({"ssid": "newSSID"}, "-68", {"ssid": "newSSID"}),
        ({"ip": "1.1.1.1"}, "-68", {"ip": "1.1.1.1"}),
    ],
    ids=["rssi", "ssid", "ip"],
)
async def test_wifi_rssi_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    status: dict,
    expected_state: str,
    expected_attributes: dict,
) -> None:
    """The wifi RSSI sensor updates when the S30 reports new interface status."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_WIFI_RSSI")
    assert entity_id is not None

    await send_lennox_message({"interfaces": [{"Info": {"status": status}}]})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected_state
    for key, value in expected_attributes.items():
        assert state.attributes[key] == value
