"""Tests for the zone demand sensor."""

from unittest.mock import patch

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.sensor import S30ZoneDemandSensor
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


@pytest.fixture(name="demand_enabled", autouse=True)
def demand_enabled_fixture():
    """Zone demand is disabled by default, enable it so the state is created at setup."""
    with patch.object(S30ZoneDemandSensor, "_attr_entity_registry_enabled_default", True):
        yield


@pytest.mark.parametrize("demand", [0, 35, 100])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_demand_sensor_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    demand: int,
) -> None:
    """The basement zone demand sensor updates when the S30 reports a new demand."""
    zone_id: int = 2
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T_ZONE_DEMAND")
    assert entity_id is not None

    await send_lennox_message({"zones": [{"id": zone_id, "status": {"demand": demand}}]})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == str(demand)
