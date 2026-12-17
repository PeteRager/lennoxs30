"""template conftest."""

# pylint: disable=logging-not-lazy
# pylint: disable=logging-fstring-interpolation
# pylint: disable=global-statement
# pylint: disable=broad-except
# pylint: disable=unused-argument
# pylint: disable=line-too-long
# pylint: disable=invalid-name
# pylint: disable=missing-function-docstring
# pylint: disable=protected-access
import asyncio
from collections import deque
from collections.abc import AsyncGenerator, Awaitable, Callable, Generator
import contextlib
from datetime import timedelta
import json
import logging
import os
from unittest.mock import DEFAULT, AsyncMock, patch

from freezegun.api import FrozenDateTimeFactory
from lennoxs30api.lennox_equipment import lennox_equipment, lennox_equipment_parameter
from lennoxs30api.s30api_async import LENNOX_OUTDOOR_UNIT_HP, LENNOX_PRODUCT_TYPE_S40, lennox_system, s30api_async
from lennoxs30api.s30exception import EC_COMMS_ERROR, EC_UNAUTHORIZED, S30Exception
import pytest
from pytest_homeassistant.common import MockConfigEntry, assert_setup_component, async_fire_time_changed, async_mock_service

from custom_components.lennoxs30 import DOMAIN, DS_CONNECTED, DS_RETRY_WAIT, Manager
from custom_components.lennoxs30.const import (
    CONF_ALLERGEN_DEFENDER_SWITCH,
    CONF_APP_ID,
    CONF_CLOUD_CONNECTION,
    CONF_CREATE_DIAGNOSTICS_SENSORS,
    CONF_CREATE_INVERTER_POWER,
    CONF_CREATE_PARAMETERS,
    CONF_CREATE_SENSORS,
    CONF_FAST_POLL_COUNT,
    CONF_FAST_POLL_INTERVAL,
    CONF_INIT_WAIT_TIME,
    CONF_LOG_MESSAGES_TO_FILE,
    CONF_MESSAGE_DEBUG_FILE,
    CONF_MESSAGE_DEBUG_LOGGING,
    CONF_PII_IN_MESSAGE_LOGS,
)
from homeassistant import config_entries
from homeassistant.components.number import NumberEntity
from homeassistant.components.select import SelectEntity
from homeassistant.components.switch import SwitchEntity
from homeassistant.const import CONF_EMAIL, CONF_HOST, CONF_PASSWORD, CONF_PROTOCOL, CONF_SCAN_INTERVAL, CONF_TIMEOUT
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM, UnitSystem


