"""Tests the circulate time number."""

from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_CIRCULATE_TIME_MAX, LENNOX_CIRCULATE_TIME_MIN, lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.const import PERCENTAGE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender
from tests.ha_compat import TargetKey

CIRCULATE_TIME_UNIQUE_ID = "HD21212121_CIRC_TIME"


@pytest.fixture(name="platform_number", autouse=True)
def platform_number_fixture():
    """Only load the number platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.NUMBER]):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_circulate_time_state(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The entity reports the system circulate time with its range, step and unit."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CIRCULATE_TIME_UNIQUE_ID)
    state = hass.states.get(entity_id)

    assert state.state == "37"
    assert state.attributes["unit_of_measurement"] == PERCENTAGE
    assert state.attributes["min"] == LENNOX_CIRCULATE_TIME_MIN
    assert state.attributes["max"] == LENNOX_CIRCULATE_TIME_MAX
    assert state.attributes["step"] == 1.0


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_circulate_time_set_value(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Setting the number sends the circulate time to the system."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CIRCULATE_TIME_UNIQUE_ID)

    with patch.object(lennox_system, "set_circulateTime") as set_circulateTime:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 22},
            blocking=True,
        )
        set_circulateTime.assert_awaited_once_with(22.0)


@pytest.mark.usefixtures("load_lennox_config_entry")
@pytest.mark.parametrize(
    ("side_effect", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
)
async def test_circulate_time_set_value_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    side_effect: Exception,
    expected_message: str,
) -> None:
    """S30 and unexpected errors are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CIRCULATE_TIME_UNIQUE_ID)

    with (
        patch.object(lennox_system, "set_circulateTime", side_effect=side_effect),
        pytest.raises(HomeAssistantError, match=expected_message),
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 22},
            blocking=True,
        )


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_circulate_time_updates_from_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """A circulate time update from the S30 is reflected in the entity state."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CIRCULATE_TIME_UNIQUE_ID)

    await send_lennox_message({"system": {"config": {"circulateTime": 40}}})

    assert hass.states.get(entity_id).state == "40"
