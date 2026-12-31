"""Test migrating older config entry versions."""

from typing import Any
from unittest.mock import AsyncMock, patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lennoxs30 import DOMAIN, g_unique_id_update
from custom_components.lennoxs30.const import (
    CONF_APP_ID,
    CONF_CLOUD_API_VERSION,
    CONF_CLOUD_CONNECTION,
    CONF_CREATE_DIAGNOSTICS_SENSORS,
    CONF_CREATE_INVERTER_POWER,
    CONF_CREATE_PARAMETERS,
    CONF_FAST_POLL_COUNT,
    CONF_FAST_POLL_INTERVAL,
    CONF_INIT_WAIT_TIME,
    CONF_LOG_MESSAGES_TO_FILE,
    CONF_MESSAGE_DEBUG_FILE,
    CONF_MESSAGE_DEBUG_LOGGING,
    CONF_PII_IN_MESSAGE_LOGS,
    DEFAULT_CLOUD_TIMEOUT,
    DEFAULT_LOCAL_TIMEOUT,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_HOST, CONF_PASSWORD, CONF_PROTOCOL, CONF_SCAN_INTERVAL, CONF_TIMEOUT
from homeassistant.core import HomeAssistant

TEST_EMAIL = "myemail@email.com"
TEST_PASSWORD = "mypassword"

LOCAL_ENTRY_DATA: dict[str, Any] = {
    CONF_CLOUD_CONNECTION: False,
    CONF_HOST: "192.168.1.93",
    CONF_APP_ID: "homeassistant",
    CONF_CREATE_INVERTER_POWER: False,
    CONF_CREATE_DIAGNOSTICS_SENSORS: False,
    CONF_CREATE_PARAMETERS: False,
    CONF_PROTOCOL: "https",
    CONF_SCAN_INTERVAL: 1,
    CONF_FAST_POLL_INTERVAL: 0.75,
    CONF_FAST_POLL_COUNT: 10,
    CONF_INIT_WAIT_TIME: 30,
    CONF_TIMEOUT: DEFAULT_LOCAL_TIMEOUT,
    CONF_PII_IN_MESSAGE_LOGS: False,
    CONF_MESSAGE_DEBUG_LOGGING: True,
    CONF_LOG_MESSAGES_TO_FILE: False,
    CONF_MESSAGE_DEBUG_FILE: "",
}
CLOUD_ENTRY_DATA: dict[str, Any] = {
    CONF_CLOUD_CONNECTION: True,
    CONF_EMAIL: TEST_EMAIL,
    CONF_PASSWORD: TEST_PASSWORD,
    CONF_CLOUD_API_VERSION: "v1",
    CONF_APP_ID: "homeassistant",
    CONF_CREATE_INVERTER_POWER: False,
    CONF_CREATE_DIAGNOSTICS_SENSORS: False,
    CONF_CREATE_PARAMETERS: False,
    CONF_PROTOCOL: "https",
    CONF_SCAN_INTERVAL: 1,
    CONF_FAST_POLL_INTERVAL: 0.75,
    CONF_FAST_POLL_COUNT: 10,
    CONF_INIT_WAIT_TIME: 30,
    CONF_TIMEOUT: DEFAULT_CLOUD_TIMEOUT,
    CONF_PII_IN_MESSAGE_LOGS: False,
    CONF_MESSAGE_DEBUG_LOGGING: True,
    CONF_LOG_MESSAGES_TO_FILE: False,
    CONF_MESSAGE_DEBUG_FILE: "",
}

# The entry version that introduced each option, older entries don't have them.
OPTIONS_ADDED_IN_VERSION: dict[int, set[str]] = {
    2: {CONF_FAST_POLL_COUNT, CONF_TIMEOUT},
    3: {CONF_CREATE_DIAGNOSTICS_SENSORS},
    4: {CONF_CREATE_PARAMETERS},
    6: {CONF_CLOUD_API_VERSION},
    7: {CONF_CREATE_PARAMETERS},
}


@pytest.fixture(autouse=True)
def reset_unique_id_update():
    """The migration flags a pending unique id update in a module global, don't leak it between tests."""
    with patch.dict(g_unique_id_update, clear=True):
        yield


def _old_entry_data(current_data: dict[str, Any], version: int) -> dict[str, Any]:
    """Return the data an entry of the given version would have had."""
    newer_options = {key for added_in, keys in OPTIONS_ADDED_IN_VERSION.items() if added_in > version for key in keys}
    return {key: value for key, value in current_data.items() if key not in newer_options}


@pytest.mark.parametrize("current_data", [LOCAL_ENTRY_DATA, CLOUD_ENTRY_DATA], ids=["local", "cloud"])
@pytest.mark.parametrize("version", [1, 2, 3, 4, 5, 6])
async def test_entry_migrated_to_current_version(
    hass: HomeAssistant, mock_setup_entry: AsyncMock, current_data: dict[str, Any], version: int
) -> None:
    """Test older entries gain the options introduced since their version."""
    entry = MockConfigEntry(domain=DOMAIN, version=version, title="Test", unique_id="12345", data=_old_entry_data(current_data, version))
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 7
    assert entry.data == current_data
    mock_setup_entry.assert_called_once()


async def test_create_sensors_removed_from_version_5_entry(hass: HomeAssistant, mock_setup_entry: AsyncMock) -> None:
    """Test the removed create_sensors option is dropped from version 5 entries."""
    entry = MockConfigEntry(domain=DOMAIN, version=5, title="Test", unique_id="12345", data=LOCAL_ENTRY_DATA | {"create_sensors": True})
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert entry.version == 7
    assert entry.data == LOCAL_ENTRY_DATA


async def test_allergen_defender_switch_removed_from_version_5_entry(hass: HomeAssistant, mock_setup_entry: AsyncMock) -> None:
    """Test the allergen_defender_switch option, now always enabled, is dropped from version 5 entries."""
    entry = MockConfigEntry(
        domain=DOMAIN, version=5, title="Test", unique_id="12345", data=LOCAL_ENTRY_DATA | {"allergen_defender_switch": True}
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert entry.version == 7
    assert "allergen_defender_switch" not in entry.data
    assert entry.data == LOCAL_ENTRY_DATA


async def test_version_1_entry_without_cloud_connection_migrated_as_local(hass: HomeAssistant, mock_setup_entry: AsyncMock) -> None:
    """Test version 1 entries created before cloud connections existed have no cloud_connection key and are local."""
    data = _old_entry_data(LOCAL_ENTRY_DATA, 1)
    del data[CONF_CLOUD_CONNECTION]
    entry = MockConfigEntry(domain=DOMAIN, version=1, title="Test", unique_id="12345", data=data)
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 7
    assert entry.data == LOCAL_ENTRY_DATA


async def test_entry_at_current_version_not_migrated(hass: HomeAssistant, mock_setup_entry: AsyncMock) -> None:
    """Test an up to date entry is left untouched and no unique id update is requested."""
    entry = MockConfigEntry(domain=DOMAIN, version=7, title="Test", unique_id="12345", data=LOCAL_ENTRY_DATA)
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert entry.data == LOCAL_ENTRY_DATA
    assert not g_unique_id_update


@pytest.mark.parametrize(("version", "update_requested"), [(4, True), (5, False)])
async def test_unique_id_update_requested_when_migrating_from_version_4(
    hass: HomeAssistant, mock_setup_entry: AsyncMock, version: int, update_requested: bool
) -> None:
    """Test only entries older than version 5 request the entity and device unique id update."""
    entry = MockConfigEntry(domain=DOMAIN, version=version, title="Test", unique_id="12345", data=LOCAL_ENTRY_DATA)
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)

    assert g_unique_id_update == ({4: True} if update_requested else {})