def conftest_close_coroutine(coro, *args, **kwargs):
    """Side effect for a patched asyncio.create_task that closes the coroutine to avoid never-awaited warnings."""
    if asyncio.iscoroutine(coro):
        coro.close()
    return DEFAULT


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable custom integrations for every test."""
    return


@pytest.fixture(autouse=True)
def disable_device_registry(hass, request):
    """Stub out device registry creation unless the test loads a config entry."""
    # Tests that load the integration through a config entry need the real device registry.
    if "load_lennox_config_entry" in request.fixturenames:
        yield
        return
    device_registry = dr.async_get(hass)
    with patch.object(device_registry, "async_get_or_create"):
        yield


@pytest.fixture
def calls(hass):
    """Track calls to a mock service."""
    return async_mock_service(hass, "test", "automation")


@pytest.fixture
async def start_ha(hass, domains, caplog):
    """Do setup of integration."""
    for domain, value in domains.items():
        with assert_setup_component(value["count"], domain):
            assert await async_setup_component(
                hass,
                domain,
                value["config"],
            )
            await hass.async_block_till_done()
    await hass.async_start()
    await hass.async_block_till_done()


@pytest.fixture
async def caplog_setup_text(caplog):
    """Return setup log of integration."""
    return caplog.text


def loadfile(name: str, sysId: str | None = None) -> json:
    """Load a JSON message from tests/messages, optionally overriding its SenderID."""
    script_dir = os.path.dirname(__file__) + "/messages/"
    file_path = os.path.join(script_dir, name)
    with open(file_path) as f:
        data = json.load(f)
    if sysId is not None:
        data["SenderID"] = sysId
    return data


LOCAL_SYSTEM_ID = "LCC"

# Messages the mocked S30 returns from the message pump, in order, for a local connection.
LOCAL_SYSTEM_MESSAGE_FILES = [
    "system_04_furn_ac_zoning_config.json",
    "system_04_furn_ac_zoning_zones.json",
    "system_04_furn_ac_zoning_equipment.json",
    "device_response_lcc.json",
    "system_04_furn_ac_zoning_indoorAirQuality.json",
    "system_04_furn_ac_zoning_ble.json",
    "reminders.json",
]


def create_lennox_config_entry(**data_overrides) -> MockConfigEntry:
    """Create a config entry for a local connection with all optional entities enabled, overriding any data."""
    return MockConfigEntry(
        domain=DOMAIN,
        version=5,
        title="10.0.0.1",
        unique_id="10.0.0.1",
        data={
            CONF_CLOUD_CONNECTION: False,
            CONF_HOST: "10.0.0.1",
            CONF_APP_ID: "ha_prod",
            CONF_CREATE_SENSORS: True,
            CONF_ALLERGEN_DEFENDER_SWITCH: True,
            CONF_CREATE_INVERTER_POWER: True,
            CONF_CREATE_DIAGNOSTICS_SENSORS: True,
            CONF_CREATE_PARAMETERS: True,
            CONF_PROTOCOL: "https",
            # The mocked message pump long-polls, so no wait between polls is needed.
            CONF_SCAN_INTERVAL: 0,
            CONF_INIT_WAIT_TIME: 30,
            CONF_FAST_POLL_INTERVAL: 1.0,
            CONF_FAST_POLL_COUNT: 5,
            CONF_TIMEOUT: 30,
            CONF_PII_IN_MESSAGE_LOGS: False,
            CONF_MESSAGE_DEBUG_LOGGING: False,
            CONF_LOG_MESSAGES_TO_FILE: False,
            CONF_MESSAGE_DEBUG_FILE: "",
        }
        | data_overrides,
    )


@pytest.fixture(name="lennox_config_entry")
def lennox_config_entry_fixture() -> MockConfigEntry:
    """Config entry for a local connection, parametrize with create_lennox_config_entry to change its data."""
    return create_lennox_config_entry()


def create_lennox_cloud_config_entry() -> MockConfigEntry:
    """Create a config entry for a cloud account, the systems come from the lennox_login_response."""
    return create_lennox_config_entry(
        **{
            CONF_CLOUD_CONNECTION: True,
            CONF_EMAIL: "user@example.com",
            CONF_PASSWORD: "secret",
        }
    )


def lennox_messages_with_files(*names: str) -> list[dict]:
    """Default local system messages followed by the given message files, for use as the lennox_messages parametrization."""
    return [loadfile(name, LOCAL_SYSTEM_ID) for name in (*LOCAL_SYSTEM_MESSAGE_FILES, *names)]


def lennox_messages_s40_with_weather() -> list[dict]:
    """Default local system messages as an S40 that reports weather, for use as the lennox_messages parametrization."""
    s40_message = {
        "SenderID": LOCAL_SYSTEM_ID,
        "MessageType": "PropertyChange",
        "Data": {"system": {"config": {"options": {"productType": LENNOX_PRODUCT_TYPE_S40}}}},
    }
    return [*lennox_messages_with_files(), s40_message, loadfile("weather.json", LOCAL_SYSTEM_ID)]


def lennox_messages_heat_pump() -> list[dict]:
    """Default local system messages with the outdoor unit reported as a heat pump, for use as the lennox_messages parametrization."""
    heat_pump_message = {
        "SenderID": LOCAL_SYSTEM_ID,
        "MessageType": "PropertyChange",
        "Data": {"system": {"config": {"options": {"outdoorUnitType": LENNOX_OUTDOOR_UNIT_HP}}}},
    }
    return [*lennox_messages_with_files(), heat_pump_message]


@pytest.fixture(name="lennox_messages")
def lennox_messages_fixture() -> list[dict]:
    """Messages returned by the mocked S30 message pump, override to change the system configuration."""
    return lennox_messages_with_files()


class MockLennoxApi:
    """Mocked network layer of the lennoxs30api; queued messages are returned by the integration's next message pump.

    Like a LAN S30, the message pump long-polls: when nothing is queued it waits for a message instead of returning at once.
    """

    LONG_POLL_TIMEOUT = 5.0

    def __init__(self, messages: list[dict], login_response: dict | None = None) -> None:
        """Initialise the mock with the messages returned by the first message pumps.

        A login_response is a cloud login, which defines the systems; without one the mock is a local S30 with system LCC.
        """
        self.pending: deque[dict] = deque(messages)
        self._login_response = login_response
        self._queued = asyncio.Event()
        self._processed = asyncio.Event()
        self._closed = False
        self._fail_next_pump = False
        self._connected = True
        self._connect_failed = asyncio.Event()
        self._subscribed = asyncio.Event()
        self._cloud_status = "online"
        self._cloud_status_polled = asyncio.Event()

    async def server_connect(self, api: s30api_async) -> None:
        """Fail with a connection error while disconnected, otherwise set up the cloud homes or the local homes."""
        if not self._connected:
            self._connect_failed.set()
            raise S30Exception("Connection refused", EC_COMMS_ERROR, 0)
        if self._login_response is None:
            api.setup_local_homes()
        else:
            api.process_login_response(self._login_response)
            # The Manager's stop listener calls api.shutdown after these mocks are removed. Without a bearer token shutdown
            # does not try to log out over the real network, as it does not for a local connection.
            api.loginBearerToken = None

    async def subscribe(self, _api: s30api_async, _system: lennox_system) -> None:
        """Record that the integration subscribed to the system."""
        self._subscribed.set()

    async def request_data(self, _api: s30api_async, _target_id: str, additional_parameters: str) -> dict:
        """Answer cloud presence polls; any other request type is not supported by the mock."""
        request = json.loads("{" + additional_parameters + "}")
        if request.get("AdditionalParameters", {}).get("publisherpresence") != "true":
            raise NotImplementedError(f"MockLennoxApi does not handle request [{additional_parameters}]")
        self._cloud_status_polled.set()
        presence = [
            {"id": 0, "endpointId": endpoint["endpointId"], "status": self._cloud_status} for endpoint in request["Data"]["presence"]
        ]
        return {"message": json.dumps({"presence": presence})}

    async def message_pump(self, api: s30api_async) -> bool:
        """Process queued messages, long-polling when none are queued; return False if none were processed."""
        if not self.pending and not self._closed and not self._fail_next_pump:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._queued.wait(), self.LONG_POLL_TIMEOUT)
        self._queued.clear()
        if self._fail_next_pump:
            self._fail_next_pump = False
            raise S30Exception("Unauthorized", EC_UNAUTHORIZED, 0)
        if not self.pending:
            return False
        while self.pending:
            api.processMessage(self.pending.popleft())
        self._processed.set()
        return True

    async def async_receive(self, message: dict, timeout: float = 5) -> None:
        """Queue a message and wait until the integration's message pump has processed it."""
        self._processed.clear()
        self.pending.append(message)
        self._queued.set()
        await asyncio.wait_for(self._processed.wait(), timeout)

    async def async_disconnect(self, timeout: float = 5) -> None:
        """Drop the connection and wait until a reconnect attempt has failed; reconnect before the test ends."""
        self._connected = False
        self._connect_failed.clear()
        self._fail_next_pump = True
        self._queued.set()
        await asyncio.wait_for(self._connect_failed.wait(), timeout)

    async def async_reconnect(self, timeout: float = 5) -> None:
        """Let the integration reconnect and wait until it has resubscribed."""
        self._subscribed.clear()
        self._connected = True
        await asyncio.wait_for(self._subscribed.wait(), timeout)

    async def async_set_cloud_status(self, status: str | None, timeout: float = 5) -> None:
        """Change the system's Lennox cloud presence and wait until the integration polls it.

        A status of None models a presence poll with no status. The integration polls presence at most every 300 s,
        so move time forward before calling this.
        """
        self._cloud_status = status
        self._cloud_status_polled.clear()
        self._queued.set()
        await asyncio.wait_for(self._cloud_status_polled.wait(), timeout)

    def close(self) -> None:
        """Release a pending long poll and stop long polling so the integration can shut down."""
        self._closed = True
        self._queued.set()


