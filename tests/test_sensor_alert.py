"""Test Sensor Alert."""

from unittest.mock import patch

import pytest

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender


@pytest.fixture(name="platform_sensor", autouse=True)
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.parametrize("alert", ["critical", "warning"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_alert_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    alert: str,
) -> None:
    """The alert sensor reports the system alert and updates when the S30 reports a new one."""
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_ALERT")
    assert entity_id is not None

    await send_lennox_message({"system": {"status": {"alert": alert}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == alert
