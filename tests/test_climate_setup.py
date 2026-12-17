"""Tests the setup of climate entities."""

from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM

ZONE_0_CLIMATE = "HD21212121_0_T"
ZONE_2_CLIMATE = "HD21212121_2_T"
INACTIVE_ZONE_3_CLIMATE = "HD21212121_3_T"


@pytest.fixture(name="platform_climate", autouse=True)
def platform_climate_fixture():
    """Only load the climate platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.CLIMATE]):
        yield


@pytest.mark.parametrize(
    ("unique_id", "expected"),
    [
        (ZONE_0_CLIMATE, True),
        (ZONE_2_CLIMATE, True),
        (INACTIVE_ZONE_3_CLIMATE, False),
    ],
    ids=["active_zone_first", "active_zone_last", "inactive_zone"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_registered_for_active_zones(entity_registry: er.EntityRegistry, unique_id: str, expected: bool) -> None:
    """A climate entity is only registered for zones that are active."""
    assert (entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, unique_id) is not None) is expected


@pytest.mark.parametrize("unit_system", [METRIC_SYSTEM, US_CUSTOMARY_SYSTEM], ids=["metric", "imperial"])
@pytest.mark.usefixtures("entity_registry_enabled_by_default", "load_lennox_config_entry")
async def test_climate_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the climate entities created for a local S30 with zoning, in metric and imperial units."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