@pytest.fixture(name="lennox_login_response")
def lennox_login_response_fixture() -> dict | None:
    """Cloud login response defining the systems, override to connect as a cloud account; None connects locally."""
    return None


@pytest.fixture(name="mock_lennox_api")
def mock_lennox_api_fixture(lennox_messages: list[dict], lennox_login_response: dict | None) -> Generator[MockLennoxApi]:
    """Mock the network layer of the lennoxs30api, initially returning lennox_messages."""
    mock_api = MockLennoxApi(lennox_messages, lennox_login_response)

    async def _server_connect(api: s30api_async) -> None:
        await mock_api.server_connect(api)

    async def _subscribe(api: s30api_async, system: lennox_system) -> None:
        await mock_api.subscribe(api, system)

    async def _message_pump(api: s30api_async) -> bool:
        return await mock_api.message_pump(api)

    async def _request_data_helper(api: s30api_async, sys_id: str, additional_parameters: str) -> dict:
        return await mock_api.request_data(api, sys_id, additional_parameters)

    with (
        patch.object(s30api_async, "serverConnect", new=_server_connect),
        patch.object(s30api_async, "subscribe", new=_subscribe),
        patch.object(s30api_async, "messagePump", new=_message_pump),
        patch.object(s30api_async, "requestDataHelper", new=_request_data_helper),
        patch.object(s30api_async, "shutdown", new=AsyncMock()),
    ):
        yield mock_api


