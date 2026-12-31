"""Tests the manager class."""

import asyncio
import logging
import time
from unittest import mock
from unittest.mock import PropertyMock, patch

from lennoxs30api.s30api_async import lennox_system
from lennoxs30api.s30exception import EC_COMMS_ERROR, EC_CONFIG_TIMEOUT, EC_HTTP_ERR, EC_LOGIN, EC_UNAUTHORIZED, S30Exception
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lennoxs30 import (
    DS_CONNECTED,
    DS_CONNECTING,
    DS_DISCONNECTED,
    DS_LOGIN_FAILED,
    DS_RETRY_WAIT,
    RETRY_INTERVAL_SECONDS,
    Manager,
)
from custom_components.lennoxs30.const import LENNOX_DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

from tests.conftest import conftest_close_coroutine


@pytest.mark.asyncio
async def test_manager_configuration_initialization_cloud_offline(manager: Manager, caplog):
    """Verify configuration initialization completes when the cloud is offline."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "offline"
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        with patch.object(manager, "message_pump") as message_pump:
            message_pump.return_value = False
            await manager.configuration_initialization()
            assert len(caplog.records) == 1
            assert system.sysId in caplog.messages[0]
            assert "offline" in caplog.messages[0]


@pytest.mark.asyncio
async def test_manager_configuration_initialization_cloud_online(manager: Manager, caplog):
    """Verify configuration initialization completes when the cloud is online."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        with patch.object(manager, "message_pump") as message_pump:
            message_pump.return_value = False
            await manager.configuration_initialization()
            assert len(caplog.records) == 0


@pytest.mark.asyncio
async def test_manager_configuration_initialization(manager: Manager, caplog):
    """Verify configuration initialization loads the system configuration."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    with caplog.at_level(logging.DEBUG), patch.object(manager, "message_pump") as message_pump:
        message_pump.return_value = False
        with patch.object(system, "config_complete") as config_complete, patch("asyncio.sleep") as sleep:
            config_complete.side_effect = [False, True]
            caplog.clear()
            await manager.configuration_initialization()
            assert len(caplog.records) == 3
            assert "configuration_initialization waiting for zone config to arrive host" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

            assert "configuration_initialization waiting for zone config to arrive host" in caplog.records[1].message
            assert manager._ip_address in caplog.records[1].message

            assert sleep.call_count == 1
            assert sleep.mock_calls[0].args[0] == 1.0

            assert "configuration_initialization host" in caplog.records[2].message
            assert system.sysId in caplog.records[2].message

    with caplog.at_level(logging.WARNING), patch.object(manager, "message_pump") as message_pump:
        message_pump.return_value = False
        with patch.object(system, "config_complete") as config_complete, patch("asyncio.sleep") as sleep:
            config_complete.return_value = False
            caplog.clear()
            ex: S30Exception = None
            try:
                await manager.configuration_initialization()
            except S30Exception as exc:
                ex = exc
            assert sleep.call_count == manager._conf_init_wait_time - 1
            assert ex is not None
            assert ex.error_code == EC_CONFIG_TIMEOUT
            assert "Timeout waiting for configuration data from Lennox - this sometimes happens" in ex.message
            assert "Consult the readme for more details" in ex.message


@pytest.mark.asyncio
@pytest.mark.parametrize("blank_name", ["", "   "])
async def test_manager_configuration_initialization_accepts_blank_zone_name(manager: Manager, caplog, blank_name: str):
    """Verify a blank zone name, as sent by non-zoned systems, completes initialization without waiting."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    active_zone = next(zone for zone in system.zone_list if zone.is_zone_active())
    active_zone.name = blank_name

    with (
        caplog.at_level(logging.WARNING),
        patch.object(manager, "message_pump", return_value=True) as message_pump,
        patch.object(system, "config_complete", return_value=True),
    ):
        caplog.clear()
        await manager.configuration_initialization()
        await manager.create_devices()

    assert message_pump.call_count == 1
    assert not any("name" in record.getMessage() for record in caplog.records)


@pytest.mark.asyncio
async def test_manager_configuration_initialization_proceeds_without_zone_names_after_timeout(manager: Manager, caplog):
    """Verify configuration initialization waits for zone config, then proceeds with active zones."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    active_zone = next(zone for zone in system.zone_list if zone.is_zone_active())
    active_zone.name = None
    manager._conf_init_wait_time = 2

    with (
        caplog.at_level(logging.WARNING),
        patch.object(manager, "message_pump", return_value=False) as message_pump,
        patch.object(system, "config_complete", return_value=True),
        patch("asyncio.sleep"),
    ):
        caplog.clear()
        await manager.configuration_initialization()

    assert message_pump.call_count == 2
    assert any("timed out waiting for zone names" in record.getMessage() for record in caplog.records)


@pytest.mark.asyncio
async def test_manager_configuration_initialization_waits_for_zone_name_when_it_arrives(manager: Manager, caplog):
    """Verify configuration initialization keeps waiting and completes cleanly once a zone name arrives."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    active_zone = next(zone for zone in system.zone_list if zone.is_zone_active())
    active_zone.name = None
    manager._conf_init_wait_time = 5

    calls = 0

    async def fake_message_pump() -> bool:
        nonlocal calls
        calls += 1
        if calls == 2:
            active_zone.name = "Zone 1"
        return True

    with (
        caplog.at_level(logging.WARNING),
        patch.object(manager, "message_pump", side_effect=fake_message_pump),
        patch.object(system, "config_complete", return_value=True),
        patch("asyncio.sleep"),
    ):
        caplog.clear()
        await manager.configuration_initialization()

    assert calls == 2
    assert len(caplog.records) == 0


