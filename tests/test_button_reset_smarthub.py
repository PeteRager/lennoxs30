"""Tests the reset smart hub button."""

from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import fire_parameter_safety_rearm
from tests.ha_compat import TargetKey

RESET_SMART_HUB_UNIQUE_ID = "HD21212121_RESET_SMART_HUB"
PARAMETER_SAFETY_UNIQUE_ID = "HD21212121_SW_PAR_SAFE"


@pytest.fixture(name="platform_button", autouse=True)
def platform_button_fixture():
    """Only load the button and switch platforms, the switch is needed to turn parameter safety off."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BUTTON, Platform.SWITCH]):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_reset_smarthub_press_resets_controller(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Pressing the button with the parameter safety switch off resets the smart controller."""
    entity_id = entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, RESET_SMART_HUB_UNIQUE_ID)
    safety_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    await hass.services.async_call(SWITCH_DOMAIN, SwitchService.TURN_OFF, {TargetKey.ENTITY_ID: safety_id}, blocking=True)

    with patch.object(lennox_system, "reset_smart_controller") as reset_smart_controller:
        await hass.services.async_call(BUTTON_DOMAIN, SERVICE_PRESS, {TargetKey.ENTITY_ID: entity_id}, blocking=True)
        reset_smart_controller.assert_awaited_once_with()

    await fire_parameter_safety_rearm(hass, freezer)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_reset_smarthub_blocked_by_safety(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """The parameter safety switch starts on, so pressing the button raises and sends nothing."""
    entity_id = entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, RESET_SMART_HUB_UNIQUE_ID)

    with patch.object(lennox_system, "reset_smart_controller") as reset_smart_controller, pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(BUTTON_DOMAIN, SERVICE_PRESS, {TargetKey.ENTITY_ID: entity_id}, blocking=True)

    reset_smart_controller.assert_not_called()
    assert "Unable to reset controller" in str(excinfo.value)
    assert "safety switch is on" in str(excinfo.value)
    assert entity_id in str(excinfo.value)


@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_reset_smarthub_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending the smart controller reset are raised as HomeAssistantError naming the button."""
    entity_id = entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, RESET_SMART_HUB_UNIQUE_ID)
    safety_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    await hass.services.async_call(SWITCH_DOMAIN, SwitchService.TURN_OFF, {TargetKey.ENTITY_ID: safety_id}, blocking=True)

    with patch.object(lennox_system, "reset_smart_controller", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(BUTTON_DOMAIN, SERVICE_PRESS, {TargetKey.ENTITY_ID: entity_id}, blocking=True)

    assert expected_message in str(excinfo.value)
    assert entity_id in str(excinfo.value)
    await fire_parameter_safety_rearm(hass, freezer)
