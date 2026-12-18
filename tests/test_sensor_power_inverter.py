"""Tests for the inverter power sensor."""

from unittest.mock import MagicMock, patch

import pytest

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.sensor import S30InverterPowerSensor
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender

INVERTER_UNIQUE_ID = "HD21212121_IE"
INVERTER_EQUIPMENT_ID = 1
INVERTER_VOLTAGE_DIAGNOSTIC_ID = 10
INVERTER_CURRENT_DIAGNOSTIC_ID = 11


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


def _inverter_message(voltage: str, current: str) -> dict:
    """Build an equipment message carrying the inverter input voltage and current diagnostics."""
    return {
        "equipments": [
            {
                "id": INVERTER_EQUIPMENT_ID,
                "equipment": {
                    "diagnostics": [
                        {"id": INVERTER_VOLTAGE_DIAGNOSTIC_ID, "diagnostic": {"value": voltage}},
                        {"id": INVERTER_CURRENT_DIAGNOSTIC_ID, "diagnostic": {"value": current}},
                    ]
                },
            }
        ]
    }


@pytest.mark.parametrize(
    ("voltage", "current", "expected"),
    [("240.0", "10.0", "2400"), ("249.0", "0.301", "74")],
    ids=["round_number", "captured_values"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_inverter_power_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    voltage: str,
    current: str,
    expected: str,
) -> None:
    """The inverter power sensor reports voltage times current once the S30 is in diagLevel 2."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, INVERTER_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"systemControl": {"diagControl": {"level": 2}}})
    await send_lennox_message(_inverter_message(voltage, current))

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected


@pytest.mark.parametrize(
    ("level", "expected"),
    [(0, STATE_UNAVAILABLE), (1, "2400"), (2, "2400")],
    ids=["level_0", "level_1", "level_2"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_inverter_power_diag_level(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    level: int,
    expected: str,
) -> None:
    """The inverter power sensor is only available in diagnostic levels 1 and 2."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, INVERTER_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message(_inverter_message("240.0", "10.0"))
    await send_lennox_message({"systemControl": {"diagControl": {"level": level}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_inverter_power_waiting(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The inverter power sensor is unavailable while the S30 reports the inverter values as waiting."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, INVERTER_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"systemControl": {"diagControl": {"level": 2}}})
    await send_lennox_message(_inverter_message("waiting...", "10.0"))

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE


@pytest.mark.parametrize("voltage", ["not-a-number"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_inverter_power_invalid_value(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
    voltage: str,
) -> None:
    """The inverter power sensor logs a warning and is unknown when a value cannot be converted to a number."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, INVERTER_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"systemControl": {"diagControl": {"level": 2}}})
    await send_lennox_message(_inverter_message(voltage, "10.0"))

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert f"diagInverterInputVoltage [{voltage}]" in caplog.text


@pytest.mark.parametrize(
    ("voltage", "current"),
    [(None, "10.0"), ("240.0", None)],
    ids=["voltage_none", "current_none"],
)
def test_inverter_power_none_value(voltage: str | None, current: str | None) -> None:
    """The inverter power sensor is unavailable while either inverter input is None."""
    system = MagicMock(name="system", unique_id="HD21212121", diagLevel=2)
    system.name = "HD21212121"
    system.diagInverterInputVoltage = voltage
    system.diagInverterInputCurrent = current

    sensor = S30InverterPowerSensor(MagicMock(), MagicMock(), system)

    assert sensor.available is False