@pytest.mark.asyncio
async def test_manager_configuration_initialization_wall_clock_timeout_proceeds_with_active_zones(manager: Manager, caplog):
    """Verify continuous incoming messages still honor the wall-clock timeout and proceed with active zones."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    active_zone = next(zone for zone in system.zone_list if zone.is_zone_active())
    active_zone.name = None
    manager._conf_init_wait_time = 30

    with (
        caplog.at_level(logging.WARNING),
        patch.object(manager, "message_pump", return_value=True) as message_pump,
        patch.object(system, "config_complete", return_value=True),
        patch("custom_components.lennoxs30.time.monotonic", side_effect=[0.0, 10.0, 20.0, 30.0]),
    ):
        caplog.clear()
        await manager.configuration_initialization()

    assert message_pump.call_count == 2
    assert any("timed out waiting for zone names" in record.getMessage() for record in caplog.records)


@pytest.mark.asyncio
async def test_manager_configuration_initialization_wall_clock_timeout_raises_without_active_zones(manager: Manager):
    """Verify continuous incoming messages still raise EC_CONFIG_TIMEOUT if config never completes."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    manager._conf_init_wait_time = 30

    with (
        patch.object(manager, "message_pump", return_value=True) as message_pump,
        patch.object(system, "config_complete", return_value=False),
        patch("custom_components.lennoxs30.time.monotonic", side_effect=[0.0, 15.0, 30.0]),
        pytest.raises(S30Exception) as exc_info,
    ):
        await manager.configuration_initialization()

    assert message_pump.call_count == 1
    assert exc_info.value.error_code == EC_CONFIG_TIMEOUT


@pytest.mark.asyncio
async def test_manager_create_devices_warns_for_active_zone_without_name(manager: Manager, caplog):
    """Verify create_devices logs a warning with a fallback name for an active zone that has no name."""
    system: lennox_system = manager.api.system_list[0]
    active_zone = next(zone for zone in system.zone_list if zone.is_zone_active())
    active_zone.name = None

    with caplog.at_level(logging.WARNING):
        await manager.create_devices()

    messages = [record.getMessage() for record in caplog.records if "missing name" in record.getMessage()]
    assert len(messages) == 1
    assert f"zone_id [{active_zone.id}]" in messages[0]
    assert f"Zone {active_zone.id}" in messages[0]


class CloudPresence:
    """Helper class for testing."""

    def __init__(self, system: lennox_system):
        """Store the system whose cloud status is toggled."""
        self.system = system

    def toggle_cloud_status(self):
        """Flip the system's cloud status between online and offline."""
        if self.system.cloud_status == "offline":
            self.system.cloud_status = "online"
        else:
            self.system.cloud_status = "offline"


