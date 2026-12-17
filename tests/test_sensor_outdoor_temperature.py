"""Tests for the outdoor temperature sensor."""

import logging
from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_BAD_STATUS, LENNOX_STATUS_GOOD, LENNOX_STATUS_NOT_AVAILABLE
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_UNAVAILABLE, EntityStateAttribute, Platform, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from tests.conftest import LennoxMessageSender


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize(
    ("unit_system", "temperature_property", "initial_state", "updated_value", "unit"),
    [
        (METRIC_SYSTEM, "outdoorTemperatureC", "27", 28, UnitOfTemperature.CELSIUS),
        (US_CUSTOMARY_SYSTEM, "outdoorTemperature", "81", 83, UnitOfTemperature.FAHRENHEIT),
    ],
    ids=["metric", "us_customary"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_outdoor_temperature_sensor(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    temperature_property: str,
    initial_state: str,
    updated_value: float,
    unit: UnitOfTemperature,
) -> None:
    """The outdoor temperature sensor reports in HA's unit system and updates when the S30 reports a new temperature."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_OT")
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == initial_state
    assert state.attributes[EntityStateAttribute.UNIT_OF_MEASUREMENT] == unit

    await send_lennox_message({"system": {"status": {temperature_property: updated_value}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == str(updated_value)


@pytest.mark.parametrize("badstatus", LENNOX_BAD_STATUS)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_outdoor_temperature_sensor_bad_status(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    badstatus: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The outdoor temperature sensor is unavailable when the S30 reports a bad temperature status."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_OT")
    assert entity_id is not None

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        await send_lennox_message({"system": {"status": {"outdoorTemperatureStatus": badstatus}}})
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNAVAILABLE
        assert badstatus in caplog.text


@pytest.mark.parametrize(
    ("unit_system", "temperature_property", "recovered_value"),
    [(METRIC_SYSTEM, "outdoorTemperatureC", 26), (US_CUSTOMARY_SYSTEM, "outdoorTemperature", 79)],
    ids=["metric", "us_customary"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_outdoor_temperature_sensor_recovers_from_not_available(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    temperature_property: str,
    recovered_value: int,
) -> None:
    """The outdoor temperature sensor becomes available again once the S30 reports a good status."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_OT")
    assert entity_id is not None

    await send_lennox_message({"system": {"status": {"outdoorTemperatureStatus": LENNOX_STATUS_NOT_AVAILABLE}}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE

    await send_lennox_message(
        {"system": {"status": {"outdoorTemperatureStatus": LENNOX_STATUS_GOOD, temperature_property: recovered_value}}}
    )
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == str(recovered_value)
