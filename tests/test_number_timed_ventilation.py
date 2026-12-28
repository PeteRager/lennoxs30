"""Tests the timed ventilation number."""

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

TIMED_VENTILATION_UNIQUE_ID = "HD21212121_TIMED_VENT"


@pytest.fixture(name="platform_number", autouse=True)
def platform_number_fixture():
    """Only load the number platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.NUMBER]):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_state(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The entity reports the remaining ventilation time in minutes, with its range and step."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID)
    state = hass.states.get(entity_id)

    assert state.state == "0"
    assert state.attributes["unit_of_measurement"] == "min"
    assert state.attributes["min"] == 0
    assert state.attributes["max"] == 1440
    assert state.attributes["step"] == 1


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_device(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, device_registry: dr.DeviceRegistry
) -> None:
    """The entity belongs to the ventilation equipment device."""
    entity = entity_registry.async_get(entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID))
    device = device_registry.async_get(entity.device_id)

    assert device.name == "System Ventilator"
    assert (DOMAIN, "HD21212121_ventilation") in device.identifiers


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_set_value(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The value is sent to the system in seconds."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID)

    with patch.object(lennox_system, "ventilation_timed") as ventilation_timed:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 60},
            blocking=True,
        )
        ventilation_timed.assert_awaited_once_with(3600)


@pytest.mark.parametrize(
    ("value", "expected_seconds"),
    [(0, 0), (1, 60), (1.5, 60)],
    ids=["zero", "one_minute", "fractional_truncated"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_set_value_conversion(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    value: float,
    expected_seconds: int,
) -> None:
    """Minutes are converted to whole seconds, fractional minutes are truncated."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID)

    with patch.object(lennox_system, "ventilation_timed") as ventilation_timed:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: value},
            blocking=True,
        )
        ventilation_timed.assert_awaited_once_with(expected_seconds)


@pytest.mark.parametrize(
    ("side_effect", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_set_value_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    side_effect: Exception,
    expected_message: str,
) -> None:
    """S30 and unexpected errors are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID)

    with (
        patch.object(lennox_system, "ventilation_timed", side_effect=side_effect),
        pytest.raises(HomeAssistantError, match=expected_message),
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 60},
            blocking=True,
        )


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_set_value_out_of_range(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Values above the maximum of 1440 minutes are rejected before reaching the system."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID)

    with patch.object(lennox_system, "ventilation_timed") as ventilation_timed, pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 1441},
            blocking=True,
        )

    ventilation_timed.assert_not_called()


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_s30_update(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The remaining time reported by the S30 is shown in whole minutes."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID)

    await send_lennox_message({"system": {"status": {"ventilationRemainingTime": 630}}})

    assert hass.states.get(entity_id).state == "10"


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_set_value_nan(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """NaN passes the service range check, so it is rejected as a HomeAssistantError before reaching the system."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_UNIQUE_ID)

    with patch.object(lennox_system, "ventilation_timed") as ventilation_timed, pytest.raises(HomeAssistantError, match="invalid value"):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: "nan"},
            blocking=True,
        )

    ventilation_timed.assert_not_called()
