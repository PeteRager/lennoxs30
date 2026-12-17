"""Tests for the BLE indoor air quality (IAQ) sensors."""

import logging
from unittest.mock import patch

import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender

PM25_LTA_UNIQUE_ID = "HD21212121_BLE_576_iaq_pm25_lta"


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize("lta", [0.1234, 12.5])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_iaq_pm25_lta_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    lta: float,
) -> None:
    """The PM2.5 long-term average sensor updates when the S40 reports a new value."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, PM25_LTA_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"indoorAirQuality": {"sensor": [{"name": "PM25", "lta": lta}]}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == str(lta)


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_iaq_pm25_lta_invalid_flag(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The PM2.5 long-term average sensor is unavailable while the S40 flags the value as invalid."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, PM25_LTA_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"indoorAirQuality": {"sensor": [{"name": "PM25", "lta_validNumber": False}]}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE

    await send_lennox_message({"indoorAirQuality": {"sensor": [{"name": "PM25", "lta_validNumber": True}]}})
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "0.1863"


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_iaq_pm25_lta_not_a_number(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The PM2.5 long-term average sensor is unknown and logs a warning when the S40 sends a non-numeric value."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, PM25_LTA_UNIQUE_ID)
    assert entity_id is not None

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        await send_lennox_message({"indoorAirQuality": {"sensor": [{"name": "PM25", "lta": "NOT_A_NUMBER"}]}})
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNKNOWN
        assert "NOT_A_NUMBER" in caplog.text
