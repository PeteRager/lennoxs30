"""Tests the dehumidification overcooling number."""

from unittest.mock import patch

from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.const import Platform, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from tests.conftest import LennoxMessageSender
from tests.ha_compat import TargetKey

DEHUMIDIFICATION_OVERCOOL_UNIQUE_ID = "HD21212121_DOC"


@pytest.fixture(name="platform_number", autouse=True)
def platform_number_fixture():
    """Only load the number platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.NUMBER]):
        yield


@pytest.mark.parametrize(
    ("unit_system", "unit", "initial_state"),
    [
        (METRIC_SYSTEM, UnitOfTemperature.CELSIUS, "0.5"),
        (US_CUSTOMARY_SYSTEM, UnitOfTemperature.FAHRENHEIT, "0.9"),
    ],
    ids=["metric", "us_customary"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_overcool_state(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    unit: str,
    initial_state: str,
) -> None:
    """The entity reports the overcooling setting in the unit system HA is configured with."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DEHUMIDIFICATION_OVERCOOL_UNIQUE_ID)
    state = hass.states.get(entity_id)

    assert state.state == initial_state
    assert state.attributes["unit_of_measurement"] == unit


@pytest.mark.parametrize(
    ("unit_system", "keyword"),
    [(METRIC_SYSTEM, "r_c"), (US_CUSTOMARY_SYSTEM, "r_f")],
    ids=["metric", "us_customary"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_overcool_set_value(hass: HomeAssistant, entity_registry: er.EntityRegistry, keyword: str) -> None:
    """Setting the number sends the overcooling value in the unit matching the HA unit system."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DEHUMIDIFICATION_OVERCOOL_UNIQUE_ID)

    with patch.object(lennox_system, "set_enhancedDehumidificationOvercooling") as set_overcooling:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 2},
            blocking=True,
        )
        set_overcooling.assert_awaited_once_with(**{keyword: 2.0})


@pytest.mark.parametrize(
    ("side_effect", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_overcool_set_value_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    side_effect: Exception,
    expected_message: str,
) -> None:
    """S30 and unexpected errors are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DEHUMIDIFICATION_OVERCOOL_UNIQUE_ID)

    with (
        patch.object(lennox_system, "set_enhancedDehumidificationOvercooling", side_effect=side_effect),
        pytest.raises(HomeAssistantError, match=expected_message),
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 2},
            blocking=True,
        )


@pytest.mark.parametrize(
    ("unit_system", "key"),
    [(METRIC_SYSTEM, "enhancedDehumidificationOvercoolingC"), (US_CUSTOMARY_SYSTEM, "enhancedDehumidificationOvercoolingF")],
    ids=["metric", "us_customary"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_overcool_updates_from_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    key: str,
) -> None:
    """An overcooling update from the S30 is reflected in the entity state."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DEHUMIDIFICATION_OVERCOOL_UNIQUE_ID)

    await send_lennox_message({"system": {"config": {key: 1.5}}})

    assert hass.states.get(entity_id).state == "1.5"
