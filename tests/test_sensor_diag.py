"""Test the diagnostic sensors."""

from unittest.mock import MagicMock, patch

import pytest

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.sensor import S30DiagSensor
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import (
    PERCENTAGE,
    REVOLUTIONS_PER_MINUTE,
    STATE_UNAVAILABLE,
    EntityStateAttribute,
    Platform,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfFrequency,
    UnitOfTemperature,
    UnitOfTime,
    UnitOfVolumeFlowRate,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.entity import EntityCategory
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from tests.conftest import LennoxMessageSender, lennox_messages_with_files


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


def _messages_with_diag_level(level: int) -> list[dict]:
    """Return the default system messages with the S30 diagnostic level set."""
    messages = lennox_messages_with_files("systemControl_diag_level_2.json")
    messages[-1]["Data"]["systemControl"]["diagControl"]["level"] = level
    return messages


def _equipment_diagnostic(equipment_id: int, diagnostic_id: int, value: str) -> dict:
    """Return a PropertyChange Data payload setting a single equipment diagnostic value."""
    return {"equipments": [{"id": equipment_id, "equipment": {"diagnostics": [{"id": diagnostic_id, "diagnostic": {"value": value}}]}}]}


COMP_SHORT_CYCLE_UNIQUE_ID = "HD21212121_DS_1_Comp. Short Cycle Delay Active"


@pytest.mark.parametrize(
    ("lennox_messages", "expected_state"),
    [
        (_messages_with_diag_level(0), STATE_UNAVAILABLE),
        (_messages_with_diag_level(1), "No"),
        (_messages_with_diag_level(2), "No"),
    ],
    ids=["diag_level_0", "diag_level_1", "diag_level_2"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diag_sensor_available_by_diag_level(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    expected_state: str,
) -> None:
    """Diagnostic sensors are only available when the S30 is in diagLevel 1 or 2."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, COMP_SHORT_CYCLE_UNIQUE_ID)
    assert entity_id is not None
    assert entity_registry.async_get(entity_id).entity_category == EntityCategory.DIAGNOSTIC
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected_state


@pytest.mark.parametrize("lennox_messages", [_messages_with_diag_level(2)], ids=["diag_level_2"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diag_sensor_follows_s30(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The diagnostic sensor reports the value the S30 sends and is unavailable while waiting or when diagLevel drops."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, COMP_SHORT_CYCLE_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message(_equipment_diagnostic(1, 0, "Yes"))
    assert hass.states.get(entity_id).state == "Yes"

    await send_lennox_message(_equipment_diagnostic(1, 0, "waiting..."))
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    await send_lennox_message(_equipment_diagnostic(1, 0, "No"))
    assert hass.states.get(entity_id).state == "No"

    await send_lennox_message({"systemControl": {"diagControl": {"level": 0}}})
    assert hass.states.get(entity_id).state == STATE_UNAVAILABLE

    await send_lennox_message({"systemControl": {"diagControl": {"level": 2}}})
    assert hass.states.get(entity_id).state == "No"


@pytest.mark.parametrize(
    ("unit_system", "unique_id", "unit", "device_class"),
    [
        (METRIC_SYSTEM, "HD21212121_DS_1_Cooling Rate", PERCENTAGE, None),
        (US_CUSTOMARY_SYSTEM, "HD21212121_DS_1_Heat Sink Temperature", UnitOfTemperature.FAHRENHEIT, SensorDeviceClass.TEMPERATURE),
        (METRIC_SYSTEM, "HD21212121_DS_1_Compressor Hz", UnitOfFrequency.HERTZ, SensorDeviceClass.FREQUENCY),
        (METRIC_SYSTEM, "HD21212121_DS_1_Compressor Current", UnitOfElectricCurrent.AMPERE, SensorDeviceClass.CURRENT),
        (METRIC_SYSTEM, "HD21212121_DS_1_Inverter Input Voltage", UnitOfElectricPotential.VOLT, SensorDeviceClass.VOLTAGE),
        (METRIC_SYSTEM, "HD21212121_DS_2_Blower CFM Demand", UnitOfVolumeFlowRate.CUBIC_FEET_PER_MINUTE, None),
        (METRIC_SYSTEM, "HD21212121_DS_1_Superheat", UnitOfTemperature.FAHRENHEIT, None),
        (METRIC_SYSTEM, "HD21212121_DS_2_Indoor Blower RPM", REVOLUTIONS_PER_MINUTE, None),
        # The dash is stripped from the unique_id, leaving two spaces.
        (METRIC_SYSTEM, "HD21212121_DS_2_Time Left  Auto Restart", UnitOfTime.MINUTES, SensorDeviceClass.DURATION),
    ],
    ids=["percentage", "temperature", "frequency", "current", "voltage", "cfm", "temperature_delta", "rpm_no_unit", "minutes"],
)
@pytest.mark.parametrize("lennox_messages", [_messages_with_diag_level(2)], ids=["diag_level_2"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diag_sensor_unit_and_device_class(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    unique_id: str,
    unit: str,
    device_class: SensorDeviceClass | None,
) -> None:
    """Diagnostic units come from the S30 unit, with a device class where HA has one."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, unique_id)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes[EntityStateAttribute.UNIT_OF_MEASUREMENT] == unit
    assert entity_registry.async_get(entity_id).original_device_class == device_class


@pytest.mark.parametrize(
    ("unique_id", "device_identifier"),
    [
        ("HD21212121_DS_1_Cooling Rate", "HD21212121_ou"),
        ("HD21212121_DS_2_Blower CFM Demand", "HD21212121_iu"),
        ("HD21212121_DS_3_Zone 1 Damper % Open", "HD21212121_BT21B13000"),
    ],
    ids=["outdoor_unit", "indoor_unit", "zone_panel"],
)
@pytest.mark.parametrize("lennox_messages", [_messages_with_diag_level(2)], ids=["diag_level_2"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diag_sensor_device(
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
    unique_id: str,
    device_identifier: str,
) -> None:
    """Diagnostic sensors attach to the device for the equipment that reports them."""
    entity = entity_registry.async_get(entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, unique_id))
    assert entity is not None
    device = device_registry.async_get(entity.device_id)
    assert device is not None
    assert (DOMAIN, device_identifier) in device.identifiers


@pytest.mark.parametrize("lennox_messages", [_messages_with_diag_level(2)], ids=["diag_level_2"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diag_sensor_numeric_update(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """Numeric diagnostics report the value the S30 sends, as a string without float conversion."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_DS_2_Indoor Blower RPM")
    assert entity_id is not None
    assert hass.states.get(entity_id).state == "383"

    await send_lennox_message(_equipment_diagnostic(2, 4, "400"))
    assert hass.states.get(entity_id).state == "400"


@pytest.mark.parametrize(
    ("equip_device_map", "expected_identifier"),
    [
        pytest.param(None, "HD21212121", id="no_device_map"),
        pytest.param({}, "HD21212121", id="no_equipment_device"),
        pytest.param({1: MagicMock(unique_name="HD21212121_ou")}, "HD21212121_ou", id="equipment_device"),
    ],
)
def test_diag_sensor_device_info(equip_device_map: dict | None, expected_identifier: str) -> None:
    """Diagnostic sensors attach to the equipment device, falling back to the system device when it is unavailable."""
    system = MagicMock(sysId="sys1", unique_id="HD21212121")
    equipment = MagicMock(equipment_id=1)
    diagnostic = MagicMock(unit="")
    diagnostic.name = "Cooling Rate"
    manager = MagicMock()
    manager.system_equip_device_map = {} if equip_device_map is None else {system.sysId: equip_device_map}

    sensor = S30DiagSensor(MagicMock(), manager, system, equipment, diagnostic)

    assert sensor.device_info["identifiers"] == {(DOMAIN, expected_identifier)}
