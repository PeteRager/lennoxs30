"""Test the diagnostics."""

from unittest.mock import patch

from custom_components.lennoxs30.const import CONF_CLOUD_CONNECTION
import pytest
from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
from syrupy.assertion import SnapshotAssertion

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from tests.conftest import LOCAL_SYSTEM_ID, create_lennox_config_entry, lennox_messages_with_files

CLOUD_CONFIG_ENTRY = create_lennox_config_entry(
    **{CONF_CLOUD_CONNECTION: True, CONF_EMAIL: "cloud@example.com", CONF_PASSWORD: "test-password"}
)


@pytest.fixture(name="no_platforms", autouse=True)
def no_platforms_fixture():
    """Diagnostics do not depend on entities, so load no platforms."""
    with patch("custom_components.lennoxs30.PLATFORMS", []):
        yield


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostics_local_snapshot(hass: HomeAssistant, hass_client, lennox_config_entry, snapshot: SnapshotAssertion) -> None:
    """The local config entry diagnostics match the snapshot."""
    diags = await get_diagnostics_for_config_entry(hass, hass_client, lennox_config_entry)

    # last_message_time varies between runs, so it is excluded from the snapshot.
    diags["comm_metrics"].pop("last_message_time", None)
    assert diags == snapshot


@pytest.mark.parametrize("lennox_config_entry", [CLOUD_CONFIG_ENTRY])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostics_cloud_redacts_credentials(hass: HomeAssistant, hass_client, lennox_config_entry) -> None:
    """Cloud credentials are redacted from the diagnostics."""
    diags = await get_diagnostics_for_config_entry(hass, hass_client, lennox_config_entry)

    assert diags["config"][CONF_PASSWORD] == "**redacted**"
    assert diags["config"][CONF_EMAIL] == "**redacted**"
    assert LOCAL_SYSTEM_ID in diags["system"]


@pytest.mark.parametrize("lennox_messages", [lennox_messages_with_files("reminders.json")])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostics_reminders(hass: HomeAssistant, hass_client, lennox_config_entry) -> None:
    """Reminders from the system are included in the diagnostics."""
    diags = await get_diagnostics_for_config_entry(hass, hass_client, lennox_config_entry)

    reminders = diags["system"][LOCAL_SYSTEM_ID]["reminders"]
    assert len(reminders) == 8
    # The diagnostics are returned as JSON, so the integer reminder indexes arrive as string keys.
    assert reminders["0"] == {
        "kind": "filter1",
        "expiry_type": "systemRunTime",
        "enabled": True,
        "is_valid": True,
        "expired": False,
        "remaining_pct": 100,
        "reminder_time": 15724800,
    }
    assert reminders["7"]["kind"] == "ventilationFilter"
    assert reminders["7"]["is_valid"] is False
