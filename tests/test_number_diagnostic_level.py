"""Tests the diagnostic level number."""

import logging
from unittest.mock import patch

from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.components.number import ATTR_VALUE, DOMAIN as NUMBER_DOMAIN, SERVICE_SET_VALUE
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender, lennox_messages_with_files
from tests.ha_compat import TargetKey

DIAGNOSTIC_LEVEL_UNIQUE_ID = "HD21212121_DL"


@pytest.fixture(name="platform_number", autouse=True)
def platform_number_fixture():
    """Only load the number platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.NUMBER]):
        yield


@pytest.fixture(name="lennox_messages")
def lennox_messages_fixture() -> list[dict]:
    """The S30 reports diagnostic level 2 when the integration connects."""
    return lennox_messages_with_files("systemControl_diag_level_2.json")


async def _set_cloud_status(send_lennox_message: LennoxMessageSender, internet: bool, relay: bool) -> None:
    """Set the internet and relay server status reported by the S30."""
    await send_lennox_message({"rgw": {"status": {"internetStatus": internet, "relayServerConnected": relay}}})


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostic_level_state(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """The entity reports the diagnostic level with its range and step, and has no unit."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DIAGNOSTIC_LEVEL_UNIQUE_ID)
    state = hass.states.get(entity_id)

    assert state.state == "2"
    assert "unit_of_measurement" not in state.attributes
    assert state.attributes["min"] == 0
    assert state.attributes["max"] == 2
    assert state.attributes["step"] == 1


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostic_level_set_value(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Setting the number sends the diagnostic level to the system."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DIAGNOSTIC_LEVEL_UNIQUE_ID)

    with patch.object(lennox_system, "set_diagnostic_level") as set_diagnostic_level:
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 0},
            blocking=True,
        )
        set_diagnostic_level.assert_awaited_once_with(0)


@pytest.mark.parametrize(
    ("side_effect", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostic_level_set_value_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    side_effect: Exception,
    expected_message: str,
) -> None:
    """S30 and unexpected errors are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DIAGNOSTIC_LEVEL_UNIQUE_ID)

    with (
        patch.object(lennox_system, "set_diagnostic_level", side_effect=side_effect),
        pytest.raises(HomeAssistantError, match=expected_message),
    ):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: 0},
            blocking=True,
        )


@pytest.mark.parametrize(
    ("internet", "relay", "value", "expected_warnings"),
    [
        (False, False, 0, 0),
        (False, False, 1, 1),
        (False, False, 2, 0),
        (True, False, 2, 1),
        (False, True, 1, 2),
        (True, True, 0, 0),
    ],
    ids=["cloud_off_zero", "cloud_off_one", "cloud_off_two", "internet_on_two", "relay_on_one", "cloud_on_zero"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostic_level_set_value_warnings(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
    internet: bool,
    relay: bool,
    value: int,
    expected_warnings: int,
) -> None:
    """Warnings are logged for level 1 and for non-zero levels while the system is connected to the cloud."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DIAGNOSTIC_LEVEL_UNIQUE_ID)
    await _set_cloud_status(send_lennox_message, internet, relay)

    with caplog.at_level(logging.WARNING), patch.object(lennox_system, "set_diagnostic_level"):
        await hass.services.async_call(
            NUMBER_DOMAIN,
            SERVICE_SET_VALUE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_VALUE: value},
            blocking=True,
        )

    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == expected_warnings
    for record in warnings:
        assert "https://github.com/PeteRager/lennoxs30/blob/master/docs/diagnostics.md" in record.getMessage()


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostic_level_updates_from_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """A diagnostic level update from the S30 is reflected in the entity state."""
    entity_id = entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DIAGNOSTIC_LEVEL_UNIQUE_ID)

    await send_lennox_message({"systemControl": {"diagControl": {"level": 0}}})

    assert hass.states.get(entity_id).state == "0"
