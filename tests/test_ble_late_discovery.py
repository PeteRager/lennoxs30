"""Tests BLE devices that are discovered after the platforms are setup."""

from unittest.mock import patch

import pytest
from pytest_homeassistant.common import MockConfigEntry

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from tests.conftest import LOCAL_SYSTEM_ID, LennoxMessageSender, MockLennoxApi, lennox_messages_with_files, loadfile

BLE_SENSOR_COUNT = 34
BLE_BINARY_SENSOR_COUNT = 12
BLE_CONFIG_DATA = loadfile("system_04_furn_ac_zoning_ble.json", LOCAL_SYSTEM_ID)["Data"]
# A status update without the device config: the device exists in the API but has no model or entities yet
BLE_STATUS_ONLY_DATA = {
    "ble": {
        "publisher": {"publisherName": "lcc"},
        "devices": [
            {
                "id": 1,
                "device": {
                    "wdn": 512,
                    "zId": 0,
                    "deviceType": "ras",
                    "devStatus": {
                        "commStatus": "active",
                        "inputsStatus": [
                            {
                                "id": 0,
                                "status": {
                                    "name": "rssi",
                                    "vid": 4000,
                                    "format": "int8",
                                    "values": [{"id": 0, "value": "-47"}],
                                    "unit": "none",
                                },
                            }
                        ],
                    },
                },
            }
        ],
    }
}


def _messages_without_ble() -> list[dict]:
    """The default system messages without the BLE device list, so the BLE devices arrive after setup."""
    return [message for message in lennox_messages_with_files() if "ble" not in message["Data"]]


def _ble_device_ids(hass: HomeAssistant, entry: MockConfigEntry) -> set[str]:
    device_registry = dr.async_get(hass)
    return {
        identifier[1]
        for device in dr.async_entries_for_config_entry(device_registry, entry.entry_id)
        for identifier in device.identifiers
        if "_ble_" in identifier[1]
    }


def _ble_entity_ids(entity_registry: er.EntityRegistry, entry: MockConfigEntry, platform: Platform) -> set[str]:
    return {
        entity.unique_id
        for entity in er.async_entries_for_config_entry(entity_registry, entry.entry_id)
        if entity.domain == platform and "_BLE_" in entity.unique_id
    }


@pytest.mark.parametrize("lennox_messages", [_messages_without_ble()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_devices_arrive_after_setup(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    lennox_config_entry: MockConfigEntry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """BLE devices sent after setup get devices and entities, and resending the config does not duplicate them."""
    assert not _ble_device_ids(hass, lennox_config_entry)
    assert not _ble_entity_ids(entity_registry, lennox_config_entry, Platform.SENSOR)

    await send_lennox_message(BLE_CONFIG_DATA)
    assert _ble_device_ids(hass, lennox_config_entry) == {"HD21212121_ble_512", "HD21212121_ble_513", "HD21212121_ble_576"}
    assert len(_ble_entity_ids(entity_registry, lennox_config_entry, Platform.SENSOR)) == BLE_SENSOR_COUNT
    assert len(_ble_entity_ids(entity_registry, lennox_config_entry, Platform.BINARY_SENSOR)) == BLE_BINARY_SENSOR_COUNT

    await send_lennox_message(BLE_CONFIG_DATA)
    assert len(_ble_device_ids(hass, lennox_config_entry)) == 3
    assert len(_ble_entity_ids(entity_registry, lennox_config_entry, Platform.SENSOR)) == BLE_SENSOR_COUNT
    assert len(_ble_entity_ids(entity_registry, lennox_config_entry, Platform.BINARY_SENSOR)) == BLE_BINARY_SENSOR_COUNT


@pytest.mark.parametrize("lennox_messages", [_messages_without_ble()])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_status_update_before_config(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    lennox_config_entry: MockConfigEntry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """A BLE status update without the device config creates no devices or entities, the config message then creates them."""
    await send_lennox_message(BLE_STATUS_ONLY_DATA)
    assert not _ble_device_ids(hass, lennox_config_entry)
    assert not _ble_entity_ids(entity_registry, lennox_config_entry, Platform.SENSOR)
    assert not _ble_entity_ids(entity_registry, lennox_config_entry, Platform.BINARY_SENSOR)

    await send_lennox_message(BLE_CONFIG_DATA)
    assert len(_ble_device_ids(hass, lennox_config_entry)) == 3
    assert len(_ble_entity_ids(entity_registry, lennox_config_entry, Platform.SENSOR)) == BLE_SENSOR_COUNT
    assert len(_ble_entity_ids(entity_registry, lennox_config_entry, Platform.BINARY_SENSOR)) == BLE_BINARY_SENSOR_COUNT


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ble_devices_callback_registered_once(
    hass: HomeAssistant, lennox_config_entry: MockConfigEntry, mock_lennox_api: MockLennoxApi
) -> None:
    """Reconnecting does not register the device callback a second time."""
    system = mock_lennox_api.api.system_list[0]
    callback_count = len(system._callbacks)
    with patch("custom_components.lennoxs30.RETRY_INTERVAL_SECONDS", 0.01):
        await mock_lennox_api.async_disconnect()
        await mock_lennox_api.async_reconnect()
        await hass.async_block_till_done()
    assert len(system._callbacks) == callback_count
