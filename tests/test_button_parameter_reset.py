"""Tests the equipment parameter reset button."""

from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest
from pytest_homeassistant.common import async_fire_time_changed

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import LENNOX_DOMAIN
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.const import Platform, TargetKey
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.entity import EntityCategory

PARAMETER_RESET_UNIQUE_ID = "HD21212121_BUT_PR_3"
PARAMETER_SAFETY_UNIQUE_ID = "HD21212121_SW_PAR_SAFE"
ZONING_CONTROLLER_EQUIPMENT_ID = 3


@pytest.fixture(name="platform_button", autouse=True)
def platform_button_fixture():
    """Only load the button and switch platforms, the switch is needed to turn parameter safety off."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BUTTON, Platform.SWITCH]):
        yield


async def _fire_parameter_safety_rearm(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Advance past the re-arm delay so the safety switch timer started by turning it off does not linger."""
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_reset_registered(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, device_registry: dr.DeviceRegistry
) -> None:
    """The reset button is a config entity attached to the zoning controller device."""
    entity_id = entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, PARAMETER_RESET_UNIQUE_ID)
    assert entity_id is not None
    assert hass.states.get(entity_id) is not None

    entry = entity_registry.async_get(entity_id)
    assert entry.entity_category == EntityCategory.CONFIG

    device = device_registry.async_get(entry.device_id)
    assert device is not None
    assert any(identifier[0] == LENNOX_DOMAIN for identifier in device.identifiers)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_reset_press_sends_reset(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Pressing the button with the parameter safety switch off resets the zoning controller parameters."""
    entity_id = entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, PARAMETER_RESET_UNIQUE_ID)
    safety_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    await hass.services.async_call(SWITCH_DOMAIN, SwitchService.TURN_OFF, {TargetKey.ENTITY_ID: safety_id}, blocking=True)

    with patch.object(lennox_system, "reset_equipment_parameters") as reset:
        await hass.services.async_call(BUTTON_DOMAIN, SERVICE_PRESS, {TargetKey.ENTITY_ID: entity_id}, blocking=True)
        reset.assert_awaited_once_with(ZONING_CONTROLLER_EQUIPMENT_ID)

    await _fire_parameter_safety_rearm(hass, freezer)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_reset_blocked_by_safety(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """The parameter safety switch starts on, so pressing the reset button raises and sends nothing."""
    entity_id = entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, PARAMETER_RESET_UNIQUE_ID)

    with patch.object(lennox_system, "reset_equipment_parameters") as reset, pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(BUTTON_DOMAIN, SERVICE_PRESS, {TargetKey.ENTITY_ID: entity_id}, blocking=True)

    reset.assert_not_called()
    assert "Unable to parameter reset" in str(excinfo.value)
    assert "safety switch is on" in str(excinfo.value)
    assert "parameter_reset" in str(excinfo.value)


@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_reset_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending the reset command are raised as HomeAssistantError naming the button."""
    entity_id = entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, PARAMETER_RESET_UNIQUE_ID)
    safety_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    await hass.services.async_call(SWITCH_DOMAIN, SwitchService.TURN_OFF, {TargetKey.ENTITY_ID: safety_id}, blocking=True)

    with patch.object(lennox_system, "reset_equipment_parameters", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(BUTTON_DOMAIN, SERVICE_PRESS, {TargetKey.ENTITY_ID: entity_id}, blocking=True)

    assert expected_message in str(excinfo.value)
    assert "parameter_reset" in str(excinfo.value)
    await _fire_parameter_safety_rearm(hass, freezer)
