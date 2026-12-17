"""Tests the setup of buttons."""

from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import CONF_CREATE_PARAMETERS
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import create_lennox_config_entry

PARAMETER_UPDATE_BUTTON = "HD21212121_BUT_PU"
PARAMETER_RESET_BUTTON = "HD21212121_BUT_PR_3"
RESET_SMART_HUB_BUTTON = "HD21212121_RESET_SMART_HUB"


@pytest.fixture(name="platform_button", autouse=True)
def platform_button_fixture():
    """Only load the button platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BUTTON]):
        yield


@pytest.mark.parametrize(
    ("lennox_config_entry", "expected"),
    [
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: False}), False),
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: True}), True),
    ],
    ids=["parameters_off", "parameters_on"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_parameter_buttons_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """Parameter update, parameter reset and reset SmartHub buttons are only registered when parameters are enabled."""
    for unique_id in (PARAMETER_UPDATE_BUTTON, RESET_SMART_HUB_BUTTON, PARAMETER_RESET_BUTTON):
        assert (entity_registry.async_get_entity_id(Platform.BUTTON, DOMAIN, unique_id) is not None) is expected


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_buttons_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the button entities created for a local S30 with parameter buttons enabled."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
