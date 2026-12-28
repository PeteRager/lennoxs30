"""Tests the dehumidification mode select."""

from unittest.mock import patch

from lennoxs30api.s30api_async import (
    LENNOX_DEHUMIDIFICATION_MODE_AUTO,
    LENNOX_DEHUMIDIFICATION_MODE_HIGH,
    LENNOX_DEHUMIDIFICATION_MODE_MEDIUM,
    lennox_system,
)
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.select import ATTR_OPTION, DOMAIN as SELECT_DOMAIN, SERVICE_SELECT_OPTION
from homeassistant.const import STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender
from tests.ha_compat import TargetKey

DEHUMIDIFICATION_MODE_SELECT = "HD21212121_DHMS"


@pytest.fixture(name="platform_select", autouse=True)
def platform_select_fixture():
    """Only load the select platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SELECT]):
        yield


@pytest.mark.parametrize(
    ("lennox_mode", "expected"),
    [
        (LENNOX_DEHUMIDIFICATION_MODE_AUTO, "climate IQ"),
        (LENNOX_DEHUMIDIFICATION_MODE_HIGH, "max"),
        (LENNOX_DEHUMIDIFICATION_MODE_MEDIUM, "normal"),
        ("UNKNOWN MODE", STATE_UNKNOWN),
    ],
    ids=["climate_iq", "max", "normal", "unknown"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_current_option_follows_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    lennox_mode: str,
    expected: str,
) -> None:
    """The select shows the option matching the dehumidification mode reported by the S30, unknown modes show unknown."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, DEHUMIDIFICATION_MODE_SELECT)

    await send_lennox_message({"system": {"config": {"dehumidificationMode": lennox_mode}}})

    assert hass.states.get(entity_id).state == expected


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_options(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """The select offers normal, max and climate IQ."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, DEHUMIDIFICATION_MODE_SELECT)

    assert set(hass.states.get(entity_id).attributes["options"]) == {"normal", "max", "climate IQ"}


@pytest.mark.parametrize(
    ("option", "lennox_mode"),
    [
        ("climate IQ", LENNOX_DEHUMIDIFICATION_MODE_AUTO),
        ("max", LENNOX_DEHUMIDIFICATION_MODE_HIGH),
        ("normal", LENNOX_DEHUMIDIFICATION_MODE_MEDIUM),
    ],
    ids=["climate_iq", "max", "normal"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_select_option_sends_command(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    option: str,
    lennox_mode: str,
) -> None:
    """Selecting an option sends the matching Lennox dehumidification mode to the system."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, DEHUMIDIFICATION_MODE_SELECT)

    with patch.object(lennox_system, "set_dehumidificationMode") as set_mode:
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, ATTR_OPTION: option},
            blocking=True,
        )

    set_mode.assert_awaited_once_with(lennox_mode)


@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_select_option_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending the dehumidification mode command are raised as HomeAssistantError naming the select."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, DEHUMIDIFICATION_MODE_SELECT)

    with patch.object(lennox_system, "set_dehumidificationMode", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, ATTR_OPTION: "normal"},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)
    assert "_dehumidification_mode" in str(excinfo.value)
