# pylint: disable=too-many-lines
# pylint: disable=missing-module-docstring
# pylint: disable=missing-function-docstring
# pylint: disable=invalid-name
# pylint: disable=protected-access
# pylint: disable=line-too-long

import logging
from unittest.mock import patch

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorEntityCapabilityAttribute, SensorStateClass
from homeassistant.const import STATE_UNAVAILABLE, EntityStateAttribute, UnitOfTemperature, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM
from lennoxs30api.s30api_async import (
    LENNOX_BAD_STATUS,
    LENNOX_STATUS_NOT_EXIST,
    LENNOX_STATUS_NOT_AVAILABLE,
    LENNOX_STATUS_ERROR,
)

from custom_components.lennoxs30 import DOMAIN
from tests.conftest import LennoxMessageSender


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize(
    ("unit_system", "temperature_property", "initial_state", "updated_value", "unit"),
    [
        (METRIC_SYSTEM, "temperatureC", "20.5", 21.5, UnitOfTemperature.CELSIUS),
        (US_CUSTOMARY_SYSTEM, "temperature", "68.875", 71, UnitOfTemperature.FAHRENHEIT),
    ],
    ids=["metric", "us_customary"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_temp_sensor(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    temperature_property: str,
    initial_state: str,
    updated_value: float,
    unit: UnitOfTemperature,
) -> None:
    """The zone temperature sensor reports in HA's unit system and updates when the S30 reports a new temperature."""
    zone_id: int = 0
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == initial_state
    assert state.attributes[EntityStateAttribute.UNIT_OF_MEASUREMENT] == unit
    assert state.attributes[SensorEntityCapabilityAttribute.STATE_CLASS] == SensorStateClass.MEASUREMENT
    assert state.attributes[EntityStateAttribute.DEVICE_CLASS] == SensorDeviceClass.TEMPERATURE

    await send_lennox_message({"zones": [{"id": zone_id, "status": {temperature_property: updated_value}}]})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == str(updated_value)

    for badstatus in LENNOX_BAD_STATUS:
        await send_lennox_message({"zones": [{"id": zone_id, "status": {"temperatureStatus": badstatus}}]})
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNAVAILABLE


@pytest.mark.parametrize(
    ("status"),
    [(LENNOX_STATUS_NOT_EXIST), (LENNOX_STATUS_NOT_AVAILABLE), (LENNOX_STATUS_ERROR)],
    ids=["not_exist", "not_available", "error"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_temperature_sensor_bad_status(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    status: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The zone temperature sensor reports in HA's unit system and updates when the S30 reports a new temperature."""
    zone_id: int = 0
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "20.5"

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        await send_lennox_message({"zones": [{"id": zone_id, "status": {"temperatureStatus": status}}]})
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNAVAILABLE
        assert status in caplog.text
