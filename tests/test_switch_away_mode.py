"""Tests for the manual away mode and smart away enable switches."""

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

MANUAL_AWAY_MODE_UNIQUE_ID = "HD21212121_SW_MA"
SMART_AWAY_ENABLE_UNIQUE_ID = "HD21212121_SW_SAE"


@pytest.fixture(name="platform_switch", autouse=True)
def platform_switch_fixture():
    """Only load the switch platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SWITCH]):
        yield


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, STATE_ON), (False, STATE_OFF)],
    ids=["on", "off"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_manual_away_mode_state_follows_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    value: bool,
    expected: str,
) -> None:
    """The switch reflects the manual away mode the S30 reports."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, MANUAL_AWAY_MODE_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"occupancy": {"manualAway": value}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, STATE_ON), (False, STATE_OFF)],
    ids=["on", "off"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_smart_away_enable_state_follows_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    value: bool,
    expected: str,
) -> None:
    """The switch reflects the smart away enabled setting the S30 reports."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, SMART_AWAY_ENABLE_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"occupancy": {"smartAway": {"config": {"enabled": value}}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected


@pytest.mark.parametrize(
    ("service", "expected_mode"),
    [(SwitchService.TURN_ON, True), (SwitchService.TURN_OFF, False)],
    ids=["turn_on", "turn_off"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_manual_away_mode_turn_on_off(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    service: SwitchService,
    expected_mode: bool,
) -> None:
    """Turning the switch on or off sets manual away mode to the matching value."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, MANUAL_AWAY_MODE_UNIQUE_ID)

    with patch.object(lennox_system, "set_manual_away_mode") as command:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )
        command.assert_awaited_once_with(expected_mode)


@pytest.mark.parametrize(
    ("service", "expected_mode"),
    [(SwitchService.TURN_ON, True), (SwitchService.TURN_OFF, False)],
    ids=["turn_on", "turn_off"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_smart_away_enable_turn_on_off(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    service: SwitchService,
    expected_mode: bool,
) -> None:
    """Turning the switch on or off enables or disables smart away to match."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, SMART_AWAY_ENABLE_UNIQUE_ID)

    with patch.object(lennox_system, "enable_smart_away") as command:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )
        command.assert_awaited_once_with(mode=expected_mode)


@pytest.mark.parametrize(
    ("service", "method"),
    [(SwitchService.TURN_ON, "set_manual_away_mode"), (SwitchService.TURN_OFF, "set_manual_away_mode")],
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
async def test_manual_away_mode_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    service: SwitchService,
    method: str,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures setting manual away mode are raised as HomeAssistantError naming the switch."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, MANUAL_AWAY_MODE_UNIQUE_ID)

    with patch.object(lennox_system, method, side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)
    assert "_manual_away_mode" in str(excinfo.value)


@pytest.mark.parametrize(
    ("service", "method"),
    [(SwitchService.TURN_ON, "enable_smart_away"), (SwitchService.TURN_OFF, "enable_smart_away")],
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
async def test_smart_away_enable_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    service: SwitchService,
    method: str,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures enabling or disabling smart away are raised as HomeAssistantError naming the switch."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, SMART_AWAY_ENABLE_UNIQUE_ID)

    with patch.object(lennox_system, method, side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)
    assert "_smart_away_enable" in str(excinfo.value)
