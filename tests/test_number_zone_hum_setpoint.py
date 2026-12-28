"""Tests the zone humidify setpoint number."""

from unittest.mock import patch

from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er

from tests.conftest import LennoxMessageSender
from tests.ha_compat import TargetKey

UPPER_FLOOR_ZONE_ID = 1
UPPER_FLOOR_UNIQUE_ID = "HD21212121_1_T_HUM_SETPOINT"
MAIN_FLOOR_UNIQUE_ID = "HD21212121_0_T_HUM_SETPOINT"
INACTIVE_ZONE_UNIQUE_ID = "HD21212121_3_T_HUM_SETPOINT"


@pytest.fixture(name="platform_number", autouse=True)
def platform_number_fixture():
    """Only load the number platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.NUMBER]):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_hum_setpoint_not_registered_for_inactive_zone(entity_registry: er.EntityRegistry) -> None:
    """An inactive zone with humidification enabled gets no setpoint entity, so no stray device is created for it."""
    assert entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, INACTIVE_ZONE_UNIQUE_ID) is None


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_hum_setpoint_state(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The entity reports the zone humidify setpoint as a humidity percentage, with its range and step."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, MAIN_FLOOR_UNIQUE_ID)
    state = hass.states.get(entity_id)

    assert state.state == "32"
    assert state.attributes["unit_of_measurement"] == "%"
    assert state.attributes["device_class"] == "humidity"
    assert state.attributes["min"] == 15
    assert state.attributes["max"] == 45
    assert state.attributes["step"] == 1


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_hum_setpoint_device(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, device_registry: dr.DeviceRegistry
) -> None:
    """The entity belongs to its zone's device."""
    entity = entity_registry.async_get(entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, UPPER_FLOOR_UNIQUE_ID))
    device = device_registry.async_get(entity.device_id)

    assert (DOMAIN, "HD21212121_1_T") in device.identifiers


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_hum_setpoint_set_value(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Setting the number sends the humidify setpoint for its zone."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, UPPER_FLOOR_UNIQUE_ID)

    with patch.object(lennox_system, "perform_schedule_setpoint") as perform_schedule_setpoint:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 40},
            blocking=True,
        )

    perform_schedule_setpoint.assert_awaited_once()
    assert perform_schedule_setpoint.await_args.kwargs["zoneId"] == UPPER_FLOOR_ZONE_ID
    assert perform_schedule_setpoint.await_args.kwargs["husp"] == 40
    assert perform_schedule_setpoint.await_args.kwargs["desp"] is None


@pytest.mark.parametrize(
    ("side_effect", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_hum_setpoint_set_value_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    side_effect: Exception,
    expected_message: str,
) -> None:
    """S30 and unexpected errors are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, UPPER_FLOOR_UNIQUE_ID)

    with (
        patch.object(lennox_system, "perform_schedule_setpoint", side_effect=side_effect),
        pytest.raises(HomeAssistantError, match=expected_message),
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 40},
            blocking=True,
        )


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_hum_setpoint_set_value_out_of_range(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Values above the zone maximum of 45 percent are rejected before reaching the system."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, UPPER_FLOOR_UNIQUE_ID)

    with patch.object(lennox_system, "perform_schedule_setpoint") as perform_schedule_setpoint, pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 50},
            blocking=True,
        )

    perform_schedule_setpoint.assert_not_called()


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_hum_setpoint_s30_update(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """A humidify setpoint change reported by the S30 updates the entity."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, MAIN_FLOOR_UNIQUE_ID)

    await send_lennox_message({"zones": [{"id": 0, "status": {"period": {"husp": 35}}}]})

    assert hass.states.get(entity_id).state == "35"
