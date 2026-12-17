"""Test BLE Sensors."""

import logging
from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_BLE_COMMSTATUS_AVAILABLE, LENNOX_BLE_STATUS_INPUT_AVAILABLE
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM

from tests.conftest import LennoxMessageSender

BASEMENT_BLE_TEMPERATURE_UNIQUE_ID = "HD21212121_BLE_513_4050"
BASEMENT_BLE_TEMPERATURE_STATUS_INPUT_ID = 4051


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


def _ble_input_message(input_id: int, value: str) -> dict:
    """Build a message that updates a BLE device input on the basement BLE device."""
    # The library only reads inputsStatus when commStatus is present in the same devStatus.
    status = {"vid": input_id, "values": [{"value": value}]}
    dev_status = {"commStatus": LENNOX_BLE_COMMSTATUS_AVAILABLE, "inputsStatus": [{"status": status}]}
    return {"ble": {"devices": [{"device": {"wdn": 513, "devStatus": dev_status}}]}}


def _ble_comm_status_message(comm_status: str) -> dict:
    """Build a message that updates the comm status of the basement BLE device."""
    return {"ble": {"devices": [{"device": {"wdn": 513, "devStatus": {"commStatus": comm_status}}}]}}


@pytest.mark.parametrize("unit_system", [US_CUSTOMARY_SYSTEM])
@pytest.mark.parametrize(
    ("value", "expected_state"),
    [("65.4", "65.4"), ("NOT_A_NUMBER", "unknown")],
    ids=["numeric", "not_a_number"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_sensor_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    value: str,
    expected_state: str,
) -> None:
    """The BLE temperature sensor updates when the BLE device reports a new input value."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, BASEMENT_BLE_TEMPERATURE_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message(_ble_input_message(4050, value))

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected_state


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_sensor_invalid_value_logs_warning(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A BLE sensor value that is not a number is logged as a warning."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, BASEMENT_BLE_TEMPERATURE_UNIQUE_ID)
    assert entity_id is not None

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        await send_lennox_message(_ble_input_message(4050, "NOT_A_NUMBER"))
        hass.states.get(entity_id)

    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert "NOT_A_NUMBER" in warnings[0]


@pytest.mark.parametrize(
    ("unavailable_message", "available_message"),
    [
        (_ble_comm_status_message("unavailable"), _ble_comm_status_message(LENNOX_BLE_COMMSTATUS_AVAILABLE)),
        (
            _ble_input_message(BASEMENT_BLE_TEMPERATURE_STATUS_INPUT_ID, "1"),
            _ble_input_message(BASEMENT_BLE_TEMPERATURE_STATUS_INPUT_ID, LENNOX_BLE_STATUS_INPUT_AVAILABLE),
        ),
    ],
    ids=["comm_status", "status_input"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_sensor_availability(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    unavailable_message: dict,
    available_message: dict,
) -> None:
    """The BLE sensor is unavailable while its device or status input is not available."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, BASEMENT_BLE_TEMPERATURE_UNIQUE_ID)
    assert entity_id is not None
    initial_state = hass.states.get(entity_id)
    assert initial_state is not None

    await send_lennox_message(unavailable_message)
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE

    await send_lennox_message(available_message)
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == initial_state.state
