"""Tests the zone emergency heat mode select."""

from unittest.mock import patch

from lennoxs30api.s30api_async import (
    LENNOX_HVAC_COOL,
    LENNOX_HVAC_EMERGENCY_HEAT,
    LENNOX_HVAC_HEAT,
    LENNOX_HVAC_HEAT_COOL,
    LENNOX_HVAC_OFF,
    LENNOX_ZONING_MODE_CENTRAL,
    lennox_zone,
)
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.climate.const import HVACMode
from homeassistant.components.select import ATTR_OPTION, DOMAIN as SELECT_DOMAIN, SERVICE_SELECT_OPTION
from homeassistant.const import STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LOCAL_SYSTEM_ID, LOCAL_SYSTEM_MESSAGE_FILES, LennoxMessageSender, loadfile
from tests.ha_compat import TargetKey

ZONE_0_MODE_SELECT = "HD21212121_0_T_ZONE_MODE_SELECT"
ZONE_1_MODE_SELECT = "HD21212121_1_T_ZONE_MODE_SELECT"


@pytest.fixture(name="platform_select", autouse=True)
def platform_select_fixture():
    """Only load the select platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SELECT]):
        yield


def _messages_with(*data: dict) -> list[dict]:
    """Return the default system messages followed by messages carrying the given data."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    messages.extend({"SenderID": LOCAL_SYSTEM_ID, "MessageType": "PropertyChange", "Data": d} for d in data)
    return messages


def _zone_config(zone_id: int, **config: bool) -> dict:
    """Return a message overriding the given zone config options."""
    return {"zones": [{"id": zone_id, "config": config}]}


# The zone mode select is only created for an active zone with emergency heat, so zone 0 opts in.
ZONE_0_ALL_MODES = _messages_with(_zone_config(0, heatingOption=True, coolingOption=True, emergencyHeatingOption=True))


@pytest.mark.parametrize(
    ("system_mode", "expected"),
    [
        (LENNOX_HVAC_COOL, LENNOX_HVAC_COOL),
        (LENNOX_HVAC_HEAT, LENNOX_HVAC_HEAT),
        (LENNOX_HVAC_HEAT_COOL, HVACMode.HEAT_COOL),
        (LENNOX_HVAC_OFF, LENNOX_HVAC_OFF),
        (LENNOX_HVAC_EMERGENCY_HEAT, LENNOX_HVAC_EMERGENCY_HEAT),
    ],
    ids=["cool", "heat", "heat_cool", "off", "emergency_heat"],
)
@pytest.mark.parametrize("lennox_messages", [ZONE_0_ALL_MODES])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_mode_state_follows_zone_system_mode(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    system_mode: str,
    expected: str,
) -> None:
    """The select shows the zone's system mode, with Lennox heat and cool shown as HA heat_cool."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, ZONE_0_MODE_SELECT)
    assert entity_id is not None

    await send_lennox_message({"zones": [{"id": 0, "status": {"period": {"systemMode": system_mode}}}]})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (
            _messages_with(_zone_config(0, heatingOption=True, coolingOption=False, emergencyHeatingOption=True)),
            {HVACMode.OFF, HVACMode.HEAT, LENNOX_HVAC_EMERGENCY_HEAT},
        ),
        (
            _messages_with(_zone_config(0, heatingOption=False, coolingOption=True, emergencyHeatingOption=True)),
            {HVACMode.OFF, HVACMode.COOL, LENNOX_HVAC_EMERGENCY_HEAT},
        ),
        (
            _messages_with(_zone_config(0, heatingOption=True, coolingOption=True, emergencyHeatingOption=True)),
            {HVACMode.OFF, HVACMode.HEAT, HVACMode.COOL, HVACMode.HEAT_COOL, LENNOX_HVAC_EMERGENCY_HEAT},
        ),
        (
            _messages_with(_zone_config(0, heatingOption=False, coolingOption=False, emergencyHeatingOption=True)),
            {HVACMode.OFF, LENNOX_HVAC_EMERGENCY_HEAT},
        ),
    ],
    ids=["heat", "cool", "heat_cool", "emergency_only"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_mode_options_follow_zone_config(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    expected: set[str],
) -> None:
    """The options reflect the heating and cooling options the zone supports."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, ZONE_0_MODE_SELECT)

    state = hass.states.get(entity_id)
    assert state is not None
    assert set(state.attributes["options"]) == expected


@pytest.mark.parametrize(
    ("option", "lennox_mode"),
    [
        (HVACMode.HEAT, LENNOX_HVAC_HEAT),
        (HVACMode.HEAT_COOL, LENNOX_HVAC_HEAT_COOL),
        (HVACMode.OFF, LENNOX_HVAC_OFF),
        (LENNOX_HVAC_EMERGENCY_HEAT, LENNOX_HVAC_EMERGENCY_HEAT),
    ],
    ids=["heat", "heat_cool", "off", "emergency_heat"],
)
@pytest.mark.parametrize("lennox_messages", [ZONE_0_ALL_MODES])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_mode_select_option_sends_command(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    option: str,
    lennox_mode: str,
) -> None:
    """Selecting an option sends the matching Lennox mode to the zone, with HA heat_cool mapped to Lennox heat and cool."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, ZONE_0_MODE_SELECT)

    with patch.object(lennox_zone, "setHVACMode") as set_hvac_mode:
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, ATTR_OPTION: option},
            blocking=True,
        )

    set_hvac_mode.assert_awaited_once_with(lennox_mode)


@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.parametrize("lennox_messages", [ZONE_0_ALL_MODES])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_mode_select_option_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending the mode command are raised as HomeAssistantError naming the select."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, ZONE_0_MODE_SELECT)

    with patch.object(lennox_zone, "setHVACMode", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, ATTR_OPTION: HVACMode.HEAT},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)
    assert "hvac_mode" in str(excinfo.value)


@pytest.mark.parametrize("lennox_messages", [_messages_with(_zone_config(1, emergencyHeatingOption=True))])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_mode_select_disabled_when_zoning_central(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """Zone 1 is disabled in central mode, so it offers no options and cannot be set."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, ZONE_1_MODE_SELECT)
    assert entity_id is not None
    before = hass.states.get(entity_id)
    assert before is not None
    assert before.attributes["options"] != []

    await send_lennox_message({"system": {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes["options"] == []

    with patch.object(lennox_zone, "setHVACMode") as set_hvac_mode, pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, ATTR_OPTION: HVACMode.HEAT},
            blocking=True,
        )

    set_hvac_mode.assert_not_awaited()
