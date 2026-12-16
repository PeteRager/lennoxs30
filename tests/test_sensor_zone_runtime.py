"""Tests for the zone humidity operation sensor."""

from unittest.mock import patch

from custom_components.lennoxs30 import DOMAIN
import pytest

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize("hum_operation", ["dehumidifying", "humidifying", "off"])
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_zone_humidity_operation_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    hum_operation: str,
) -> None:
    """The zone humidity operation sensor updates when the S30 reports a new humidity operation."""
    zone_id: int = 0
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T_ZONE_HUM_OP")
    assert entity_id is not None

    await send_lennox_message({"zones": [{"id": zone_id, "status": {"humOperation": hum_operation}}]})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == hum_operation
