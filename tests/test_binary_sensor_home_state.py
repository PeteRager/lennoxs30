"""Tests for the home state binary sensor."""

from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_SA_SETPOINT_STATE_AWAY, LENNOX_SA_SETPOINT_STATE_HOME, LENNOX_SA_STATE_ENABLED_ACTIVE
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender

UNIQUE_ID = "HD21212121_HS"


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_home_state_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The home state sensor is off while manual or smart away is active, and on when the system is home."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"occupancy": {"manualAway": False}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["manual_away"] is False

    await send_lennox_message({"occupancy": {"manualAway": True}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.attributes["manual_away"] is True

    await send_lennox_message({"occupancy": {"manualAway": False}})
    await send_lennox_message(
        {
            "occupancy": {
                "smartAway": {
                    "config": {"enabled": True, "reset": False, "cancel": False},
                    "status": {"state": LENNOX_SA_STATE_ENABLED_ACTIVE, "setpointState": LENNOX_SA_SETPOINT_STATE_AWAY},
                }
            }
        }
    )
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
    assert state.attributes["smart_away"] is True
    assert state.attributes["smart_away_enabled"] is True
    assert state.attributes["smart_away_state"] == LENNOX_SA_STATE_ENABLED_ACTIVE
    assert state.attributes["smart_away_setpoint_state"] == LENNOX_SA_SETPOINT_STATE_AWAY

    await send_lennox_message({"occupancy": {"smartAway": {"status": {"setpointState": LENNOX_SA_SETPOINT_STATE_HOME}}}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["smart_away"] is False
    assert state.attributes["smart_away_setpoint_state"] == LENNOX_SA_SETPOINT_STATE_HOME
