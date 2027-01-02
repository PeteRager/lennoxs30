"""Test changing the address of an existing connection."""

from unittest.mock import MagicMock, patch

from lennoxs30api.s30exception import EC_COMMS_ERROR, S30Exception
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lennoxs30 import DOMAIN, MANAGER, Manager
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .conftest import create_lennox_cloud_config_entry, create_lennox_config_entry

OLD_HOST = "lennox-s40-bt00a00001.local"
NEW_HOST = "Lennox-S40-.local"


@pytest.fixture(name="entry")
def entry_fixture(hass: HomeAssistant) -> MockConfigEntry:
    """Add a local config entry to hass, titled after its host as the config flow does."""
    entry = create_lennox_config_entry(**{CONF_HOST: OLD_HOST})
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, title=OLD_HOST)
    return entry


async def test_reconfigure_replaces_unreachable_host(hass: HomeAssistant, entry: MockConfigEntry, mock_manager: MagicMock) -> None:
    """Test an entry stuck retrying moves to the new address and stops retrying the old one."""
    unique_id, old_data = entry.unique_id, dict(entry.data)
    error = S30Exception("host not reachable", EC_COMMS_ERROR, 400)
    with (
        patch.object(Manager, "connect_subscribe", side_effect=error),
        patch("custom_components.lennoxs30.s30api_async.shutdown", side_effect=error),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        old_manager = hass.data[DOMAIN][unique_id][MANAGER]
        assert not old_manager._init_retry_task.done()

        result = await entry.start_reconfigure_flow(hass)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reconfigure"
        assert result["data_schema"]({})[CONF_HOST] == OLD_HOST
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: f" {NEW_HOST} "})
        assert result["type"] is FlowResultType.ABORT
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()

        assert old_manager._init_retry_task.cancelled()
        new_manager = hass.data[DOMAIN][unique_id][MANAGER]
        assert new_manager is not old_manager
        assert new_manager.api.ip == NEW_HOST
        assert entry.state is ConfigEntryState.LOADED
        assert entry.unique_id == unique_id
        assert entry.title == NEW_HOST
        assert dict(entry.data) == old_data | {CONF_HOST: NEW_HOST}
        # The config flow must not log in alongside the live connection
        mock_manager.assert_not_called()

        assert await hass.config_entries.async_unload(entry.entry_id)
        assert new_manager._init_retry_task.cancelled()


async def test_reconfigure_keeps_custom_title(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Test a title chosen by the user is kept."""
    hass.config_entries.async_update_entry(entry, title="Downstairs")
    result = await entry.start_reconfigure_flow(hass)

    with patch.object(hass.config_entries, "async_schedule_reload") as reload:
        await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: "10.0.0.5:8443"})

    reload.assert_called_once_with(entry.entry_id)
    assert entry.title == "Downstairs"
    assert entry.data[CONF_HOST] == "10.0.0.5:8443"


@pytest.mark.parametrize(("host", "error"), [("bad_host!", "invalid_hostname"), ("OTHER.local", "already_configured")])
async def test_reconfigure_rejects_host(hass: HomeAssistant, entry: MockConfigEntry, host: str, error: str) -> None:
    """Test an invalid address, or one used by another entry, is rejected."""
    create_lennox_config_entry(**{CONF_HOST: "other.local"}).add_to_hass(hass)
    result = await entry.start_reconfigure_flow(hass)

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: host})

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_HOST: error}
    assert entry.data[CONF_HOST] == OLD_HOST


async def test_reconfigure_cloud_not_supported(hass: HomeAssistant) -> None:
    """Test a cloud connection has no address to change."""
    entry = create_lennox_cloud_config_entry()
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_local_only"
