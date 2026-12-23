"""Test devices."""

from unittest.mock import MagicMock, patch

from lennoxs30api.s30api_async import LENNOX_NONE_STR, s30api_async
import pytest
from pytest_homeassistant.common import MockConfigEntry
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import LENNOX_MFG
from custom_components.lennoxs30.device import S30IndoorUnit, S30OutdoorUnit, helper_create_ble_device_name
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from tests.conftest import (
    LOCAL_SYSTEM_ID,
    LOCAL_SYSTEM_MESSAGE_FILES,
    MockLennoxApi,
    create_lennox_cloud_config_entry,
    lennox_messages_with_files,
    loadfile,
)

SYSTEM_1_ID = "0000000-0000-0000-0000-000000000001"
SYSTEM_2_ID = "0000000-0000-0000-0000-000000000002"


def _two_system_cloud_messages() -> list[dict]:
    """Messages for the two systems in login_response_2_systems.json, each with its own sender ID."""
    return [
        loadfile("config_response_system_02.json"),
        loadfile("equipments_lcc_singlesetpoint.json", SYSTEM_2_ID),
        loadfile("device_response_lcc.json", SYSTEM_2_ID),
        loadfile("config_response_system_01.json"),
        loadfile("equipments_lcc_singlesetpoint.json", SYSTEM_1_ID),
        loadfile("device_response_lcc.json", SYSTEM_1_ID),
    ]


