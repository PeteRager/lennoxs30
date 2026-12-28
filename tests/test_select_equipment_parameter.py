"""Tests the equipment parameter select, parameter 130 (Smooth Setback Recovery) on equipment 0."""

import logging
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.select import DOMAIN as SELECT_DOMAIN, SERVICE_SELECT_OPTION
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender, fire_parameter_safety_rearm
from tests.ha_compat import TargetKey

EQUIPMENT_PARAMETER_SELECT = "HD21212121_EPS_0_130"
PARAMETER_SAFETY_UNIQUE_ID = "HD21212121_SW_PAR_SAFE"


@pytest.fixture(name="platform_select", autouse=True)
def platform_select_fixture():
    """Only load the select and switch platforms, the switch is needed to turn parameter safety off."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SELECT, Platform.SWITCH]):
        yield


def _parameter_130_update(**parameter: str | bool) -> dict:
    """Return a PropertyChange payload updating parameter 130 on equipment 0."""
    return {"equipments": [{"id": 0, "equipment": {"parameters": [{"parameter": {"pid": 130, **parameter}}]}}]}


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_current_option_follows_parameter_value(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The select shows the option matching the parameter value reported by the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, EQUIPMENT_PARAMETER_SELECT)
    assert hass.states.get(entity_id).state == "Enabled"

    await send_lennox_message(_parameter_130_update(value="0"))
    assert hass.states.get(entity_id).state == "Disabled"


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_current_option_unknown_value_logs_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A parameter value with no matching radio option shows unknown and logs an error."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, EQUIPMENT_PARAMETER_SELECT)

    with caplog.at_level(logging.ERROR):
        await send_lennox_message(_parameter_130_update(value="2"))

    assert hass.states.get(entity_id).state == STATE_UNKNOWN
    assert "EquipmentParameterSelect unable to find current radio option value" in caplog.text


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_unavailable_when_parameter_disabled(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The select is unavailable while the S30 reports the parameter as disabled."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, EQUIPMENT_PARAMETER_SELECT)

    await send_lennox_message(_parameter_130_update(enabled=False))
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    await send_lennox_message(_parameter_130_update(enabled=True))
    assert hass.states.get(entity_id).state == "Enabled"


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_select_option_sends_parameter_value(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """With parameter safety off, selecting an option sends the equipment parameter value."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, EQUIPMENT_PARAMETER_SELECT)
    safety_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    await hass.services.async_call(SWITCH_DOMAIN, SwitchService.TURN_OFF, {TargetKey.ENTITY_ID: safety_id}, blocking=True)

    with patch.object(lennox_system, "set_equipment_parameter_value") as set_equipment_parameter_value:
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, "option": "Disabled"},
            blocking=True,
        )
        set_equipment_parameter_value.assert_awaited_once_with(0, 130, "Disabled")

    await fire_parameter_safety_rearm(hass, freezer)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_select_option_blocked_by_safety(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """The parameter safety switch starts on, so selecting an option raises and sends nothing."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, EQUIPMENT_PARAMETER_SELECT)

    with (
        patch.object(lennox_system, "set_equipment_parameter_value") as set_equipment_parameter_value,
        pytest.raises(HomeAssistantError) as excinfo,
    ):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, "option": "Disabled"},
            blocking=True,
        )

    set_equipment_parameter_value.assert_not_called()
    assert "Unable to set parameter" in str(excinfo.value)
    assert "safety switch is on" in str(excinfo.value)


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
    freezer: FrozenDateTimeFactory,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending the parameter value are raised as HomeAssistantError naming the option."""
    entity_id = entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, EQUIPMENT_PARAMETER_SELECT)
    safety_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    await hass.services.async_call(SWITCH_DOMAIN, SwitchService.TURN_OFF, {TargetKey.ENTITY_ID: safety_id}, blocking=True)

    with (
        patch.object(lennox_system, "set_equipment_parameter_value", side_effect=error),
        pytest.raises(HomeAssistantError) as excinfo,
    ):
        await hass.services.async_call(
            SELECT_DOMAIN,
            SERVICE_SELECT_OPTION,
            {TargetKey.ENTITY_ID: entity_id, "option": "Disabled"},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)
    assert "Disabled" in str(excinfo.value)
    await fire_parameter_safety_rearm(hass, freezer)
