"""Tests the ventilation mode select."""

from unittest.mock import patch

from lennoxs30api.s30api_async import (
    LENNOX_VENTILATION_CONTROL_MODE_TIMED,
    LENNOX_VENTILATION_MODE_INSTALLER,
    LENNOX_VENTILATION_MODE_OFF,
    LENNOX_VENTILATION_MODE_ON,
    lennox_system,
)
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN, SERVICE_SELECT_OPTION
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender
from tests.ha_compat import TargetKey

VENTILATION_MODE_SELECT = "HD21212121_VENT_SELECT"


@pytest.fixture(name="platform_select", autouse=True)
def platform_select_fixture():
    """Only load the select platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SELECT]):
        yield


@pytest.mark.parametrize(
    "mode",
    [LENNOX_VENTILATION_MODE_ON, LENNOX_VENTILATION_MODE_OFF, LENNOX_VENTILATION_MODE_INSTALLER],
    ids=["on", "off", "installer"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_mode_follows_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    mode: str,
) -> None:
    """The select shows the ventilation mode reported by the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, VENTILATION_MODE_SELECT)

    await send_lennox_message({"system": {"config": {"ventilationMode": mode}}})

    assert hass.states.get(entity_id).state == mode


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_installer_settings_follow_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The installer settings attribute shows the ventilation control mode reported by the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, VENTILATION_MODE_SELECT)

    await send_lennox_message({"system": {"config": {"options": {"ventilation": {"controlMode": LENNOX_VENTILATION_CONTROL_MODE_TIMED}}}}})

    assert hass.states.get(entity_id).attributes["installer_settings"] == LENNOX_VENTILATION_CONTROL_MODE_TIMED


@pytest.mark.parametrize(
    ("option", "command"),
    [
        (LENNOX_VENTILATION_MODE_ON, "ventilation_on"),
        (LENNOX_VENTILATION_MODE_OFF, "ventilation_off"),
        (LENNOX_VENTILATION_MODE_INSTALLER, "ventilation_installer"),
    ],
    ids=["on", "off", "installer"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_select_option_sends_command(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    option: str,
    command: str,
) -> None:
    """Selecting a ventilation mode sends the matching command to the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, VENTILATION_MODE_SELECT)

    with patch.object(lennox_system, command) as send_command:
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, "option": option},
            blocking=True,
        )

    send_command.assert_awaited_once_with()


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_select_option_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """A failure sending the ventilation command is raised as HomeAssistantError naming the mode."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, VENTILATION_MODE_SELECT)

    with (
        patch.object(lennox_system, "ventilation_on", side_effect=Exception("This is the error")),
        pytest.raises(HomeAssistantError) as excinfo,
    ):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, "option": LENNOX_VENTILATION_MODE_ON},
            blocking=True,
        )

    assert "This is the error" in str(excinfo.value)
    assert "unexpected exception" in str(excinfo.value)
