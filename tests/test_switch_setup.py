"""Tests the setup of switches."""

from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_NONE_STR, LENNOX_VENTILATION_DAMPER
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import CONF_CREATE_PARAMETERS
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LOCAL_SYSTEM_ID, LOCAL_SYSTEM_MESSAGE_FILES, create_lennox_config_entry, loadfile

VENTILATION_SWITCH = "HD21212121_VST"
ALLERGEN_DEFENDER_SWITCH = "HD21212121_ADST"
MANUAL_AWAY_MODE_SWITCH = "HD21212121_SW_MA"
SMART_AWAY_ENABLE_SWITCH = "HD21212121_SW_SAE"
ZONING_SWITCH = "HD21212121_SW_ZE"
PARAMETER_SAFETY_SWITCH = "HD21212121_SW_PAR_SAFE"


@pytest.fixture(name="platform_switch", autouse=True)
def platform_switch_fixture():
    """Only load the switch platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SWITCH]):
        yield


def _messages_with(*data: dict) -> list[dict]:
    """Return the default system messages followed by messages carrying the given data."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    messages.extend({"SenderID": LOCAL_SYSTEM_ID, "MessageType": "PropertyChange", "Data": d} for d in data)
    return messages


@pytest.mark.parametrize(
    ("lennox_config_entry", "unique_id", "expected"),
    [
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: False}), PARAMETER_SAFETY_SWITCH, False),
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: True}), PARAMETER_SAFETY_SWITCH, True),
    ],
    ids=["parameters_off", "parameters_on"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_optional_switch_registered(entity_registry: er.EntityRegistry, unique_id: str, expected: bool) -> None:
    """The parameter safety switch is only registered when enabled in the configuration."""
    assert (entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, unique_id) is not None) is expected


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_allergen_defender_switch_disabled_by_default(entity_registry: er.EntityRegistry) -> None:
    """The allergen defender switch is always registered but disabled by default."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, ALLERGEN_DEFENDER_SWITCH)
    assert entity_id is not None
    assert entity_registry.async_get(entity_id).disabled_by is not None


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with({"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_VENTILATION_DAMPER}}}}}), True),
        (_messages_with({"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_NONE_STR}}}}}), False),
    ],
    ids=["ventilation_damper", "ventilation_none"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_switch_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The ventilation switch is only registered when the system has a ventilation unit."""
    assert (entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, VENTILATION_SWITCH) is not None) is expected


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with({"system": {"status": {"numberOfZones": 3}}}), True),
        (_messages_with({"system": {"status": {"numberOfZones": 1}}}), False),
    ],
    ids=["multi_zone", "single_zone"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zoning_switch_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The zoning switch is only registered when the system has more than one zone."""
    assert (entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, ZONING_SWITCH) is not None) is expected


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_away_mode_switches_registered(entity_registry: er.EntityRegistry) -> None:
    """The manual and smart away mode switches are always registered."""
    assert entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, MANUAL_AWAY_MODE_SWITCH) is not None
    assert entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, SMART_AWAY_ENABLE_SWITCH) is not None


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_switches_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the switch entities created for a local S30 with all optional switches enabled."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