@pytest.fixture(name="unit_system")
def unit_system_fixture() -> UnitSystem:
    """Unit system HA is configured with before the integration loads, parametrize to use US customary units."""
    return METRIC_SYSTEM


@pytest.fixture(name="load_lennox_config_entry")
async def load_lennox_config_entry_fixture(
    hass: HomeAssistant,
    mock_lennox_api: MockLennoxApi,
    lennox_config_entry: MockConfigEntry,
    unit_system: UnitSystem,
) -> AsyncGenerator[None]:
    """Set up the integration from the config entry, unloading it before the API mock is removed."""
    hass.config.units = unit_system
    lennox_config_entry.add_to_hass(hass)
    with patch("custom_components.lennoxs30._FIRST_ENTRY_TITLE", None):
        assert await hass.config_entries.async_setup(lennox_config_entry.entry_id)
        await hass.async_block_till_done()
    assert lennox_config_entry.state is config_entries.ConfigEntryState.LOADED
    yield
    mock_lennox_api.close()
    assert await hass.config_entries.async_unload(lennox_config_entry.entry_id)
    await hass.async_block_till_done()


LennoxMessageSender = Callable[[dict], Awaitable[None]]


@pytest.fixture(name="send_lennox_message")
def send_lennox_message_fixture(hass: HomeAssistant, mock_lennox_api: MockLennoxApi) -> LennoxMessageSender:
    """Send a PropertyChange message with the given Data to the loaded integration and wait for HA to process it."""

    async def _send(data: dict) -> None:
        await mock_lennox_api.async_receive(
            {
                "MessageId": 0,
                "SenderID": LOCAL_SYSTEM_ID,
                "TargetID": "homeassistant",
                "MessageType": "PropertyChange",
                "Data": data,
            }
        )
        await hass.async_block_till_done()

    return _send


