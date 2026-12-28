"""Tests the equipment parameter numbers."""

from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.const import EntityCategory, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from tests.conftest import LennoxMessageSender, fire_parameter_safety_rearm
from tests.ha_compat import TargetKey

# Equipment 0 is the zoning controller, pid 72 is the temperature reading calibration (degrees F).
CALIBRATION_UNIQUE_ID = "HD21212121_EPN_0_72"
# Pid 105 is an absolute temperature, it is shown in the system unit.
MAX_HEAT_SETPOINT_UNIQUE_ID = "HD21212121_EPN_0_105"
# Pid 256 is a zone test parameter on equipment 0.
ZONE_TEST_UNIQUE_ID = "HD21212121_EPN_0_256"
# Equipment 2 is not the zoning controller, so zone test parameters are not valid on it.
INDOOR_BLOWER_UNIQUE_ID = "HD21212121_EPN_2_19"
PARAMETER_SAFETY_UNIQUE_ID = "HD21212121_SW_PAR_SAFE"


@pytest.fixture(name="platform_number", autouse=True)
def platform_number_fixture():
    """Load the number and switch platforms, the switch is needed to turn parameter safety off."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.NUMBER, Platform.SWITCH]):
        yield


async def _turn_parameter_safety_off(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Turn the parameter safety switch off so parameters can be set."""
    safety_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, PARAMETER_SAFETY_UNIQUE_ID)
    await hass.services.async_call(SWITCH_DOMAIN, SwitchService.TURN_OFF, {TargetKey.ENTITY_ID: safety_id}, blocking=True)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_state(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The parameter reports its value, range, step and unit, and is a config entity in box mode."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CALIBRATION_UNIQUE_ID)
    state = hass.states.get(entity_id)

    assert state.state == "0.0"
    assert state.attributes["unit_of_measurement"] == "°F"
    assert state.attributes["min"] == -5.0
    assert state.attributes["max"] == 5.0
    assert state.attributes["step"] == 0.5
    assert "device_class" not in state.attributes
    assert state.attributes["mode"] == "box"
    assert entity_registry.async_get(entity_id).entity_category == EntityCategory.CONFIG


@pytest.mark.parametrize(
    ("unit_system", "expected_state", "expected_unit"),
    [
        (METRIC_SYSTEM, "30.0", "°C"),
        (US_CUSTOMARY_SYSTEM, "86.0", "°F"),
    ],
    ids=["metric", "us_customary"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_absolute_temperature(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    expected_state: str,
    expected_unit: str,
) -> None:
    """Absolute temperature parameters are converted to the system unit and have the temperature device class."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, MAX_HEAT_SETPOINT_UNIQUE_ID)
    state = hass.states.get(entity_id)

    assert state.state == expected_state
    assert state.attributes["unit_of_measurement"] == expected_unit
    assert state.attributes["device_class"] == "temperature"


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_set_value(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """With parameter safety off, setting the number sends the value for its equipment and pid."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CALIBRATION_UNIQUE_ID)
    await _turn_parameter_safety_off(hass, entity_registry)

    with patch.object(lennox_system, "set_equipment_parameter_value") as set_value:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 1.5},
            blocking=True,
        )
        set_value.assert_awaited_once_with(0, 72, 1.5)

    await fire_parameter_safety_rearm(hass, freezer)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_set_value_blocked_by_safety(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """The parameter safety switch starts on, so setting the number raises and sends nothing."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CALIBRATION_UNIQUE_ID)

    with (
        patch.object(lennox_system, "set_equipment_parameter_value") as set_value,
        pytest.raises(HomeAssistantError, match="safety switch is on"),
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 1.5},
            blocking=True,
        )

    set_value.assert_not_called()


@pytest.mark.parametrize(
    ("side_effect", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_set_value_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
    side_effect: Exception,
    expected_message: str,
) -> None:
    """S30 and unexpected errors are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CALIBRATION_UNIQUE_ID)
    await _turn_parameter_safety_off(hass, entity_registry)

    with (
        patch.object(lennox_system, "set_equipment_parameter_value", side_effect=side_effect),
        pytest.raises(HomeAssistantError, match=expected_message),
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 1.5},
            blocking=True,
        )

    await fire_parameter_safety_rearm(hass, freezer)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_zonetest_service(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The set_zonetest_parameter service sends the zone test value and enabled flag for the parameter."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, ZONE_TEST_UNIQUE_ID)

    with patch.object(lennox_system, "set_zone_test_parameter_value") as set_zone_test:
        await hass.services.async_call(
            DOMAIN,
            "set_zonetest_parameter",
            {TargetKey.ENTITY_ID: entity_id, "value": 60.0, "enabled": True},
            blocking=True,
        )
        set_zone_test.assert_awaited_once_with(256, 60.0, True)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_zonetest_service_invalid_equipment(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """Zone test parameters are only valid on the zoning controller, equipment 0."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, INDOOR_BLOWER_UNIQUE_ID)

    with (
        patch.object(lennox_system, "set_zone_test_parameter_value") as set_zone_test,
        pytest.raises(HomeAssistantError, match="invalid equipment for zoneTest"),
    ):
        await hass.services.async_call(
            DOMAIN,
            "set_zonetest_parameter",
            {TargetKey.ENTITY_ID: entity_id, "value": 60.0, "enabled": True},
            blocking=True,
        )

    set_zone_test.assert_not_called()


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_s30_update(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """An update from the S30 changes the reported value."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CALIBRATION_UNIQUE_ID)

    await send_lennox_message({"equipments": [{"id": 0, "equipment": {"parameters": [{"parameter": {"pid": 72, "value": "3"}}]}}]})

    assert hass.states.get(entity_id).state == "3.0"


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_availability(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """A parameter that the S30 reports as disabled is unavailable until it is enabled again."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CALIBRATION_UNIQUE_ID)

    await send_lennox_message({"equipments": [{"id": 0, "equipment": {"parameters": [{"parameter": {"pid": 72, "enabled": False}}]}}]})
    assert hass.states.get(entity_id).state == "unavailable"

    await send_lennox_message({"equipments": [{"id": 0, "equipment": {"parameters": [{"parameter": {"pid": 72, "enabled": True}}]}}]})
    assert hass.states.get(entity_id).state == "0.0"


@pytest.mark.parametrize(
    ("side_effect", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected exception"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_number_zonetest_service_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    side_effect: Exception,
    expected_message: str,
) -> None:
    """S30 and unexpected errors from the zone test call are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, ZONE_TEST_UNIQUE_ID)

    with (
        patch.object(lennox_system, "set_zone_test_parameter_value", side_effect=side_effect),
        pytest.raises(HomeAssistantError, match=expected_message),
    ):
        await hass.services.async_call(
            DOMAIN,
            "set_zonetest_parameter",
            {TargetKey.ENTITY_ID: entity_id, "value": 60.0, "enabled": True},
            blocking=True,
        )
