"""Tests for the zoning enable switch."""

from unittest.mock import patch

from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender
from tests.ha_compat import TargetKey

ZONING_SWITCH_UNIQUE_ID = "HD21212121_SW_ZE"


@pytest.fixture(name="platform_switch", autouse=True)
def platform_switch_fixture():
    """Only load the switch platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SWITCH]):
        yield


@pytest.mark.parametrize(
    ("central_mode", "expected"),
    [(False, STATE_ON), (True, STATE_OFF)],
    ids=["zoning_enabled", "central_mode"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zoning_state_follows_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    central_mode: bool,
    expected: str,
) -> None:
    """Zoning is enabled when central mode is off, so the switch is on."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, ZONING_SWITCH_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"system": {"config": {"centralMode": central_mode}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected


@pytest.mark.parametrize(
    ("service", "method"),
    [(SwitchService.TURN_ON, "centralMode_off"), (SwitchService.TURN_OFF, "centralMode_on")],
    ids=["turn_on", "turn_off"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zoning_turn_on_off(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    service: SwitchService,
    method: str,
) -> None:
    """Turning the switch on or off sends the matching central mode command to the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, ZONING_SWITCH_UNIQUE_ID)

    with patch.object(lennox_system, method) as command:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )
        command.assert_awaited_once()


@pytest.mark.parametrize(
    ("service", "method"),
    [(SwitchService.TURN_ON, "centralMode_off"), (SwitchService.TURN_OFF, "centralMode_on")],
    ids=["turn_on", "turn_off"],
)
@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zoning_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    service: SwitchService,
    method: str,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending the central mode command are raised as HomeAssistantError naming the switch."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, ZONING_SWITCH_UNIQUE_ID)

    with patch.object(lennox_system, method, side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)
    assert "_zoning_enable" in str(excinfo.value)
