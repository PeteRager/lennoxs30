"""Test Sensor Alert."""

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
    [lennox_messages_with_files("alert_lockouts_2_active.json")],
    ids=["alert_lockouts_2_active"],
)
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_active_alerts_sensor_new(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
) -> None:
    """Test the active alerts sensor attributes after two lockout alerts are received."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_ACTIVE_ALERTS")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state.state == "2"
    assert dict(state.attributes) == snapshot


@pytest.mark.parametrize(
    "lennox_messages",
    [lennox_messages_with_files("alert_lockouts_2_active.json")],
    ids=["alert_lockouts_2_active"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
@pytest.mark.parametrize(
    ("data", "expected_state", "expected_attributes"),
    [
        ({"alerts": {"active": []}}, "0", {}),
        ({"alerts": {"meta": {"numClearedAlerts": 2}}}, "2", {"alerts_num_cleared": 2}),
        ({"alerts": {"meta": {"lastClearedAlertId": 19}}}, "2", {"alerts_last_cleared_id": 19}),
    ],
    ids=["active_cleared", "num_cleared", "last_cleared_id"],
)
async def test_active_alerts_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    data: dict,
    expected_state: str,
    expected_attributes: dict,
) -> None:
    """The active alerts sensor updates when the S30 reports alert changes."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_ACTIVE_ALERTS")
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "2"

    await send_lennox_message(data)

    state = hass.states.get(entity_id)
    assert state.state == expected_state
    for attribute, value in expected_attributes.items():
        assert state.attributes[attribute] == value