@pytest.mark.asyncio
async def test_manager_update_cloud_presence(manager: Manager, caplog):
    """Verify update_cloud_presence polls and subscribes based on cloud status changes."""
    system: lennox_system = manager.api.system_list[0]
    system.cloud_status = "online"
    manager.last_cloud_presence_poll = 1
    with caplog.at_level(logging.DEBUG), patch.object(system, "update_system_online_cloud") as update_system_online_cloud:
        update_system_online_cloud.return_value = False
        caplog.clear()
        await manager.update_cloud_presence()
        assert len(caplog.records) == 1
        assert "update_cloud_presence sysId" in caplog.records[0].message
        assert system.sysId in caplog.records[0].message
        assert update_system_online_cloud.call_count == 1

    manager.last_cloud_presence_poll = time.time()
    with caplog.at_level(logging.DEBUG), patch.object(system, "update_system_online_cloud") as update_system_online_cloud:
        update_system_online_cloud.return_value = False
        caplog.clear()
        await manager.update_cloud_presence()
        assert len(caplog.records) == 0
        assert update_system_online_cloud.call_count == 0

    manager.last_cloud_presence_poll = 1
    with (
        caplog.at_level(logging.ERROR),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        update_system_online_cloud.side_effect = S30Exception("simulated error", 100, 1)
        caplog.clear()
        await manager.update_cloud_presence()
        assert update_system_online_cloud.call_count == 1
        assert len(caplog.records) == 1
        assert "simulated error" in caplog.messages[0]
        assert "100" in caplog.messages[0]
        assert "update_cloud_presence" in caplog.messages[0]
        assert system.sysId in caplog.messages[0]

    manager.last_cloud_presence_poll = 1
    with (
        caplog.at_level(logging.ERROR),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        update_system_online_cloud.side_effect = ValueError()
        caplog.clear()
        await manager.update_cloud_presence()
        assert update_system_online_cloud.call_count == 1
        assert len(caplog.records) == 1
        assert "unexpected exception" in caplog.messages[0]
        assert "update_cloud_presence" in caplog.messages[0]
        assert system.sysId in caplog.messages[0]

    # Cloud status online -> offline
    manager.last_cloud_presence_poll = 1
    with (
        caplog.at_level(logging.ERROR),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        caplog.clear()
        system.cloud_status = "online"
        cp = CloudPresence(system)
        update_system_online_cloud.side_effect = cp.toggle_cloud_status
        await manager.update_cloud_presence()
        assert system.cloud_status == "offline"
        assert update_system_online_cloud.call_count == 1
        assert len(caplog.records) == 1
        assert "cloud status changed to offline for sysId" in caplog.messages[0]
        assert system.sysId in caplog.messages[0]
        assert mock_subscribe.call_count == 0

    # Cloud status offline -> online
    manager.last_cloud_presence_poll = 1
    with (
        caplog.at_level(logging.INFO),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        caplog.clear()
        system.cloud_status = "offline"
        cp = CloudPresence(system)
        update_system_online_cloud.side_effect = cp.toggle_cloud_status
        await manager.update_cloud_presence()
        assert system.cloud_status == "online"
        assert update_system_online_cloud.call_count == 1
        assert len(caplog.records) == 1
        assert "cloud status changed to online for sysId" in caplog.messages[0]
        assert system.sysId in caplog.messages[0]
        assert mock_subscribe.call_count == 1

    # Cloud status offline -> online, S30exception on resubscribe
    manager.last_cloud_presence_poll = 1
    with (
        caplog.at_level(logging.INFO),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        manager._reinitialize = False
        caplog.clear()
        system.cloud_status = "offline"
        cp = CloudPresence(system)
        update_system_online_cloud.side_effect = cp.toggle_cloud_status
        mock_subscribe.side_effect = S30Exception("simulated error", 10, 0)
        await manager.update_cloud_presence()
        assert system.cloud_status == "online"
        assert update_system_online_cloud.call_count == 1
        assert update_system_online_cloud.call_count == 1

        assert len(caplog.records) == 2
        assert "cloud status changed to online for sysId" in caplog.messages[0]
        assert system.sysId in caplog.messages[0]
        assert "update_cloud_presence resubscribe error" in caplog.messages[1]
        assert system.sysId in caplog.messages[1]
        assert manager._reinitialize is True

    # Cloud status offline -> online, exception on resubscribe
    manager.last_cloud_presence_poll = 1
    with (
        caplog.at_level(logging.INFO),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        manager._reinitialize = False
        caplog.clear()
        system.cloud_status = "offline"
        cp = CloudPresence(system)
        update_system_online_cloud.side_effect = cp.toggle_cloud_status
        mock_subscribe.side_effect = ValueError()
        await manager.update_cloud_presence()
        assert system.cloud_status == "online"
        assert update_system_online_cloud.call_count == 1
        assert mock_subscribe.call_count == 1

        assert len(caplog.records) == 2
        assert "cloud status changed to online for sysId" in caplog.messages[0]
        assert system.sysId in caplog.messages[0]
        assert "update_cloud_presence resubscribe error unexpected exception" in caplog.messages[1]
        assert system.sysId in caplog.messages[1]
        assert manager._reinitialize is True

    # No last poll, should not poll just update counter
    manager.last_cloud_presence_poll = None
    with (
        caplog.at_level(logging.INFO),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        manager._reinitialize = False
        caplog.clear()
        await manager.update_cloud_presence()
        assert update_system_online_cloud.call_count == 0
        assert mock_subscribe.call_count == 0
        assert manager.last_cloud_presence_poll is not None
        assert time.time() - 10.0 < manager.last_cloud_presence_poll < time.time()
        assert len(caplog.records) == 0
        assert manager._reinitialize is False

    # No last poll, should not poll just update counter
    manager.last_cloud_presence_poll = time.time() - 610
    with (
        caplog.at_level(logging.INFO),
        patch.object(system, "update_system_online_cloud") as update_system_online_cloud,
        patch.object(manager.api, "subscribe") as mock_subscribe,
    ):
        manager._reinitialize = False
        caplog.clear()
        await manager.update_cloud_presence()
        assert update_system_online_cloud.call_count == 1
        assert mock_subscribe.call_count == 0
        assert manager.last_cloud_presence_poll is not None
        assert time.time() - 10.0 < manager.last_cloud_presence_poll < time.time()
        assert len(caplog.records) == 0
        assert manager._reinitialize is False


@pytest.mark.asyncio
async def test_manager_metric_units(hass: HomeAssistant, manager: Manager):
    """Verify the manager reports metric units when Home Assistant uses metric."""
    assert hass.config.units is METRIC_SYSTEM
    assert manager.is_metric is True


@pytest.mark.asyncio
async def test_manager_us_customary_units(hass: HomeAssistant, manager_us_customary_units: Manager):
    """Verify the manager reports non-metric units when Home Assistant uses US customary."""
    assert hass.config.units is US_CUSTOMARY_SYSTEM
    assert manager_us_customary_units.is_metric is False


@pytest.mark.asyncio
async def test_manager_s30_initialize(hass: HomeAssistant, manager_us_customary_units: Manager):
    """Verify s30_initialize sets the connecting and connected states and forwards entry setups."""
    manager = manager_us_customary_units
    with (
        patch.object(manager, "update_state") as update_state,
        patch.object(manager, "connect_subscribe") as connect_subscribe,
        patch.object(manager, "configuration_initialization") as configuration_initialization,
        patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
    ):
        create_task.return_value = "AWAITABLE_TASK"
        with (
            patch.object(hass.config_entries, "async_forward_entry_setups") as forward_entry_setups,
            patch.object(manager, "create_devices") as create_devices,
        ):
            await manager.s30_initialize()

            assert update_state.call_count == 2
            assert update_state.mock_calls[0].args[0] == DS_CONNECTING
            assert update_state.mock_calls[1].args[0] == DS_CONNECTED

            assert connect_subscribe.call_count == 1
            assert len(connect_subscribe.mock_calls[0].args) == 0

            assert configuration_initialization.call_count == 1
            assert len(configuration_initialization.mock_calls[0].args) == 0

            assert create_task.call_count == 1
            assert create_task.mock_calls[0].args[0].__name__ == "message_pump_task"
            assert manager._retrieve_task == "AWAITABLE_TASK"
            assert create_devices.call_count == 1
            assert len(create_devices.mock_calls[0].args) == 0

            assert forward_entry_setups.call_count == 1


@pytest.mark.asyncio
async def test_manager_s30_initialize_retry_task(manager_us_customary_units: Manager):
    """Verify the S30 initialize retry task re-runs initialization until it succeeds."""
    manager = manager_us_customary_units
    with (
        patch.object(manager, "update_state") as update_state,
        patch("asyncio.sleep") as sleep,
        patch.object(manager, "s30_initialize") as _,
    ):
        await manager.initialize_retry_task()
        assert update_state.call_count == 3
        assert update_state.mock_calls[0].args[0] == DS_RETRY_WAIT
        assert update_state.mock_calls[1].args[0] == DS_CONNECTING
        assert update_state.mock_calls[2].args[0] == DS_CONNECTED

        assert sleep.call_count == 1
        assert sleep.mock_calls[0].args[0] == RETRY_INTERVAL_SECONDS

    with (
        patch.object(manager, "update_state") as update_state,
        patch("asyncio.sleep") as sleep,
        patch.object(manager, "s30_initialize") as s30_initialize,
    ):
        s30_initialize.side_effect = S30Exception("bad username", EC_LOGIN, 0)
        await manager.initialize_retry_task()
        assert update_state.call_count == 3

        assert update_state.mock_calls[0].args[0] == DS_RETRY_WAIT
        assert update_state.mock_calls[1].args[0] == DS_CONNECTING
        assert update_state.mock_calls[2].args[0] == DS_LOGIN_FAILED

        assert sleep.call_count == 1
        assert sleep.mock_calls[0].args[0] == RETRY_INTERVAL_SECONDS

    with (
        patch.object(manager, "update_state") as update_state,
        patch("asyncio.sleep") as sleep,
        patch.object(manager, "s30_initialize") as s30_initialize,
    ):
        s30_initialize.side_effect = [
            S30Exception("configuration timeout", EC_CONFIG_TIMEOUT, 0),
            S30Exception("network error", EC_COMMS_ERROR, 0),
            mock.DEFAULT,
        ]
        await manager.initialize_retry_task()
        assert update_state.call_count == 7

        assert update_state.mock_calls[0].args[0] == DS_RETRY_WAIT
        assert update_state.mock_calls[1].args[0] == DS_CONNECTING

        assert update_state.mock_calls[2].args[0] == DS_RETRY_WAIT
        assert update_state.mock_calls[3].args[0] == DS_CONNECTING

        assert update_state.mock_calls[4].args[0] == DS_RETRY_WAIT
        assert update_state.mock_calls[5].args[0] == DS_CONNECTING
        assert update_state.mock_calls[6].args[0] == DS_CONNECTED

        assert sleep.call_count == 3
        assert sleep.mock_calls[0].args[0] == RETRY_INTERVAL_SECONDS
        assert sleep.mock_calls[1].args[0] == RETRY_INTERVAL_SECONDS


@pytest.mark.asyncio
async def test_manager_connect(manager_us_customary_units: Manager):
    """Verify connect updates the connection state and subscribes on success."""
    manager = manager_us_customary_units
    with patch.object(manager.api, "serverConnect") as server_connect:
        await manager.connect()
        assert server_connect.call_count == 1
        assert len(server_connect.mock_calls[0].args) == 0


@pytest.mark.asyncio
async def test_manager_connect_subscribe(manager_us_customary_units: Manager):
    """Verify connect_subscribe subscribes to the system and reports connection state."""
    manager = manager_us_customary_units
    system: lennox_system = manager.api.system_list[0]
    with patch.object(manager.api, "serverConnect") as server_connect, patch.object(manager.api, "subscribe") as subscribe:
        await manager.connect_subscribe()
        assert server_connect.call_count == 1
        assert len(server_connect.mock_calls[0].args) == 0

        assert subscribe.call_count == 1
        assert len(subscribe.mock_calls[0].args) == 1
        assert subscribe.mock_calls[0].args[0] == system


@pytest.mark.asyncio
async def test_manager_reinitialize_task(manager_us_customary_units: Manager, caplog):
    """Verify the reinitialize task retries initialization and logs progress."""
    manager = manager_us_customary_units
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with (
            patch.object(manager, "update_state") as update_state,
            patch.object(manager, "connect_subscribe") as connect_subscribe,
            patch.object(manager, "message_pump_task") as message_pump_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
        ):
            create_task.return_value = "AWAITABLE_TASK"
            await manager.reinitialize_task()
            assert connect_subscribe.call_count == 1
            assert len(connect_subscribe.mock_calls[0].args) == 0
            assert update_state.call_count == 2
            assert update_state.mock_calls[0].args[0] == DS_CONNECTING
            assert update_state.mock_calls[1].args[0] == DS_CONNECTED

            assert create_task.call_count == 1
            assert message_pump_task.call_count == 1
            assert manager._retrieve_task == "AWAITABLE_TASK"
    with caplog.at_level(logging.ERROR):
        caplog.clear()
        with (
            patch.object(manager, "update_state") as update_state,
            patch.object(manager, "message_pump_task") as message_pump_task,
            patch.object(manager, "connect_subscribe") as connect_subscribe,
        ):
            connect_subscribe.side_effect = [S30Exception("Network Error", EC_COMMS_ERROR, 0), mock.DEFAULT]
            with patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task, patch("asyncio.sleep") as sleep:
                await manager.reinitialize_task()
                assert connect_subscribe.call_count == 2
                assert len(connect_subscribe.mock_calls[0].args) == 0
                assert update_state.call_count == 4
                assert update_state.mock_calls[0].args[0] == DS_CONNECTING
                assert update_state.mock_calls[1].args[0] == DS_RETRY_WAIT
                assert update_state.mock_calls[2].args[0] == DS_CONNECTING
                assert update_state.mock_calls[3].args[0] == DS_CONNECTED

                assert sleep.call_count == 1
                assert sleep.mock_calls[0].args[0] == RETRY_INTERVAL_SECONDS

                assert create_task.call_count == 1
                assert message_pump_task.call_count == 1

                assert len(caplog.records) == 1
                assert "reinitialize_task host" in caplog.records[0].message
                assert "Network Error" in caplog.text
                assert manager._ip_address in caplog.records[0].message

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        with patch.object(manager, "update_state") as update_state, patch.object(manager, "connect_subscribe") as connect_subscribe:
            connect_subscribe.side_effect = S30Exception("Bad Login", EC_LOGIN, 0)
            with patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task:
                ex: HomeAssistantError = None
                try:
                    await manager.reinitialize_task()
                except HomeAssistantError as hae:
                    ex = hae
                assert ex is not None
                assert "unable to login" in str(ex)
                assert manager._ip_address in str(ex)

                assert connect_subscribe.call_count == 1
                assert len(connect_subscribe.mock_calls[0].args) == 0
                assert update_state.call_count == 1
                assert update_state.mock_calls[0].args[0] == DS_CONNECTING


@pytest.mark.asyncio
async def test_manager_message_pump_task(manager_us_customary_units: Manager, caplog):
    """Verify message_pump_task enters retries on failure and exits on shutdown."""
    manager = manager_us_customary_units
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.return_value = True
            event_wait_mp_wakeup.return_value = False
            get_reinitialize.side_effect = [False, True, True]
            await manager.message_pump_task()
            assert sleep.call_count == 0

            assert message_pump.call_count == 1
            assert len(message_pump.mock_calls[0].args) == 0

            assert event_wait_mp_wakeup.call_count == 1
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval

            assert update_cloud_presence.call_count == 0

            assert update_state.call_count == 1
            assert update_state.mock_calls[0].args[0] == DS_DISCONNECTED

            assert create_task.call_count == 1
            assert reinitialize_task.call_count == 1

            assert len(caplog.records) == 1
            assert "message_pump_task host" in caplog.records[0].message
            assert "is exiting - to enter retries" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

    manager.api.isLANConnection = False
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.return_value = True
            event_wait_mp_wakeup.return_value = False
            get_reinitialize.side_effect = [False, True, True]
            await manager.message_pump_task()
            assert sleep.call_count == 0

            assert message_pump.call_count == 1
            assert len(message_pump.mock_calls[0].args) == 0

            assert event_wait_mp_wakeup.call_count == 1
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval

            assert update_cloud_presence.call_count == 1
            assert len(update_cloud_presence.mock_calls[0].args) == 0

            assert update_state.call_count == 1
            assert update_state.mock_calls[0].args[0] == DS_DISCONNECTED

            assert create_task.call_count == 1
            assert reinitialize_task.call_count == 1

            assert len(caplog.records) == 1
            assert "message_pump_task host" in caplog.records[0].message
            assert "is exiting - to enter retries" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

    manager.api.isLANConnection = True
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.return_value = False
            event_wait_mp_wakeup.return_value = False
            get_reinitialize.side_effect = [False, True, True]
            await manager.message_pump_task()
            assert sleep.call_count == 0

            assert message_pump.call_count == 1
            assert len(message_pump.mock_calls[0].args) == 0

            assert event_wait_mp_wakeup.call_count == 2
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval
            assert event_wait_mp_wakeup.mock_calls[1].args[0] == manager._poll_interval

            assert update_cloud_presence.call_count == 0

            assert update_state.call_count == 1
            assert update_state.mock_calls[0].args[0] == DS_DISCONNECTED

            assert create_task.call_count == 1
            assert reinitialize_task.call_count == 1

            assert len(caplog.records) == 1
            assert "message_pump_task host" in caplog.records[0].message
            assert "is exiting - to enter retries" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.return_value = False
            event_wait_mp_wakeup.return_value = True
            get_reinitialize.side_effect = [False, False, True, True]
            await manager.message_pump_task()
            assert sleep.call_count == 1
            assert sleep.mock_calls[0].args[0] == manager._fast_poll_interval

            assert message_pump.call_count == 2
            assert len(message_pump.mock_calls[0].args) == 0
            assert len(message_pump.mock_calls[1].args) == 0

            assert event_wait_mp_wakeup.call_count == 2
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval
            assert event_wait_mp_wakeup.mock_calls[1].args[0] == manager._poll_interval

            assert update_cloud_presence.call_count == 0

            assert update_state.call_count == 1
            assert update_state.mock_calls[0].args[0] == DS_DISCONNECTED

            assert create_task.call_count == 1
            assert reinitialize_task.call_count == 1

            assert len(caplog.records) == 1

            assert "message_pump_task host" in caplog.records[0].message
            assert "is exiting - to enter retries" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.side_effect = S30Exception("Network Error", EC_COMMS_ERROR, 0)
            event_wait_mp_wakeup.return_value = True
            get_reinitialize.side_effect = [False, True, True]
            await manager.message_pump_task()
            assert sleep.call_count == 0

            assert message_pump.call_count == 1
            assert len(message_pump.mock_calls[0].args) == 0

            assert event_wait_mp_wakeup.call_count == 2
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval
            assert event_wait_mp_wakeup.mock_calls[1].args[0] == manager._poll_interval

            assert update_cloud_presence.call_count == 0

            assert update_state.call_count == 1
            assert update_state.mock_calls[0].args[0] == DS_DISCONNECTED

            assert create_task.call_count == 1
            assert reinitialize_task.call_count == 1

            assert len(caplog.records) == 2
            assert "message_pump_task host" in caplog.records[0].message
            assert "unexpected exception" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

            assert "message_pump_task host" in caplog.records[1].message
            assert "is exiting - to enter retries" in caplog.records[1].message
            assert manager._ip_address in caplog.records[1].message

    with caplog.at_level(logging.DEBUG):
        manager._shutdown = True
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.return_value = True
            event_wait_mp_wakeup.return_value = False
            get_reinitialize.side_effect = [False, True, True]
            await manager.message_pump_task()
            assert sleep.call_count == 0

            assert message_pump.call_count == 0

            assert event_wait_mp_wakeup.call_count == 1
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval

            assert update_cloud_presence.call_count == 0

            assert update_state.call_count == 0

            assert create_task.call_count == 0
            assert reinitialize_task.call_count == 0

            assert len(caplog.records) == 1
            assert "message_pump_task host" in caplog.records[0].message
            assert "is exiting to shutdown" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

    manager._shutdown = False

    manager._fast_poll_count = 5
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.return_value = False
            event_wait_mp_wakeup.return_value = True
            get_reinitialize.side_effect = [False, False, False, False, False, False, True, True]
            await manager.message_pump_task()
            assert sleep.call_count == 4
            assert sleep.mock_calls[0].args[0] == manager._fast_poll_interval
            assert sleep.mock_calls[1].args[0] == manager._fast_poll_interval
            assert sleep.mock_calls[2].args[0] == manager._fast_poll_interval
            assert sleep.mock_calls[3].args[0] == manager._fast_poll_interval

            assert message_pump.call_count == 6

            assert event_wait_mp_wakeup.call_count == 3
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval
            assert event_wait_mp_wakeup.mock_calls[1].args[0] == manager._poll_interval
            assert event_wait_mp_wakeup.mock_calls[2].args[0] == manager._poll_interval

            assert update_cloud_presence.call_count == 0

            assert update_state.call_count == 1
            assert update_state.mock_calls[0].args[0] == DS_DISCONNECTED

            assert create_task.call_count == 1
            assert reinitialize_task.call_count == 1

            assert len(caplog.records) == 1

            assert "message_pump_task host" in caplog.records[0].message
            assert "is exiting - to enter retries" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        with (
            patch("asyncio.sleep") as sleep,
            patch.object(manager, "message_pump") as message_pump,
            patch.object(manager, "update_cloud_presence") as update_cloud_presence,
            patch.object(manager, "event_wait_mp_wakeup") as event_wait_mp_wakeup,
            patch.object(manager, "get_reinitialize") as get_reinitialize,
            patch.object(manager, "reinitialize_task") as reinitialize_task,
            patch("asyncio.create_task", side_effect=conftest_close_coroutine) as create_task,
            patch.object(manager, "update_state") as update_state,
        ):
            message_pump.return_value = True
            event_wait_mp_wakeup.return_value = False
            get_reinitialize.side_effect = [False, True, False]
            await manager.message_pump_task()
            assert sleep.call_count == 0

            assert message_pump.call_count == 1
            assert len(message_pump.mock_calls[0].args) == 0

            assert event_wait_mp_wakeup.call_count == 1
            assert event_wait_mp_wakeup.mock_calls[0].args[0] == manager._poll_interval
            assert update_cloud_presence.call_count == 0
            assert update_state.call_count == 0
            assert create_task.call_count == 0
            assert reinitialize_task.call_count == 0

            assert len(caplog.records) == 1
            assert "message_pump_task host" in caplog.records[0].message
            assert "is exiting - and this should not happen" in caplog.records[0].message
            assert manager._ip_address in caplog.records[0].message


@pytest.mark.asyncio
async def test_manager_message_pump(manager_us_customary_units: Manager, caplog):
    """Verify message_pump handles S30 exceptions and logs them."""
    manager = manager_us_customary_units
    manager._err_cnt = 1
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with patch.object(manager.api, "messagePump") as message_pump:
            message_pump.return_value = True
            with patch.object(manager, "update_state") as update_state:
                res = await manager.message_pump()
                assert res is True

                assert message_pump.call_count == 1
                assert len(message_pump.mock_calls[0].args) == 0

                assert update_state.call_count == 1
                assert update_state.mock_calls[0].args[0] == DS_CONNECTED

                assert len(caplog.records) == 1
                assert "message_pump host" in caplog.records[0].message
                assert "running" in caplog.records[0].message
                assert manager._ip_address in caplog.records[0].message

                assert manager._err_cnt == 0

    manager._reinitialize = False
    manager._err_cnt = 0
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        with patch.object(manager.api, "messagePump") as message_pump:
            message_pump.side_effect = S30Exception("Unauthorized", EC_UNAUTHORIZED, 0)
            with patch.object(manager, "update_state") as update_state:
                res = await manager.message_pump()
                assert res is False
                assert manager._err_cnt == 1
                assert manager._reinitialize is True

                assert message_pump.call_count == 1
                assert len(message_pump.mock_calls[0].args) == 0

                assert update_state.call_count == 0

                assert len(caplog.records) == 1
                assert "message_pump host" in caplog.records[0].message
                assert "unauthorized - trying to relogin" in caplog.records[0].message
                assert manager._ip_address in caplog.records[0].message

    manager._reinitialize = False
    manager._err_cnt = 0
    with caplog.at_level(logging.DEBUG):
        caplog.clear()
        with patch.object(manager.api, "messagePump") as message_pump:
            message_pump.side_effect = S30Exception("Http Error", EC_HTTP_ERR, 0)
            with patch.object(manager, "update_state") as update_state:
                res = await manager.message_pump()
                assert res is False
                assert manager._err_cnt == 1
                assert manager._reinitialize is False

                assert message_pump.call_count == 1
                assert update_state.call_count == 0

                assert len(caplog.records) == 2
                assert "message_pump http error host" in caplog.records[1].message
                assert "Http Error" in caplog.records[1].message
                assert manager._ip_address in caplog.records[1].message

    manager._reinitialize = False
    manager._err_cnt = 0
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        with patch.object(manager.api, "messagePump") as messagePump:
            messagePump.side_effect = S30Exception("Network Error", EC_COMMS_ERROR, 0)
            with patch.object(manager, "update_state") as update_state:
                res = await manager.message_pump()
                assert res is False
                assert manager._err_cnt == 1
                assert manager._reinitialize is False

                assert messagePump.call_count == 1
                assert update_state.call_count == 0

                assert len(caplog.records) == 1
                assert "message_pump communication error host" in caplog.records[0].message
                assert "Network Error" in caplog.records[0].message
                assert manager._ip_address in caplog.records[0].message

    manager._reinitialize = False
    manager._err_cnt = 2
    with caplog.at_level(logging.INFO):
        caplog.clear()
        with patch.object(manager.api, "messagePump") as messagePump:
            messagePump.side_effect = S30Exception("Http Error", EC_HTTP_ERR, 0)
            with patch.object(manager, "update_state") as update_state:
                res = await manager.message_pump()
                assert res is False
                assert manager._err_cnt == 3
                assert manager._reinitialize is True

                assert messagePump.call_count == 1
                assert update_state.call_count == 0

                assert len(caplog.records) == 2
                assert "message_pump error host" in caplog.records[0].message
                assert "Http Error" in caplog.records[0].message
                assert manager._ip_address in caplog.records[0].message

                assert "message_pump encountered [3] consecutive errors" in caplog.records[1].message
                assert manager._ip_address in caplog.records[1].message

    manager._reinitialize = False
    manager._err_cnt = 0
    with caplog.at_level(logging.ERROR):
        caplog.clear()
        with patch.object(manager.api, "messagePump") as messagePump:
            messagePump.side_effect = ValueError("Value Error")
            with patch.object(manager, "update_state") as update_state:
                res = await manager.message_pump()
                assert res is False
                assert manager._err_cnt == 1
                assert manager._reinitialize is False

                assert messagePump.call_count == 1
                assert update_state.call_count == 0

                assert len(caplog.records) == 1
                assert "message_pump unexpected exception host" in caplog.records[0].message
                assert manager._ip_address in caplog.records[0].message


@pytest.mark.asyncio
async def test_manager_publish_callback_triggers_fast_poll(manager_us_customary_units: Manager):
    """A command accepted by the API wakes the message pump so the result is polled sooner."""
    manager = manager_us_customary_units
    manager.mp_wakeup_event.clear()

    manager.api._execute_publish_callbacks("sys-id")

    assert manager.mp_wakeup_event.is_set()


@pytest.mark.asyncio
async def test_manager_get_reinitialize(manager_us_customary_units: Manager):
    """Verify get_reinitialize returns the current reinitialize flag."""
    manager = manager_us_customary_units
    manager._reinitialize = False
    assert manager.get_reinitialize() is False
    manager._reinitialize = True
    assert manager.get_reinitialize() is True


@pytest.mark.asyncio
async def test_manager_async_shutdown_s30_initialize(manager_us_customary_units: Manager):
    """Verify async_shutdown completes while the S30 initialize task is running."""
    manager = manager_us_customary_units
    manager._climate_entities_initialized = True
    with (
        patch.object(manager, "message_pump") as message_pump,
        patch.object(manager, "connect_subscribe"),
        patch.object(manager, "configuration_initialization"),
        patch.object(manager.api, "shutdown"),
    ):
        message_pump.return_value = False

        await manager.s30_initialize()
        ex: asyncio.TimeoutError = None
        # First make sure the retrieve task is actually running
        assert manager._retrieve_task is not None
        assert manager._retrieve_task.done() is False

        shutdown = manager.async_shutdown(None)
        ex = None
        try:
            await asyncio.wait_for(shutdown, timeout=5)
        except TimeoutError as e:
            ex = e
        assert ex is None


@pytest.mark.asyncio
async def test_manager_async_shutdown_reinitialize(manager_us_customary_units: Manager):
    """Verify async_shutdown completes while reinitialization is in progress."""
    manager = manager_us_customary_units
    manager._climate_entities_initialized = True
    with (
        patch.object(manager, "message_pump") as message_pump,
        patch.object(manager, "connect_subscribe"),
        patch.object(manager.api, "shutdown"),
    ):
        message_pump.return_value = False

        await manager.reinitialize_task()
        ex: asyncio.TimeoutError = None
        # First make sure the retrieve task is actually running
        assert manager._retrieve_task is not None
        assert manager._retrieve_task.done() is False

        shutdown = manager.async_shutdown(None)
        ex = None
        try:
            await asyncio.wait_for(shutdown, timeout=5)
        except TimeoutError as e:
            ex = e
        assert ex is None


@pytest.mark.asyncio
async def test_manager_async_shutdown_cancels_retry_tasks(manager_us_customary_units: Manager):
    """Verify async_shutdown cancels pending retry tasks."""
    manager = manager_us_customary_units
    with (
        patch.object(manager, "update_state"),
        patch.object(manager, "connect_subscribe", side_effect=S30Exception("Network Error", EC_COMMS_ERROR, 0)),
        patch.object(manager.api, "shutdown") as api_shutdown,
    ):
        # The initialize retry and a pump-triggered reinitialize can overlap; both must be cancelled.
        manager.start_initialize_retry_task()
        manager._reinit_task = asyncio.create_task(manager.reinitialize_task())
        await asyncio.sleep(0)
        assert manager._init_retry_task.done() is False
        assert manager._reinit_task.done() is False

        await asyncio.wait_for(manager.async_shutdown(None), timeout=5)
        assert manager._init_retry_task.cancelled() is True
        assert manager._reinit_task.cancelled() is True
        assert api_shutdown.call_count == 1


@pytest.mark.asyncio
async def test_manager_unique_id_update_nop(manager_us_customary_units: Manager):
    """Verify unique_id_updates skips updates when they are not applicable."""
    manager = manager_us_customary_units

    with (
        patch.object(manager, "_update_device_unique_ids") as patch_update_device_unique_ids,
        patch.object(manager, "_update_entity_unique_ids") as patch__update_entity_unique_ids,
    ):
        await manager.unique_id_updates()
        assert patch_update_device_unique_ids.call_count == 0
        assert patch__update_entity_unique_ids.call_count == 0

    system = manager.api.system_list[0]
    system.productType = "S40"
    manager.api.isLANConnection = False
    with (
        patch.object(manager, "_update_device_unique_ids") as patch_update_device_unique_ids,
        patch.object(manager, "_update_entity_unique_ids") as patch__update_entity_unique_ids,
    ):
        await manager.unique_id_updates()
        assert patch_update_device_unique_ids.call_count == 0
        assert patch__update_entity_unique_ids.call_count == 0


@pytest.mark.asyncio
async def test_manager_unique_id_update_errors(manager_us_customary_units: Manager, caplog):
    """Verify unique_id_updates logs errors raised while updating unique ids."""
    manager = manager_us_customary_units
    system = manager.api.system_list[0]
    system.productType = "S40"
    with (
        caplog.at_level(logging.ERROR),
        patch.object(manager, "_update_device_unique_ids") as patch_update_device_unique_ids,
        patch.object(manager, "_update_entity_unique_ids") as patch__update_entity_unique_ids,
    ):
        caplog.clear()
        patch__update_entity_unique_ids.side_effect = KeyError("this is the error")
        await manager.unique_id_updates()
        assert patch_update_device_unique_ids.call_count == 1
        assert patch__update_entity_unique_ids.call_count == 1

        assert len(caplog.messages) == 1
        assert "this is the error" in caplog.text
        assert "Failed to update entity unique_ids" in caplog.messages[0]

    with (
        caplog.at_level(logging.ERROR),
        patch.object(manager, "_update_device_unique_ids") as patch_update_device_unique_ids,
        patch.object(manager, "_update_entity_unique_ids") as patch_update_entity_unique_ids,
    ):
        caplog.clear()
        patch_update_device_unique_ids.side_effect = KeyError("this is the error")
        await manager.unique_id_updates()
        assert patch_update_device_unique_ids.call_count == 1
        assert patch_update_entity_unique_ids.call_count == 1

        assert len(caplog.messages) == 1
        assert "this is the error" in caplog.text
        assert "Failed to update device unique_ids" in caplog.messages[0]


@pytest.mark.asyncio
async def test_manager_update_entity_unique_ids(manager_us_customary_units: Manager, hass: HomeAssistant):
    """Verify only this config entry's 123_ lennoxs30 entities are re-keyed to the system unique id."""
    manager = manager_us_customary_units
    system = manager.api.system_list[0]
    entry = MockConfigEntry(domain=LENNOX_DOMAIN)
    entry.add_to_hass(hass)
    manager.config_entry = entry
    other_entry = MockConfigEntry(domain=LENNOX_DOMAIN)
    other_entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)
    to_update = ent_reg.async_get_or_create("sensor", LENNOX_DOMAIN, "123_abc_temp", config_entry=entry)
    already_new = ent_reg.async_get_or_create("sensor", LENNOX_DOMAIN, "SN1234_already", config_entry=entry)
    other_platform = ent_reg.async_get_or_create("sensor", "other", "123_other_platform", config_entry=entry)
    other_config = ent_reg.async_get_or_create("sensor", LENNOX_DOMAIN, "123_other_entry", config_entry=other_entry)

    with patch.object(type(system), "unique_id", new_callable=PropertyMock, return_value="SN1234"):
        await manager._update_entity_unique_ids(system)

    assert ent_reg.async_get(to_update.entity_id).unique_id == "SN1234_abc_temp"
    assert ent_reg.async_get(already_new.entity_id).unique_id == "SN1234_already"
    assert ent_reg.async_get(other_platform.entity_id).unique_id == "123_other_platform"
    assert ent_reg.async_get(other_config.entity_id).unique_id == "123_other_entry"


@pytest.mark.asyncio
async def test_manager_update_device_unique_ids(manager_us_customary_units: Manager, hass: HomeAssistant):
    """Verify only this config entry's 123 and 123_ lennoxs30 device identifiers are re-keyed to the system unique id."""
    manager = manager_us_customary_units
    system = manager.api.system_list[0]
    entry = MockConfigEntry(domain=LENNOX_DOMAIN)
    entry.add_to_hass(hass)
    manager.config_entry = entry
    other_entry = MockConfigEntry(domain=LENNOX_DOMAIN)
    other_entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)

    def add_device(config_entry: MockConfigEntry, identifier: str) -> dr.DeviceEntry:
        # The autouse disable_device_registry fixture stubs the instance method, so call the real class method.
        return dr.DeviceRegistry.async_get_or_create(
            dev_reg, config_entry_id=config_entry.entry_id, identifiers={(LENNOX_DOMAIN, identifier)}
        )

    with_suffix = add_device(entry, "123_zone1")
    bare = add_device(entry, "123")
    already_new = add_device(entry, "SN1234_zone2")
    other_device = add_device(other_entry, "123_zone3")

    with patch.object(type(system), "unique_id", new_callable=PropertyMock, return_value="SN1234"):
        await manager._update_device_unique_ids(system)

    assert dev_reg.async_get(with_suffix.id).identifiers == {(LENNOX_DOMAIN, "SN1234_zone1")}
    assert dev_reg.async_get(bare.id).identifiers == {(LENNOX_DOMAIN, "SN1234")}
    assert dev_reg.async_get(already_new.id).identifiers == {(LENNOX_DOMAIN, "SN1234_zone2")}
    assert dev_reg.async_get(other_device.id).identifiers == {(LENNOX_DOMAIN, "123_zone3")}


# There are problems with Event Loops that makes this test fail.  Needs fixing.
# @pytest.mark.asyncio
# async def test_manager_event_wait_mp_wakeup(manager_us_customary_units: Manager, caplog):
#    loop = asyncio.get_event_loop()
#    manager = manager_us_customary_units
#    res = await manager.event_wait_mp_wakeup(1.0)
#    assert res == False
#
#    manager.mp_wakeup_event.set()
#    res = await manager.event_wait_mp_wakeup(2.0)
#    assert res == True


def test_manager_execute_connection_state_callbacks_continues_after_error(manager: Manager, caplog):
    """Verify a failing connection state callback is logged and does not stop the remaining callbacks."""
    manager.connected = True
    failing = mock.MagicMock(side_effect=KeyError("this is the error"))
    received: list[bool] = []
    manager.register_connection_state_callback(failing)
    manager.register_connection_state_callback(received.append)

    with caplog.at_level(logging.ERROR):
        manager.execute_connection_state_callbacks()

    failing.assert_called_once_with(True)
    assert received == [True]
    assert len(caplog.records) == 1
    assert "execute_connection_state_callbacks - failed" in caplog.messages[0]
    assert "this is the error" in caplog.text
