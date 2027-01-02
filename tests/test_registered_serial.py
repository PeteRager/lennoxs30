"""Test that a thermostat keeps its identity when it reports another serial number."""

from datetime import UTC, datetime
from unittest.mock import patch

from freezegun import freeze_time
from lennoxs30api.s30exception import EC_CONFIG_TIMEOUT, S30Exception
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lennoxs30 import DOMAIN, MANAGER, Manager
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .conftest import (
    LOCAL_SYSTEM_ID,
    LennoxMessageSender,
    create_lennox_config_entry,
    lennox_messages_s40_with_weather,
    lennox_messages_with_files,
    loadfile,
)

ORIGINAL = "BT00A00001"
# The serial number equipment 0 reports in the test messages
REPORTED = "KL20H56000"


@pytest.fixture(name="registered")
def registered_fixture() -> list[tuple[int, str]]:
    """Year of registration and identifier of the devices already registered, parametrize to change them."""
    return [(2024, f"{ORIGINAL}_0_T"), (2025, ORIGINAL), (2026, REPORTED)]


@pytest.fixture(name="lennox_config_entry")
def lennox_config_entry_fixture(hass: HomeAssistant, registered: list[tuple[int, str]]) -> MockConfigEntry:
    """Config entry that already has devices in the registry."""
    entry = create_lennox_config_entry()
    entry.add_to_hass(hass)
    for year, identifier in registered:
        with freeze_time(datetime(year, 1, 1, tzinfo=UTC)):
            dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, identifier)})
    return entry


def _entity_prefixes(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    """Return which of the two serial numbers the entities' unique ids are built from."""
    unique_ids = [entity.unique_id for entity in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)]
    return {serial for serial in (ORIGINAL, REPORTED) if any(unique_id.startswith(serial) for unique_id in unique_ids)}


@pytest.mark.parametrize("lennox_messages", [lennox_messages_s40_with_weather()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_first_registered_serial_is_kept(
    hass: HomeAssistant, lennox_config_entry: MockConfigEntry, send_lennox_message: LennoxMessageSender, caplog: pytest.LogCaptureFixture
) -> None:
    """Test entities keep the serial number registered first, also when the thermostat sends another one later."""
    system = hass.data[DOMAIN][lennox_config_entry.unique_id][MANAGER].api.system_list[0]
    assert _entity_prefixes(hass, lennox_config_entry) == {ORIGINAL}
    warning = f"reports serial number [{REPORTED}], keeping the registered serial number [{ORIGINAL}]"
    assert any(warning in record.getMessage() for record in caplog.get_records("setup"))

    await send_lennox_message(loadfile("system_04_furn_ac_zoning_equipment.json", LOCAL_SYSTEM_ID)["Data"])
    assert warning in caplog.text
    assert system.unique_id == ORIGINAL


@pytest.mark.parametrize("lennox_messages", [lennox_messages_s40_with_weather()])
@pytest.mark.parametrize("registered", [[]])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_new_connection_uses_reported_serial(hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
    """Test a thermostat that was not registered before uses the serial number it reports."""
    assert _entity_prefixes(hass, lennox_config_entry) == {REPORTED}


@pytest.mark.parametrize("lennox_messages", [lennox_messages_with_files()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_other_models_are_not_changed(hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
    """Test a model that identifies itself another way keeps reporting its own serial numbers."""
    system = hass.data[DOMAIN][lennox_config_entry.unique_id][MANAGER].api.system_list[0]
    assert system.is_s40 is False
    assert system.equipment[0].unit_serial_number == REPORTED


@pytest.mark.parametrize("equipment_arrived", [True, False])
async def test_setup_waits_for_serial(manager: Manager, equipment_arrived: bool) -> None:
    """Test setup times out, which is retried, rather than failing for good when the serial number is missing."""
    system = manager.api.system_list[0]
    system.sysId = LOCAL_SYSTEM_ID
    system.productType = "S40"
    if equipment_arrived:
        system.getOrCreateEquipment(0).unit_serial_number = None
    else:
        system.equipment.pop(0, None)
    manager._conf_init_wait_time = 1

    with (
        patch.object(manager, "message_pump", return_value=False),
        patch.object(system, "config_complete", return_value=True),
        pytest.raises(S30Exception) as exc_info,
    ):
        await manager.configuration_initialization()

    assert exc_info.value.error_code == EC_CONFIG_TIMEOUT
