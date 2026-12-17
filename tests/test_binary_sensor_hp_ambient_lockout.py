"""Tests for the heat pump low ambient lockout binary sensor."""

from unittest.mock import patch

from lennoxs30api.lennox_errors import LennoxErrorCodes
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from tests.conftest import LennoxMessageSender, lennox_messages_heat_pump

UNIQUE_ID = "HD21212121_HP_LOW_AMB_LO"
LOW_AMBIENT_LOCKOUT_CODE = LennoxErrorCodes.lx_alarm_id_Low_Ambient_HP_Heat_Lockout.value


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


@pytest.fixture(name="lennox_messages")
def lennox_messages_heat_pump_fixture() -> list[dict]:
    """The low ambient lockout sensor is only created for a heat pump."""
    return lennox_messages_heat_pump()


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_hp_low_ambient_lockout_registered(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """The lockout sensor is off when no lockout alert is active and belongs to the system device."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF

    entity_entry = entity_registry.async_get(entity_id)
    assert entity_entry is not None
    device = device_registry.async_get(entity_entry.device_id)
    assert device is not None
    assert (DOMAIN, "HD21212121") in device.identifiers


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_hp_low_ambient_lockout_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The lockout sensor turns on and off as the S30 reports the lockout alert becoming active and cleared."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"alerts": {"active": [{"alert": {"code": LOW_AMBIENT_LOCKOUT_CODE, "isStillActive": True}}]}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON

    await send_lennox_message({"alerts": {"active": [{"alert": {"code": LOW_AMBIENT_LOCKOUT_CODE, "isStillActive": False}}]}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF
