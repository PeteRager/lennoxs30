"""Tests the setup of selects."""

from unittest.mock import patch

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import CONF_CREATE_PARAMETERS, UNIQUE_ID_SUFFIX_EQ_PARAM_SELECT
from lennoxs30api.s30api_async import LENNOX_NONE_STR, LENNOX_VENTILATION_2_SPEED_HRV
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LOCAL_SYSTEM_ID, LOCAL_SYSTEM_MESSAGE_FILES, create_lennox_config_entry, loadfile

DEHUMIDIFICATION_MODE_SELECT = "HD21212121_DHMS"
VENTILATION_MODE_SELECT = "HD21212121_VENT_SELECT"
HUMIDITY_MODE_SELECT_ZONE_0 = "HD21212121_0_T_HMS"
ZONE_MODE_SELECT_ZONE_0 = "HD21212121_0_T_ZONE_MODE_SELECT"


@pytest.fixture(name="platform_select", autouse=True)
def platform_select_fixture():
    """Only load the select platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SELECT]):
        yield


def _messages_with(*data: dict) -> list[dict]:
    """Return the default system messages followed by messages carrying the given data."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    messages.extend({"SenderID": LOCAL_SYSTEM_ID, "MessageType": "PropertyChange", "Data": d} for d in data)
    return messages


def _zone_0_config(**config: bool) -> dict:
    """Return a zone 0 message overriding the given zone config options."""
    return {"zones": [{"id": 0, "config": config}]}


@pytest.mark.parametrize(
    ("lennox_messages", "unique_id", "expected"),
    [
        (_messages_with({"system": {"config": {"options": {"dehumidifierType": LENNOX_NONE_STR}}}}), DEHUMIDIFICATION_MODE_SELECT, False),
        (_messages_with({"system": {"config": {"options": {"dehumidifierType": "air conditioner"}}}}), DEHUMIDIFICATION_MODE_SELECT, True),
        (
            _messages_with({"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_NONE_STR}}}}}),
            VENTILATION_MODE_SELECT,
            False,
        ),
        (
            _messages_with({"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_VENTILATION_2_SPEED_HRV}}}}}),
            VENTILATION_MODE_SELECT,
            True,
        ),
        (
            _messages_with(_zone_0_config(humidificationOption=False, dehumidificationOption=False)),
            HUMIDITY_MODE_SELECT_ZONE_0,
            False,
        ),
        (
            _messages_with(_zone_0_config(humidificationOption=False, dehumidificationOption=True)),
            HUMIDITY_MODE_SELECT_ZONE_0,
            True,
        ),
        (
            _messages_with(_zone_0_config(humidificationOption=True, dehumidificationOption=False)),
            HUMIDITY_MODE_SELECT_ZONE_0,
            True,
        ),
        (
            _messages_with(_zone_0_config(humidificationOption=True, dehumidificationOption=True)),
            HUMIDITY_MODE_SELECT_ZONE_0,
            True,
        ),
        (_messages_with(_zone_0_config(emergencyHeatingOption=False)), ZONE_MODE_SELECT_ZONE_0, False),
        (_messages_with(_zone_0_config(emergencyHeatingOption=True)), ZONE_MODE_SELECT_ZONE_0, True),
    ],
    ids=[
        "dehumidifier_none",
        "dehumidifier_present",
        "ventilation_none",
        "ventilation_hrv",
        "humidity_both_options_off",
        "humidity_dehumidify_only",
        "humidity_humidify_only",
        "humidity_both_options_on",
        "zone_mode_emergency_heat_off",
        "zone_mode_emergency_heat_on",
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_optional_select_registered(entity_registry: er.EntityRegistry, unique_id: str, expected: bool) -> None:
    """Selects are only registered when the system or zone configuration supports them."""
    assert (entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, unique_id) is not None) is expected


@pytest.mark.parametrize(
    ("lennox_config_entry", "expected"),
    [
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: False}), 0),
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: True}), 14),
    ],
    ids=["parameters_off", "parameters_on"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_selects_registered(entity_registry: er.EntityRegistry, expected: int) -> None:
    """Equipment parameter selects are only registered when parameters are enabled."""
    parameter_selects = [
        entry
        for entry in entity_registry.entities.values()
        if entry.domain == Platform.SELECT and UNIQUE_ID_SUFFIX_EQ_PARAM_SELECT in entry.unique_id
    ]
    assert len(parameter_selects) == expected


@pytest.mark.parametrize(
    "lennox_messages",
    [
        _messages_with(
            {"system": {"config": {"options": {"dehumidifierType": LENNOX_NONE_STR, "ventilation": {"unitType": LENNOX_NONE_STR}}}}},
            _zone_0_config(humidificationOption=False, dehumidificationOption=False, emergencyHeatingOption=False),
        ),
    ],
    ids=["no_optional_selects"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_no_optional_selects_registered(entity_registry: er.EntityRegistry) -> None:
    """Without dehumidification, ventilation, humidity or emergency heat support, those selects are not registered."""
    assert entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, DEHUMIDIFICATION_MODE_SELECT) is None
    assert entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, VENTILATION_MODE_SELECT) is None
    assert entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, HUMIDITY_MODE_SELECT_ZONE_0) is None
    assert entity_registry.async_get_entity_id(Platform.SELECT, DOMAIN, ZONE_MODE_SELECT_ZONE_0) is None


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_selects_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the select entities created for a local S30 with all optional entities enabled."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
