"""Tests the cloud connected binary sensor, which follows the Lennox cloud presence of the system."""

from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import CONF_CLOUD_CONNECTION
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from tests.conftest import LennoxMessageSender, MockLennoxApi, create_lennox_config_entry

UNIQUE_ID = "HD21212121_CLOUD_STAT"
# The integration polls cloud presence at most every 300 s.
CLOUD_PRESENCE_POLL_INTERVAL = timedelta(seconds=301)
CLOUD_CONFIG_ENTRY = create_lennox_config_entry(
    **{CONF_CLOUD_CONNECTION: True, CONF_EMAIL: "cloud@example.com", CONF_PASSWORD: "test-password"}
)


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


@pytest.fixture(name="lennox_config_entry")
def lennox_config_entry_fixture():
    """The cloud connected sensor is only created for a cloud connection."""
    return CLOUD_CONFIG_ENTRY


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_cloud_connected_status_registered(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    device_registry: dr.DeviceRegistry,
) -> None:
    """The cloud connected sensor is on while the system is online and belongs to the system device."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON
    assert state.attributes["device_class"] == "connectivity"

    entity_entry = entity_registry.async_get(entity_id)
    assert entity_entry is not None
    assert entity_entry.entity_category == "diagnostic"
    device = device_registry.async_get(entity_entry.device_id)
    assert device is not None
    assert (DOMAIN, "HD21212121") in device.identifiers


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_cloud_connected_status_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_lennox_api: MockLennoxApi,
    send_lennox_message: LennoxMessageSender,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The cloud connected sensor turns off when the system goes offline in the cloud and stays available."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    # The first message pump cycle starts the integration's cloud presence poll timer.
    await send_lennox_message({})

    freezer.tick(CLOUD_PRESENCE_POLL_INTERVAL)
    await mock_lennox_api.async_set_cloud_status("offline")
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_OFF

    freezer.tick(CLOUD_PRESENCE_POLL_INTERVAL)
    await mock_lennox_api.async_set_cloud_status(None)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE

    freezer.tick(CLOUD_PRESENCE_POLL_INTERVAL)
    await mock_lennox_api.async_set_cloud_status("online")
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_ON


@pytest.mark.parametrize(
    ("status", "expect_warning"),
    [(None, False), ("bogus", True)],
    ids=["none", "unexpected"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_cloud_connected_status_unknown_is_unavailable(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_lennox_api: MockLennoxApi,
    send_lennox_message: LennoxMessageSender,
    freezer: FrozenDateTimeFactory,
    caplog: pytest.LogCaptureFixture,
    status: str | None,
    expect_warning: bool,
) -> None:
    """A missing or unexpected cloud status makes the sensor unavailable, and only unexpected values are logged."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({})

    freezer.tick(CLOUD_PRESENCE_POLL_INTERVAL)
    await mock_lennox_api.async_set_cloud_status(status)
    await hass.async_block_till_done()
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNAVAILABLE
    assert ("unexpected cloud status" in caplog.text) is expect_warning
