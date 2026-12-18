from datetime import timedelta
from unittest.mock import patch

from freezegun.api import FrozenDateTimeFactory
from lennoxs30api import lennox_system
import pytest

from custom_components.lennoxs30 import DOMAIN, DS_CONNECTED, DS_LOGIN_FAILED, DS_RETRY_WAIT, Manager
from custom_components.lennoxs30.base_entity import S30BaseEntityMixin
from custom_components.lennoxs30.const import CONF_CLOUD_CONNECTION
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, STATE_UNAVAILABLE, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import Entity

from tests.conftest import LennoxMessageSender, MockLennoxApi, create_lennox_config_entry

# The zone temperature sensor stands in for any entity using S30BaseEntityMixin.
ZONE_TEMPERATURE_UNIQUE_ID = "HD21212121_0_T"
CLOUD_PRESENCE_POLL_INTERVAL = timedelta(seconds=301)


@pytest.fixture(name="platform_sensor")
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


def _zone_temperature_state(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> str:
    entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, ZONE_TEMPERATURE_UNIQUE_ID)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


@pytest.mark.usefixtures("platform_sensor", "load_lennox_config_entry")
async def test_entity_unavailable_while_disconnected(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, mock_lennox_api: MockLennoxApi
) -> None:
    """Entities are unavailable while the connection to the S30 is lost and recover when it reconnects."""
    with patch("custom_components.lennoxs30.RETRY_INTERVAL_SECONDS", 0.01):
        await mock_lennox_api.async_disconnect()
        await hass.async_block_till_done()
        assert _zone_temperature_state(hass, entity_registry) == STATE_UNAVAILABLE

        await mock_lennox_api.async_reconnect()
        await hass.async_block_till_done()
        assert _zone_temperature_state(hass, entity_registry) == "20.5"


@pytest.mark.parametrize(
    "lennox_config_entry",
    [create_lennox_config_entry(**{CONF_CLOUD_CONNECTION: True, CONF_EMAIL: "cloud@example.com", CONF_PASSWORD: "test-password"})],
    ids=["cloud"],
)
@pytest.mark.usefixtures("platform_sensor", "load_lennox_config_entry")
async def test_entity_unavailable_while_cloud_offline(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_lennox_api: MockLennoxApi,
    send_lennox_message: LennoxMessageSender,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Entities are unavailable while Lennox reports the system offline in the cloud."""
    # The first message pump cycle starts the integration's cloud presence poll timer.
    await send_lennox_message({})
    assert _zone_temperature_state(hass, entity_registry) == "20.5"

    freezer.tick(CLOUD_PRESENCE_POLL_INTERVAL)
    await mock_lennox_api.async_set_cloud_status("offline")
    await hass.async_block_till_done()
    assert _zone_temperature_state(hass, entity_registry) == STATE_UNAVAILABLE

    freezer.tick(CLOUD_PRESENCE_POLL_INTERVAL)
    await mock_lennox_api.async_set_cloud_status("online")
    await hass.async_block_till_done()
    assert _zone_temperature_state(hass, entity_registry) == "20.5"


# Combines the mixin with Entity so the mixin's __init__ runs in tests
class TestEntity(S30BaseEntityMixin, Entity):
    __test__ = False


@pytest.mark.asyncio
async def test_s30_base_entity_init(hass, manager: Manager, caplog):
    system = manager.api.system_list[0]
    c = TestEntity(manager, system)
    assert c._manager == manager
    assert c._system == system
    assert c.available
    assert not c.should_poll
    assert c.update()


@pytest.mark.asyncio
async def test_s30_base_entity_has_entity_name(hass, manager: Manager):
    """The mixin overrides Entity's has_entity_name default of False."""
    c = TestEntity(manager, manager.api.system_list[0])
    assert c.has_entity_name is True


@pytest.mark.asyncio
async def test_s30_base_entity_log_name(hass, manager: Manager):
    """log_name is the unique_id until the entity has an entity_id, then the entity_id."""
    c = TestEntity(manager, manager.api.system_list[0])
    c._attr_unique_id = "HD21212121_0_T"
    assert c.log_name == "HD21212121_0_T"
    c.entity_id = "sensor.basement_system_zone_temperature"
    assert c.log_name == "sensor.basement_system_zone_temperature"


@pytest.mark.asyncio
async def test_s30_base_entity_subscription(hass, manager: Manager, caplog):
    system: lennox_system = manager.api.system_list[0]
    assert manager.connected
    c = TestEntity(manager, system)
    await c.async_added_to_hass()

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_RETRY_WAIT)
        assert update_callback.call_count == 1
        assert not c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_CONNECTED)
        assert update_callback.call_count == 1
        assert c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_CONNECTED)
        assert update_callback.call_count == 0
        assert c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_LOGIN_FAILED)
        assert update_callback.call_count == 1
        assert not c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_LOGIN_FAILED)
        assert update_callback.call_count == 0
        assert not c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_CONNECTED)
        assert update_callback.call_count == 1
        assert c.available
        system.attr_updater({"status": "online"}, "status", "cloud_status")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 2
        assert c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        system.attr_updater({"status": "offline"}, "status", "cloud_status")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 1
        assert not c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        system.attr_updater({"status": None}, "status", "cloud_status")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 1
        assert c.available

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        system.attr_updater({"status": "otherValue"}, "status", "cloud_status")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 1
        assert c.available