@pytest.fixture
def config_entry_local() -> config_entries.ConfigEntry:
    """Return a local (non-cloud) config entry."""
    config_entries.UPDATE_ENTRY_CONFIG_ENTRY_ATTRS = {}
    config = config_entries.ConfigEntry(
        version=1,
        minor_version=0,
        domain=DOMAIN,
        title="10.0.0.1",
        data={},
        source="User",
        unique_id="12345",
        discovery_keys={},
        options=None,
        subentries_data=[],
    )
    data = {}
    data[CONF_CLOUD_CONNECTION] = False
    data[CONF_HOST] = "10.0.0.1"
    data[CONF_APP_ID] = "ha_prod"
    data[CONF_CREATE_SENSORS] = True
    data[CONF_ALLERGEN_DEFENDER_SWITCH] = True
    data[CONF_CREATE_INVERTER_POWER] = True
    data[CONF_CREATE_DIAGNOSTICS_SENSORS] = True
    data[CONF_CREATE_PARAMETERS] = True
    data[CONF_SCAN_INTERVAL] = 10
    data[CONF_INIT_WAIT_TIME] = 30
    data[CONF_FAST_POLL_INTERVAL] = 1.0
    data[CONF_FAST_POLL_COUNT] = 5
    data[CONF_TIMEOUT] = 30
    data[CONF_PROTOCOL] = "https"
    data[CONF_FAST_POLL_COUNT] = 5
    data[CONF_PII_IN_MESSAGE_LOGS] = False
    data[CONF_MESSAGE_DEBUG_LOGGING] = False
    data[CONF_LOG_MESSAGES_TO_FILE] = False
    data[CONF_MESSAGE_DEBUG_FILE] = ""

    config.data = data

    return config


@pytest.fixture
def config_entry_cloud() -> config_entries.ConfigEntry:
    """Return a cloud config entry."""
    config_entries.UPDATE_ENTRY_CONFIG_ENTRY_ATTRS = {}
    config = config_entries.ConfigEntry(
        version=1,
        minor_version=0,
        domain=DOMAIN,
        title="10.0.0.1",
        data={},
        source="User",
        unique_id="12345",
        discovery_keys={},
        options=None,
        subentries_data=[],
    )
    config.data = {}
    config.data[CONF_CLOUD_CONNECTION] = True
    config.data[CONF_EMAIL] = "pete.rage@rage.com"
    config.data[CONF_PASSWORD] = "secret"
    config.data[CONF_APP_ID] = "ha_prod"
    config.data[CONF_CREATE_SENSORS] = True
    config.data[CONF_ALLERGEN_DEFENDER_SWITCH] = True
    config.data[CONF_SCAN_INTERVAL] = 10
    config.data[CONF_INIT_WAIT_TIME] = 30
    config.data[CONF_FAST_POLL_INTERVAL] = 1.0
    config.data[CONF_FAST_POLL_COUNT] = 5
    config.data[CONF_TIMEOUT] = 30
    config.data[CONF_FAST_POLL_COUNT] = 5
    config.data[CONF_PII_IN_MESSAGE_LOGS] = False
    config.data[CONF_MESSAGE_DEBUG_LOGGING] = False
    config.data[CONF_LOG_MESSAGES_TO_FILE] = False
    config.data[CONF_MESSAGE_DEBUG_FILE] = ""
    return config


