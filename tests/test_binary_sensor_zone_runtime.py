"""Tests for zone runtime binary sensors."""

from unittest.mock import patch

import pytest

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.binary_sensor import S30ZoneRuntimeBinarySensor
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from tests.conftest import LennoxMessageSender

ZONE_UNIQUE_ID = "HD21212121_0_T"


@pytest.fixture(name="platform_binary_sensor", autouse=True)
def platform_binary_sensor_fixture():
    """Only load the binary sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.BINARY_SENSOR]):
        yield


@pytest.fixture(name="zone_runtime_enabled", autouse=True)
def zone_runtime_enabled_fixture():
    """Zone runtime sensors are disabled by default, enable them so the state is created at setup."""
    with patch.object(S30ZoneRuntimeBinarySensor, "_attr_entity_registry_enabled_default", True):
        yield


@pytest.mark.parametrize(
    ("suffix", "field", "values"),
    [
        ("ZONE_FAN_RUNNING", "fan", [("on", STATE_ON), ("off", STATE_OFF), ("unexpected", STATE_UNKNOWN)]),
        ("ZONE_AUX_HEAT", "aux", [(True, STATE_ON), (False, STATE_OFF), (None, STATE_UNKNOWN)]),
        ("ZONE_DEFROST", "defrost", [(True, STATE_ON), (False, STATE_OFF), (None, STATE_UNKNOWN)]),
    ],
    ids=["fan_running", "auxiliary_heat", "defrost"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_runtime_subscription(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    suffix: str,
    field: str,
    values: list[tuple[object, str]],
) -> None:
    """The zone runtime sensor follows the zone status as the S30 reports it, and is unknown for unrecognised values."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, f"{ZONE_UNIQUE_ID}_{suffix}")
    assert entity_id is not None

    for value, expected in values:
        await send_lennox_message({"zones": [{"id": 0, "status": {field: value}}]})
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == expected


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_zone_defrost_uses_icons_json_translation_key(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """The defrost icon comes from icons.json via its translation key, so the state has no icon attribute set by Python."""
    entity_id = entity_registry.async_get_entity_id(Platform.BINARY_SENSOR, DOMAIN, f"{ZONE_UNIQUE_ID}_ZONE_DEFROST")
    assert entity_id is not None
    registry_entry = entity_registry.async_get(entity_id)
    assert registry_entry is not None
    assert registry_entry.translation_key == "defrost"

    for defrost in (True, False):
        await send_lennox_message({"zones": [{"id": 0, "status": {"defrost": defrost}}]})
        state = hass.states.get(entity_id)
        assert state is not None
        assert "icon" not in state.attributes
