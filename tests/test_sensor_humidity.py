"""Tests for the zone humidity sensor."""

import logging
from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_BAD_STATUS
import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize("humidity", [0, 45, 100])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_humidity_sensor_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    humidity: int,
) -> None:
    """The zone humidity sensor updates when the S30 reports a new humidity."""
    zone_id: int = 0
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_H")
    assert entity_id is not None

    await send_lennox_message({"zones": [{"id": zone_id, "status": {"humidity": humidity}}]})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == str(humidity)


@pytest.mark.parametrize("badstatus", LENNOX_BAD_STATUS)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_humidity_sensor_bad_status(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    badstatus: str,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The zone humidity sensor is unavailable when the S30 reports a bad humidity status."""
    zone_id: int = 0
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_H")
    assert entity_id is not None

    caplog.clear()
    with caplog.at_level(logging.WARNING):
        await send_lennox_message({"zones": [{"id": zone_id, "status": {"humidityStatus": badstatus}}]})
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_UNAVAILABLE
        assert badstatus in caplog.text
