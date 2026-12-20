"""Tests the setup of numbers."""

from unittest.mock import patch

from lennoxs30api.s30api_async import LENNOX_NONE_STR, LENNOX_VENTILATION_DAMPER
import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import (
    CONF_CREATE_DIAGNOSTICS_SENSORS,
    CONF_CREATE_INVERTER_POWER,
    CONF_CREATE_PARAMETERS,
    UNIQUE_ID_SUFFIX_DEHUM_SETPOINT,
    UNIQUE_ID_SUFFIX_HUM_SETPOINT,
)
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LOCAL_SYSTEM_ID, LOCAL_SYSTEM_MESSAGE_FILES, create_lennox_config_entry, loadfile

CIRCULATE_TIME_NUMBER = "HD21212121_CIRC_TIME"
DIAGNOSTIC_LEVEL_NUMBER = "HD21212121_DL"
TIMED_VENTILATION_NUMBER = "HD21212121_TIMED_VENT"
EQUIPMENT_PARAMETER_NUMBER = "HD21212121_EPN_0_72"
DEHUMIDIFICATION_OVERCOOL_NUMBER = "HD21212121_DOC"
ZONE_IDS = [zone["id"] for zone in loadfile("system_04_furn_ac_zoning_zones.json", LOCAL_SYSTEM_ID)["Data"]["zones"]]
ACTIVE_ZONE_IDS = [
    zone["id"]
    for zone in loadfile("system_04_furn_ac_zoning_zones.json", LOCAL_SYSTEM_ID)["Data"]["zones"]
    if zone.get("status", {}).get("temperature") is not None
]


@pytest.fixture(name="platform_number", autouse=True)
def platform_number_fixture():
    """Only load the number platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.NUMBER]):
        yield


def _messages_with(*data: dict) -> list[dict]:
    """Return the default system messages followed by messages carrying the given data."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    messages.extend({"SenderID": LOCAL_SYSTEM_ID, "MessageType": "PropertyChange", "Data": d} for d in data)
    return messages


def _zone_options(humidification: bool, dehumidification: bool) -> dict:
    """Return zone config data setting the humidification options on every zone."""
    return {
        "zones": [
            {"id": zone_id, "config": {"humidificationOption": humidification, "dehumidificationOption": dehumidification}}
            for zone_id in ZONE_IDS
        ]
    }


def _overcool_options(dehumidifier_type: str, enable: bool) -> dict:
    """Return system options data setting the dehumidifier type and enhanced dehumidification overcooling."""
    return {
        "system": {
            "config": {
                "options": {
                    "dehumidifierType": dehumidifier_type,
                    "enhancedDehumidificationOvercoolingF": {"range": {"enable": enable}},
                }
            }
        }
    }


def _number_unique_ids(entity_registry: er.EntityRegistry, entry_id: str) -> list[str]:
    """Return the unique ids of the number entities registered for the config entry."""
    return [entry.unique_id for entry in er.async_entries_for_config_entry(entity_registry, entry_id) if entry.domain == Platform.NUMBER]


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_circulate_time_registered(entity_registry: er.EntityRegistry) -> None:
    """The circulate time number is always registered."""
    assert entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, CIRCULATE_TIME_NUMBER) is not None


@pytest.mark.parametrize(
    ("lennox_config_entry", "expected"),
    [
        (
            create_lennox_config_entry(**{CONF_CREATE_DIAGNOSTICS_SENSORS: False, CONF_CREATE_INVERTER_POWER: False}),
            False,
        ),
        (
            create_lennox_config_entry(**{CONF_CREATE_DIAGNOSTICS_SENSORS: True, CONF_CREATE_INVERTER_POWER: False}),
            True,
        ),
        (
            create_lennox_config_entry(**{CONF_CREATE_DIAGNOSTICS_SENSORS: False, CONF_CREATE_INVERTER_POWER: True}),
            True,
        ),
    ],
    ids=["diagnostics_off", "diagnostics_on", "inverter_power_on"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_diagnostic_level_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The diagnostic level number is only registered when diagnostics or inverter power are enabled on a local connection."""
    assert (entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DIAGNOSTIC_LEVEL_NUMBER) is not None) is expected


@pytest.mark.parametrize(
    ("lennox_config_entry", "expected"),
    [
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: False}), False),
        (create_lennox_config_entry(**{CONF_CREATE_PARAMETERS: True}), True),
    ],
    ids=["parameters_off", "parameters_on"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_equipment_parameter_numbers_registered(hass: HomeAssistant, entity_registry: er.EntityRegistry, expected: bool) -> None:
    """Equipment parameter numbers and the set_zonetest_parameter service are only registered when parameters are enabled."""
    assert (entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, EQUIPMENT_PARAMETER_NUMBER) is not None) is expected
    assert hass.services.has_service(DOMAIN, "set_zonetest_parameter") is expected


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with({"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_VENTILATION_DAMPER}}}}}), True),
        (_messages_with({"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_NONE_STR}}}}}), False),
    ],
    ids=["ventilation_damper", "ventilation_none"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_timed_ventilation_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The timed ventilation number is only registered when the system has a ventilation unit."""
    assert (entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, TIMED_VENTILATION_NUMBER) is not None) is expected


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with(_overcool_options("air conditioner", True)), True),
        (_messages_with(_overcool_options("air conditioner", False)), False),
        (_messages_with(_overcool_options(LENNOX_NONE_STR, True)), False),
    ],
    ids=["overcool_enabled", "overcool_disabled", "no_dehumidifier"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_dehumidification_overcool_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The dehumidification overcool number is only registered when a dehumidifier is present and overcooling is enabled."""
    assert (entity_registry.async_get_entity_id(Platform.NUMBER, DOMAIN, DEHUMIDIFICATION_OVERCOOL_NUMBER) is not None) is expected


@pytest.mark.parametrize(
    ("lennox_messages", "expected_humidify", "expected_dehumidify"),
    [
        (_messages_with(_zone_options(True, False)), True, False),
        (_messages_with(_zone_options(False, True)), False, True),
        (_messages_with(_zone_options(False, False)), False, False),
    ],
    ids=["humidify", "dehumidify", "neither"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_setpoint_numbers_registered(
    entity_registry: er.EntityRegistry,
    lennox_config_entry: MockConfigEntry,
    expected_humidify: bool,
    expected_dehumidify: bool,
) -> None:
    """Zone humidify and dehumidify setpoint numbers are registered for every active zone with the matching option enabled."""
    unique_ids = _number_unique_ids(entity_registry, lennox_config_entry.entry_id)
    humidify = [unique_id for unique_id in unique_ids if unique_id.endswith(UNIQUE_ID_SUFFIX_HUM_SETPOINT)]
    dehumidify = [unique_id for unique_id in unique_ids if unique_id.endswith(UNIQUE_ID_SUFFIX_DEHUM_SETPOINT)]
    assert len(humidify) == (len(ACTIVE_ZONE_IDS) if expected_humidify else 0)
    assert len(dehumidify) == (len(ACTIVE_ZONE_IDS) if expected_dehumidify else 0)


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_numbers_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the number entities created for a local S30 with all optional entities enabled."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