@pytest.fixture
def manager(hass: HomeAssistant, config_entry_local) -> Manager:
    """Return a Manager with a single local system loaded."""
    config = config_entry_local
    hass.config.units = METRIC_SYSTEM
    manager_to_return = Manager(
        hass=hass,
        config=config,
        email=None,
        password=None,
        poll_interval=1,
        fast_poll_interval=2,
        allergen_defender_switch=False,
        app_id="HA",
        conf_init_wait_time=30,
        ip_address="10.0.0.1",
        create_sensors=False,
        create_inverter_power=False,
        protocol="https",
        index=0,
        pii_message_logs=False,
        message_debug_logging=True,
        message_logging_file=None,
        timeout=30,
        fast_poll_count=10,
    )
    manager_to_return.connected = True
    api = manager_to_return.api
    data = loadfile("login_response.json")
    api.process_login_response(data)

    data = loadfile("config_response_system_02.json")
    api.processMessage(data)

    data = loadfile("equipments_lcc_singlesetpoint.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000002"
    api.processMessage(data)

    data = loadfile("device_response_lcc.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000002"
    api.processMessage(data)

    return manager_to_return


@pytest.fixture
def manager_us_customary_units(hass: HomeAssistant, config_entry_local) -> Manager:
    """Return a Manager using US customary units with a single system loaded."""
    config = config_entry_local
    hass.config.units = US_CUSTOMARY_SYSTEM
    manager_to_return = Manager(
        hass=hass,
        config=config,
        email=None,
        password=None,
        poll_interval=1,
        fast_poll_interval=0.5,
        allergen_defender_switch=False,
        app_id="HA",
        conf_init_wait_time=30,
        ip_address="10.0.0.1",
        create_sensors=False,
        create_inverter_power=False,
        protocol="https",
        index=0,
        pii_message_logs=False,
        message_debug_logging=True,
        message_logging_file=None,
        timeout=30,
        fast_poll_count=10,
    )
    manager_to_return.connected = True
    api = manager_to_return.api
    data = loadfile("login_response.json")
    api.process_login_response(data)

    data = loadfile("config_response_system_02.json")
    api.processMessage(data)

    data = loadfile("equipments_lcc_singlesetpoint.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000002"
    api.processMessage(data)

    data = loadfile("device_response_lcc.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000002"
    api.processMessage(data)

    return manager_to_return


@pytest.fixture
def manager_2_systems(hass) -> Manager:
    """Return a Manager with two systems loaded."""
    config = config_entries.ConfigEntry(
        version=1,
        minor_version=0,
        domain=DOMAIN,
        title="10.0.0.1",
        data={},
        source="User",
        unique_id="12345",
        discovery_keys={},
        options=None,
        subentries_data=[],
    )

    manager_to_return = Manager(
        hass=hass,
        config=config,
        email=None,
        password=None,
        poll_interval=1,
        fast_poll_interval=2,
        allergen_defender_switch=False,
        app_id="HA",
        conf_init_wait_time=30,
        ip_address="10.0.0.1",
        create_sensors=False,
        create_inverter_power=False,
        protocol="https",
        index=0,
        pii_message_logs=False,
        message_debug_logging=True,
        message_logging_file=None,
        timeout=30,
        fast_poll_count=10,
    )
    manager_to_return.connected = True
    api = manager_to_return.api
    data = loadfile("login_response_2_systems.json")
    api.process_login_response(data)

    data = loadfile("config_response_system_02.json")
    api.processMessage(data)

    data = loadfile("equipments_lcc_singlesetpoint.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000002"
    api.processMessage(data)

    data = loadfile("device_response_lcc.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000002"
    api.processMessage(data)

    data = loadfile("config_response_system_01.json")
    api.processMessage(data)

    data = loadfile("equipments_lcc_singlesetpoint.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000001"
    api.processMessage(data)

    data = loadfile("device_response_lcc.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000001"
    api.processMessage(data)

    return manager_to_return


@pytest.fixture
def manager_mz(hass) -> Manager:
    """Return a Manager with a multi-zone system loaded."""
    config = config_entries.ConfigEntry(
        version=1,
        minor_version=0,
        domain=DOMAIN,
        title="10.0.0.1",
        data={},
        source="User",
        unique_id="12345",
        discovery_keys={},
        options=None,
        subentries_data=[],
    )
    manager_to_return = Manager(
        hass=hass,
        config=config,
        email=None,
        password=None,
        poll_interval=1,
        fast_poll_interval=2,
        allergen_defender_switch=False,
        app_id="HA",
        conf_init_wait_time=30,
        ip_address="10.0.0.1",
        create_sensors=False,
        create_inverter_power=False,
        protocol="https",
        index=0,
        pii_message_logs=False,
        message_debug_logging=True,
        message_logging_file=None,
        timeout=30,
        fast_poll_count=10,
    )
    manager_to_return.connected = True
    api = manager_to_return.api
    data = loadfile("login_response_mz.json")
    api.process_login_response(data)

    data = loadfile("config_response_system_01.json")
    api.processMessage(data)

    data = loadfile("equipments_lcc_singlesetpoint.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000001"
    api.processMessage(data)

    data = loadfile("device_response_lcc.json")
    data["SenderID"] = "0000000-0000-0000-0000-000000000001"
    api.processMessage(data)

    return manager_to_return


@pytest.fixture
def manager_system_04_furn_ac_zoning(hass) -> Manager:
    """Return a Manager with a system 04 furnace/AC zoning system loaded."""
    config = config_entries.ConfigEntry(
        version=1,
        minor_version=0,
        domain=DOMAIN,
        title="10.0.0.1",
        data={},
        source="User",
        unique_id="12345",
        discovery_keys={},
        options=None,
        subentries_data=[],
    )
    manager_to_return = Manager(
        hass=hass,
        config=config,
        email=None,
        password=None,
        poll_interval=1,
        fast_poll_interval=2,
        allergen_defender_switch=False,
        app_id="HA",
        conf_init_wait_time=30,
        ip_address="10.0.0.1",
        create_sensors=False,
        create_inverter_power=False,
        protocol="https",
        index=0,
        pii_message_logs=False,
        message_debug_logging=True,
        message_logging_file=None,
        timeout=30,
        fast_poll_count=10,
    )
    manager_to_return.connected = True
    api = manager_to_return.api
    data = loadfile("login_response_mz.json")
    api.process_login_response(data)

    data = loadfile("system_04_furn_ac_zoning_config.json", "0000000-0000-0000-0000-000000000001")
    api.processMessage(data)

    data = loadfile("system_04_furn_ac_zoning_zones.json", "0000000-0000-0000-0000-000000000001")
    api.processMessage(data)

    data = loadfile(
        "system_04_furn_ac_zoning_equipment.json",
        "0000000-0000-0000-0000-000000000001",
    )
    api.processMessage(data)

    data = loadfile("device_response_lcc.json", "0000000-0000-0000-0000-000000000001")
    api.processMessage(data)

    data = loadfile("system_04_furn_ac_zoning_indoorAirQuality.json", "0000000-0000-0000-0000-000000000001")
    api.processMessage(data)

    return manager_to_return


@pytest.fixture
def manager_system_04_furn_ac_zoning_ble(manager_system_04_furn_ac_zoning: Manager) -> Manager:
    """Extend the system 04 furnace/AC zoning manager with BLE device data."""
    api = manager_system_04_furn_ac_zoning.api
    data = loadfile("system_04_furn_ac_zoning_ble.json", "0000000-0000-0000-0000-000000000001")
    api.processMessage(data)

    return manager_system_04_furn_ac_zoning


def conftest_parameter_extra_attributes(
    extra_state_attributes: dict,
    equipment: lennox_equipment,
    parameter: lennox_equipment_parameter,
):
    """Assert the parameter entity's extra state attributes identify its equipment and parameter."""
    assert len(extra_state_attributes) == 3
    assert extra_state_attributes["equipment_id"] == equipment.equipment_id
    assert extra_state_attributes["equipment_type_id"] == equipment.equipType
    assert extra_state_attributes["parameter_id"] == parameter.pid


def conftest_base_entity_availability(manager: Manager, system: lennox_system, c):
    """Assert entity availability follows the connection state and cloud status."""
    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_RETRY_WAIT)
        assert update_callback.call_count == 1
        assert c.available is False

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        manager.update_state(DS_CONNECTED)
        assert update_callback.call_count == 1
        assert c.available is True
        system.attr_updater({"status": "online"}, "status", "cloud_status")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 2
        assert c.available is True
        system.attr_updater({"status": "offline"}, "status", "cloud_status")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 3
        assert c.available is False


async def fire_parameter_safety_rearm(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Fire the re-arm timer started by turning the parameter safety switch off.

    Tests that turn the safety switch off must call this, or the pending timer fails teardown.
    """
    freezer.tick(timedelta(seconds=61))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def conf_test_exception_handling(target, method_name: str, entity, async_method, **kwargs):
    """Assert S30 and unexpected exceptions are raised as HomeAssistantError with the entity name."""
    with patch.object(target, method_name) as set_parameter_value:
        set_parameter_value.side_effect = S30Exception("This is the error", 100, 200)
        ex: HomeAssistantError = None
        try:
            await async_method(**kwargs)
        except HomeAssistantError as h_e:
            ex = h_e
        assert "This is the error" in str(ex)
        assert entity.name in str(ex)

    with patch.object(target, method_name) as set_parameter_value:
        set_parameter_value.side_effect = Exception("This is the error")
        ex: HomeAssistantError = None
        try:
            await async_method(**kwargs)
        except HomeAssistantError as h_e:
            ex = h_e
        assert "This is the error" in ex.args[0]
        assert "unexpected" in ex.args[0]
        assert entity.name in ex.args[0]


async def conf_test_number_info_async_set_native_value(target, method_name: str, entity: NumberEntity, caplog):
    """Assert number async_set_native_value logs an INFO message."""
    with patch.object(target, method_name) as _, caplog.at_level(logging.INFO):
        caplog.clear()
        with contextlib.suppress(HomeAssistantError):
            await entity.async_set_native_value(100)
        assert len(caplog.messages) > 0
        assert caplog.records[0].levelname == "INFO"
        msg = caplog.records[0].message
        assert "value [100.0]" in msg
        assert f"name [{entity._myname}]" in msg
        assert f"{entity.__class__.__name__}::async_set_native_value" in msg


async def conf_test_select_info_async_select_option(target, method_name: str, entity: SelectEntity, caplog):
    """Assert select async_select_option logs an INFO message."""
    with patch.object(target, method_name) as _, caplog.at_level(logging.INFO):
        caplog.clear()
        with contextlib.suppress(HomeAssistantError):
            await entity.async_select_option("Hello")
        assert len(caplog.messages) > 0
        assert caplog.records[0].levelname == "INFO"
        msg = caplog.records[0].message
        assert "option [Hello]" in msg
        assert f"name [{entity._myname}]" in msg
        assert f"{entity.__class__.__name__}::async_select_option" in msg


async def conf_test_button_info_async_press(target, method_name: str, entity: SwitchEntity, caplog):
    """Assert button async_press logs an INFO message."""
    with patch.object(target, method_name) as _, caplog.at_level(logging.INFO):
        caplog.clear()
        with contextlib.suppress(HomeAssistantError):
            await entity.async_press()
        assert len(caplog.messages) > 0
        assert caplog.records[0].levelname == "INFO"
        msg = caplog.records[0].message
        assert f"name [{entity._myname}]" in msg
        assert f"{entity.__class__.__name__}::async_press" in msg