class TestTwoSystemCloudAccount:
    """A cloud account with two systems registers each system's devices under its own root device."""

    @pytest.fixture(name="lennox_messages")
    def lennox_messages_fixture(self) -> list[dict]:
        """Return the messages for both systems."""
        return _two_system_cloud_messages()

    @pytest.fixture(name="lennox_login_response")
    def lennox_login_response_fixture(self) -> dict:
        """Return the cloud login response listing both systems."""
        return loadfile("login_response_2_systems.json")

    @pytest.fixture(name="lennox_config_entry")
    def lennox_config_entry_fixture(self) -> MockConfigEntry:
        """Return a cloud config entry."""
        return create_lennox_cloud_config_entry()

    @pytest.mark.usefixtures("load_lennox_config_entry")
    async def test_devices_per_system(self, hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
        """Each system's controller, equipment, ventilation and zones are registered, linked to that system's controller."""
        device_registry = dr.async_get(hass)
        devices = dr.async_entries_for_config_entry(device_registry, lennox_config_entry.entry_id)
        identifier_of = {device.id: next(iter(device.identifiers))[1] for device in devices}
        actual = {
            identifier: (
                device.name,
                device.model,
                device.hw_version,
                device.sw_version,
                identifier_of.get(device.via_device_id),
            )
            for device in devices
            for (_, identifier) in device.identifiers
        }

        assert actual == {
            SYSTEM_2_ID: ("South Moetown", "S30", None, "3.81.207", None),
            f"{SYSTEM_2_ID}_ou": ("South Moetown Heat Pump", "XP20-036-230B04", "5821D09999", None, SYSTEM_2_ID),
            f"{SYSTEM_2_ID}_iu": ("South Moetown Air Handler", "CBA38MV-036-230-02", "1621B25999", None, SYSTEM_2_ID),
            "0000000000000000000000000000002_0_T": ("South Moetown Zone 1", "thermostat", None, None, SYSTEM_2_ID),
            SYSTEM_1_ID: ("Moetown North", "S30", None, "3.81.207", None),
            f"{SYSTEM_1_ID}_ou": ("Moetown North Heat Pump", "XP20-036-230B04", "5821D09999", None, SYSTEM_1_ID),
            f"{SYSTEM_1_ID}_iu": ("Moetown North Air Handler", "CBA38MV-036-230-02", "1621B25999", None, SYSTEM_1_ID),
            f"{SYSTEM_1_ID}_ventilation": ("Moetown North Ventilator", "ventilator", None, None, SYSTEM_1_ID),
            **{
                f"0000000000000000000000000000001_{zone}_T": (
                    f"Moetown North Zone {zone + 1}",
                    "thermostat",
                    None,
                    None,
                    SYSTEM_1_ID,
                )
                for zone in range(4)
            },
        }


class TestEquipmentArrivesAfterZones:
    """A cloud S30 can send its name and zones before its equipment, setup waits for the equipment."""

    @pytest.fixture(name="lennox_messages")
    def lennox_messages_fixture(self) -> list[dict]:
        """Return the messages received by the first message pump."""
        return [loadfile("config_response_system_02.json")]

    @pytest.fixture(name="lennox_login_response")
    def lennox_login_response_fixture(self) -> dict:
        """Return the cloud login response."""
        return loadfile("login_response.json")

    @pytest.fixture(name="lennox_config_entry")
    def lennox_config_entry_fixture(self) -> MockConfigEntry:
        """Return a cloud config entry."""
        return create_lennox_cloud_config_entry()

    @pytest.fixture(name="later_equipment")
    def later_equipment_fixture(self, mock_lennox_api: MockLennoxApi) -> None:
        """Queue the equipment only after the first message pump."""
        later = [loadfile(name, SYSTEM_2_ID) for name in ("equipments_lcc_singlesetpoint.json", "device_response_lcc.json")]
        message_pump = mock_lennox_api.message_pump

        async def _message_pump(api: s30api_async) -> bool:
            received = await message_pump(api)
            mock_lennox_api.pending.extend(later)
            later.clear()
            return received

        mock_lennox_api.message_pump = _message_pump

    @pytest.mark.usefixtures("later_equipment", "load_lennox_config_entry")
    async def test_devices_have_equipment_details(self, hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
        """The controller and units are registered with the details from the equipment messages."""
        devices = {
            identifier: device
            for device in dr.async_entries_for_config_entry(dr.async_get(hass), lennox_config_entry.entry_id)
            for (_, identifier) in device.identifiers
        }
        assert devices[SYSTEM_2_ID].sw_version == "3.81.207"
        outdoor = devices[f"{SYSTEM_2_ID}_ou"]
        assert (outdoor.model, outdoor.hw_version) == ("XP20-036-230B04", "5821D09999")
        indoor = devices[f"{SYSTEM_2_ID}_iu"]
        assert (indoor.model, indoor.hw_version) == ("CBA38MV-036-230-02", "1621B25999")


def _messages_without_outdoor_unit() -> list[dict]:
    """Default local system messages without the outdoor unit type or its equipment."""
    outdoor_unit_equipment_id = 1
    no_outdoor_message = {
        "SenderID": LOCAL_SYSTEM_ID,
        "MessageType": "PropertyChange",
        "Data": {"system": {"config": {"options": {"outdoorUnitType": LENNOX_NONE_STR}}}},
    }
    messages = []
    for name in LOCAL_SYSTEM_MESSAGE_FILES:
        message = loadfile(name, LOCAL_SYSTEM_ID)
        if name == "system_04_furn_ac_zoning_equipment.json":
            message["Data"]["equipments"] = [e for e in message["Data"]["equipments"] if e["id"] != outdoor_unit_equipment_id]
        messages.append(message)
    return [*messages, no_outdoor_message]


@pytest.mark.parametrize("lennox_messages", [_messages_without_outdoor_unit()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_create_devices_no_outdoor(hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
    """Setup without an outdoor unit registers the system and its indoor unit, but no outdoor unit."""
    device_registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_registry, lennox_config_entry.entry_id)
    by_identifier = {identifier[1]: device for device in devices for identifier in device.identifiers}
    system_device = by_identifier["HD21212121"]
    indoor = by_identifier["HD21212121_iu"]
    # Outdoor sensors still register a bare "_ou" device; it is not the outdoor unit, so it has no model and no system link.
    outdoor = by_identifier["HD21212121_ou"]

    assert outdoor.model is None
    assert outdoor.via_device_id is None
    assert indoor.model == "SLP99UH110XV60C-01"
    assert indoor.via_device_id == system_device.id


def _messages_without_indoor_unit() -> list[dict]:
    """Default local system messages without the indoor unit type or its equipment."""
    indoor_unit_equipment_id = 2
    no_indoor_message = {
        "SenderID": LOCAL_SYSTEM_ID,
        "MessageType": "PropertyChange",
        "Data": {"system": {"config": {"options": {"indoorUnitType": LENNOX_NONE_STR}}}},
    }
    messages = []
    for name in LOCAL_SYSTEM_MESSAGE_FILES:
        message = loadfile(name, LOCAL_SYSTEM_ID)
        if name == "system_04_furn_ac_zoning_equipment.json":
            message["Data"]["equipments"] = [e for e in message["Data"]["equipments"] if e["id"] != indoor_unit_equipment_id]
        messages.append(message)
    return [*messages, no_indoor_message]


@pytest.mark.parametrize("lennox_messages", [_messages_without_indoor_unit()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_create_devices_no_indoor(hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
    """Setup without an indoor unit registers the system and its outdoor unit, but no indoor unit."""
    device_registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_registry, lennox_config_entry.entry_id)
    by_identifier = {identifier[1]: device for device in devices for identifier in device.identifiers}
    system_device = by_identifier["HD21212121"]
    outdoor = by_identifier["HD21212121_ou"]

    assert "HD21212121_iu" not in by_identifier
    assert outdoor.model == "EL18XCVS036-230A01"
    assert outdoor.via_device_id == system_device.id


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_devices_furn_ac_zoning_ble(hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
    """BLE devices are registered under the system. The BLE thermostat is not; it is registered as a zone device."""
    device_registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_registry, lennox_config_entry.entry_id)
    by_identifier = {identifier[1]: device for device in devices for identifier in device.identifiers}
    system_device = by_identifier["HD21212121"]

    expected = {
        "HD21212121_ble_512": ("System Master Bedroom Sensor", "22V25", "B", "04.00.0481"),
        "HD21212121_ble_513": ("System Basement Sensor", "22V25", "B", "04.00.0481"),
        "HD21212121_ble_576": ("System air sensor", "21P02", "A", "04.00.0334"),
    }
    ble_identifiers = {identifier for identifier in by_identifier if "_ble_" in identifier}
    assert ble_identifiers == set(expected)

    for identifier, (name, model, hw_version, sw_version) in expected.items():
        device = by_identifier[identifier]
        assert device.manufacturer == LENNOX_MFG
        assert (device.name, device.model, device.hw_version, device.sw_version) == (name, model, hw_version, sw_version)
        assert device.via_device_id == system_device.id


def _messages_without_equipment() -> list[dict]:
    """Default local system messages without the equipment message or the ventilation unit."""
    no_ventilation_message = {
        "SenderID": LOCAL_SYSTEM_ID,
        "MessageType": "PropertyChange",
        "Data": {"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_NONE_STR}}}}},
    }
    files = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES if name != "system_04_furn_ac_zoning_equipment.json"]
    return [*files, no_ventilation_message]


@pytest.mark.parametrize("lennox_messages", [_messages_without_equipment()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_create_device_no_equipment(hass: HomeAssistant, lennox_config_entry: MockConfigEntry) -> None:
    """Setup does not crash without equipment; the system and its outdoor/indoor children are registered, no ventilator."""
    device_registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_registry, lennox_config_entry.entry_id)
    system_device = next(device for device in devices if (DOMAIN, "HD21212121") in device.identifiers)
    outdoor = next(device for device in devices if (DOMAIN, "HD21212121_ou") in device.identifiers)
    indoor = next(device for device in devices if (DOMAIN, "HD21212121_iu") in device.identifiers)

    assert outdoor.model == "air conditioner"
    assert outdoor.via_device_id == system_device.id
    assert indoor.model == "furnace"
    assert indoor.via_device_id == system_device.id
    assert not any(identifier[1].endswith("_ventilation") for device in devices for identifier in device.identifiers)


def _messages_with_ventilation_unit(unit_type: str) -> list[dict]:
    """Default local system messages with the ventilation unit type set to unit_type."""
    ventilation_message = {
        "SenderID": LOCAL_SYSTEM_ID,
        "MessageType": "PropertyChange",
        "Data": {"system": {"config": {"options": {"ventilation": {"unitType": unit_type}}}}},
    }
    return [*lennox_messages_with_files(), ventilation_message]


@pytest.mark.parametrize(
    ("lennox_messages", "expected_model"),
    [
        (_messages_with_ventilation_unit("ventilation"), "Fresh Air Damper"),
        (_messages_with_ventilation_unit("1_stage_hrv"), "1_stage_hrv"),
    ],
    ids=["fresh_air_damper", "1_stage_hrv"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_device_model(hass: HomeAssistant, lennox_config_entry: MockConfigEntry, expected_model: str) -> None:
    """The ventilator device in the registry is modelled from the configured ventilation unit type."""
    device_registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_registry, lennox_config_entry.entry_id)
    ventilators = [device for device in devices if any(identifier[1].endswith("_ventilation") for identifier in device.identifiers)]

    assert len(ventilators) == 1
    assert ventilators[0].model == expected_model


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_devices_registry_snapshot(hass: HomeAssistant, lennox_config_entry: MockConfigEntry, snapshot: SnapshotAssertion) -> None:
    """The devices registered for the config entry match the snapshot, including how they link to the controller."""
    device_registry = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_registry, lennox_config_entry.entry_id)

    def _via_name(device: dr.DeviceEntry) -> str | None:
        if device.via_device_id is None:
            return None
        return device_registry.async_get(device.via_device_id).name

    # Registry ids are generated at random, so the snapshot refers to devices by name.
    summary = [
        {
            "name": device.name,
            "manufacturer": device.manufacturer,
            "model": device.model,
            "hw_version": device.hw_version,
            "sw_version": device.sw_version,
            "area_id": device.area_id,
            "identifiers": sorted(map(list, device.identifiers)),
            "via_device": _via_name(device),
        }
        for device in sorted(devices, key=lambda device: device.name or "")
    ]
    assert summary == snapshot


@pytest.mark.parametrize(
    ("device_class", "equipment_method", "unit_type_attr", "expected_name"),
    [
        pytest.param(S30OutdoorUnit, "get_outdoor_unit_equipment", "outdoorUnitType", "Home outdoor unit", id="outdoor_unit"),
        pytest.param(S30IndoorUnit, "get_indoor_unit_equipment", "indoorUnitType", "Home indoor unit", id="indoor_unit"),
    ],
)
def test_unit_register_device_generic_name(device_class, equipment_method, unit_type_attr, expected_name) -> None:
    """Without an equipment type name or unit type, a unit is registered under a generic name."""
    system = MagicMock()
    system.name = "Home"
    setattr(system, unit_type_attr, None)
    getattr(system, equipment_method).return_value = MagicMock(equipment_type_name=None, unit_serial_number=None)
    unit = device_class(MagicMock(), MagicMock(entry_id="entry"), system, MagicMock(device_id="controller"))
    registry = MagicMock()

    with patch.object(dr, "async_get", return_value=registry):
        unit.register_device()

    assert registry.async_get_or_create.call_args.kwargs["name"] == expected_name


@pytest.mark.parametrize(
    ("model", "device_name", "expected"),
    [
        ("22V25", "Basement", "System Basement Sensor"),
        ("22V25", "air_sensor", "System air sensor Sensor"),
        ("UNKNOWN", "Basement", "System Basement BLE"),
        ("UNKNOWN", "", "System BLE"),
    ],
)
def test_ble_device_name_suffix(model, device_name, expected) -> None:
    """Known models get their metadata suffix, unknown models get the generic BLE suffix, and an empty device name is skipped."""
    system = MagicMock(name="system")
    system.name = "System"
    ble_device = MagicMock()
    ble_device.controlModelNumber = model
    ble_device.deviceName = device_name

    assert helper_create_ble_device_name(system, ble_device) == expected
