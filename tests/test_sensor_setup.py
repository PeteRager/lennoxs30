"""Tests the setup of sensors"""

# pylint: disable=consider-using-enumerate
import logging
from unittest.mock import Mock, patch

import pytest
from homeassistant.const import Platform, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from lennoxs30api.s30api_async import (
    LENNOX_PRODUCT_TYPE_S40,
    LENNOX_STATUS_GOOD,
    LENNOX_STATUS_NOT_EXIST,
    lennox_system,
)

from pytest_homeassistant.common import MockConfigEntry, snapshot_platform
from syrupy.assertion import SnapshotAssertion

from custom_components.lennoxs30 import DOMAIN, Manager
from custom_components.lennoxs30.const import MANAGER
from custom_components.lennoxs30.sensor import (
    S30ActiveAlertsList,
    S30AlertSensor,
    S30DiagSensor,
    S30HumiditySensor,
    S30InverterPowerSensor,
    S30OutdoorTempSensor,
    S30TempSensor,
    S30ZoneDemandSensor,
    S30ZoneHumidityOperationSensor,
    S30ZoneRuntimeSensor,
    async_setup_entry,
)
from custom_components.lennoxs30.sensor_ble import S40BleSensor
from custom_components.lennoxs30.sensor_iaq import S40IAQSensor
from custom_components.lennoxs30.sensor_wifi import WifiRSSISensor
from custom_components.lennoxs30.sensor_wt_env import WTEnvSensor
from tests.conftest import LOCAL_SYSTEM_ID, LOCAL_SYSTEM_MESSAGE_FILES, loadfile


def without_zone_runtime_sensors(async_add_entities: Mock) -> list:
    """Return the added sensors, excluding the zone runtime sensors that are always created."""
    if not async_add_entities.called:
        return []
    return [sensor for sensor in async_add_entities.call_args[0][0] if not isinstance(sensor, S30ZoneRuntimeSensor)]


@pytest.mark.asyncio()
async def test_async_setup_entry(hass, manager: Manager, caplog):
    """Tests the sensor setup"""
    system: lennox_system = manager.api.system_list[0]
    entry = manager.config_entry
    hass.data["lennoxs30"] = {}
    hass.data["lennoxs30"][entry.unique_id] = {MANAGER: manager}

    # No sensors should be created
    system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
    manager.create_inverter_power = False
    manager.create_sensors = False
    manager.create_diagnostic_sensors = False
    manager.create_alert_sensors = False
    manager.api.isLANConnection = False
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert without_zone_runtime_sensors(async_add_entities) == []

    manager.api.isLANConnection = True
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 1
    sensor_list = without_zone_runtime_sensors(async_add_entities)
    assert len(sensor_list) == 1
    assert isinstance(sensor_list[0], WifiRSSISensor)
    manager.api.isLANConnection = False

    # Outdoor Temperature Sensor
    system.outdoorTemperatureStatus = LENNOX_STATUS_GOOD
    manager.create_inverter_power = False
    manager.create_sensors = False
    manager.create_diagnostic_sensors = False
    manager.create_alert_sensors = False
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 1
    sensor_list = without_zone_runtime_sensors(async_add_entities)
    assert len(sensor_list) == 1
    assert isinstance(sensor_list[0], S30OutdoorTempSensor)

    # Inverter Power Sensor
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = True
        manager.create_sensors = False
        manager.create_diagnostic_sensors = False
        async_add_entities = Mock()

        system.relayServerConnected = False
        system.internetStatus = False
        system.diagLevel = 0

        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 1
        assert isinstance(sensor_list[0], S30InverterPowerSensor)
        assert len(caplog.records) == 1
        assert "diagLevel" in caplog.messages[0]
        assert "2" in caplog.messages[0]

    # Inverter Power Sensor
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = True
        manager.create_sensors = False
        manager.create_diagnostic_sensors = False
        async_add_entities = Mock()

        system.relayServerConnected = True
        system.internetStatus = False
        system.diagLevel = 2

        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 1
        assert isinstance(sensor_list[0], S30InverterPowerSensor)
        assert len(caplog.records) == 1
        assert "relayServerConnected" in caplog.messages[0]

    # Inverter Power Sensor
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = True
        manager.create_sensors = False
        manager.create_diagnostic_sensors = False
        async_add_entities = Mock()

        system.relayServerConnected = False
        system.internetStatus = True
        system.diagLevel = 2

        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 1
        assert isinstance(sensor_list[0], S30InverterPowerSensor)
        assert len(caplog.records) == 1
        assert "internetStatus" in caplog.messages[0]

    # Inverter Power Sensor
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = True
        manager.create_sensors = False
        manager.create_diagnostic_sensors = False
        async_add_entities = Mock()
        system.relayServerConnected = False
        system.internetStatus = False
        system.diagLevel = 2
        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 1
        assert isinstance(sensor_list[0], S30InverterPowerSensor)
        assert len(caplog.records) == 0

    # Tempereature and Humidity Sensors
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = False
        manager.create_sensors = True
        manager.create_diagnostic_sensors = False
        async_add_entities = Mock()
        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 2 * system.numberOfZones
        for i in range(system.numberOfZones):
            assert isinstance(sensor_list[i * 2], S30TempSensor)
            assert isinstance(sensor_list[(i * 2) + 1], S30HumiditySensor)
        assert len(caplog.records) == 0

    # Diagnostic Sensors
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = False
        manager.create_sensors = False
        manager.create_diagnostic_sensors = True
        system.diagLevel = 2
        async_add_entities = Mock()
        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 47
        for i in range(len(sensor_list)):
            assert isinstance(sensor_list[i], S30DiagSensor)
        assert len(caplog.records) == 0

    # Inverter Power Sensor Internet Connected
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = False
        manager.create_sensors = False
        manager.create_diagnostic_sensors = True
        async_add_entities = Mock()

        system.relayServerConnected = False
        system.internetStatus = True
        system.diagLevel = 2

        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 47
        for i in range(len(sensor_list)):
            assert isinstance(sensor_list[i], S30DiagSensor)
        assert len(caplog.records) == 1
        assert "internetStatus" in caplog.messages[0]

    # Inverter Power Sensor Diag Level Not 2
    with caplog.at_level(logging.WARNING):
        caplog.clear()
        system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
        manager.create_inverter_power = False
        manager.create_sensors = False
        manager.create_diagnostic_sensors = True
        async_add_entities = Mock()

        system.relayServerConnected = False
        system.internetStatus = False
        system.diagLevel = 0

        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 47
        for i in range(len(sensor_list)):
            assert isinstance(sensor_list[i], S30DiagSensor)
        assert len(caplog.records) == 1
        assert "diagLevel 2" in caplog.messages[0]

    # Alert Sensors
    system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
    manager.create_inverter_power = False
    manager.create_sensors = False
    manager.create_diagnostic_sensors = False
    manager.create_alert_sensors = True
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 1
    sensor_list = without_zone_runtime_sensors(async_add_entities)
    assert len(sensor_list) == 2
    assert isinstance(sensor_list[0], S30AlertSensor)
    assert isinstance(sensor_list[1], S30ActiveAlertsList)

    # BLE Sensors
    message = loadfile("system_04_furn_ac_zoning_ble.json", system.sysId)
    system.processMessage(message)
    system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
    manager.create_inverter_power = False
    manager.create_sensors = False
    manager.create_diagnostic_sensors = False
    manager.create_alert_sensors = False
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 1
    sensor_list = without_zone_runtime_sensors(async_add_entities)
    assert len(sensor_list) == 34
    for index in range(34):
        assert isinstance(sensor_list[index], S40BleSensor | S40IAQSensor)

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        system.ble_devices[512].inputs.pop(4000)
        system.ble_devices[512].inputs.pop(4051)
        async_add_entities = Mock()
        await async_setup_entry(hass, entry, async_add_entities)
        assert async_add_entities.called == 1
        sensor_list = without_zone_runtime_sensors(async_add_entities)
        assert len(sensor_list) == 32
        assert len(caplog.records) == 2

        assert system.ble_devices[512].deviceName in caplog.messages[0]
        assert "4000" in caplog.messages[0]
        assert "input_id" in caplog.messages[0]
        assert "rssi" in caplog.messages[0]

        assert system.ble_devices[512].deviceName in caplog.messages[1]
        assert "4051" in caplog.messages[1]
        assert "status_id" in caplog.messages[1]
        assert "temperature" in caplog.messages[1]

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        system.ble_devices[513].controlModelNumber = "SOME_NEW_DEVICE"
        system.ble_devices.pop(512)
        system.ble_devices.pop(576)
        async_add_entities = Mock()
        await async_setup_entry(hass, entry, async_add_entities)
        assert without_zone_runtime_sensors(async_add_entities) == []
        assert len(caplog.records) == 1

        assert system.ble_devices[513].deviceName in caplog.messages[0]
        assert "SOME_NEW_DEVICE" in caplog.messages[0]

    # Weather Sensors
    message = loadfile("weather.json", system.sysId)
    system.processMessage(message)
    system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
    manager.create_inverter_power = False
    manager.create_sensors = False
    manager.create_diagnostic_sensors = False
    manager.create_alert_sensors = False
    async_add_entities = Mock()

    # Weather only supported on S40
    assert not system.is_s40
    await async_setup_entry(hass, entry, async_add_entities)
    assert without_zone_runtime_sensors(async_add_entities) == []

    system.productType = LENNOX_PRODUCT_TYPE_S40
    assert system.is_s40
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 1

    sensor_list = without_zone_runtime_sensors(async_add_entities)
    assert len(sensor_list) == 10
    for index in range(10):
        sensor = sensor_list[index]
        assert isinstance(sensor, WTEnvSensor)
        assert sensor.native_value is not None
        assert sensor.available

    sensor: WTEnvSensor = sensor_list[9]
    assert manager.is_metric
    assert sensor.native_unit_of_measurement == UnitOfTemperature.CELSIUS

    manager.is_metric = False
    await async_setup_entry(hass, entry, async_add_entities)
    sensor_list = without_zone_runtime_sensors(async_add_entities)
    assert len(sensor_list) == 10
    for index in range(10):
        assert isinstance(sensor_list[index], WTEnvSensor)

    sensor: WTEnvSensor = sensor_list[9]
    assert sensor.native_unit_of_measurement == UnitOfTemperature.FAHRENHEIT


@pytest.mark.asyncio
@pytest.mark.parametrize("create_sensors", [False, True])
async def test_zone_runtime_sensors_created_for_each_zone(hass: HomeAssistant, manager: Manager, create_sensors: bool) -> None:
    """Zone runtime sensors are created for every active zone, regardless of create_sensors or what the zone reports."""
    system: lennox_system = manager.api.system_list[0]
    entry = manager.config_entry
    hass.data["lennoxs30"] = {}
    hass.data["lennoxs30"][entry.unique_id] = {MANAGER: manager}

    system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
    manager.create_inverter_power = False
    manager.create_sensors = create_sensors
    manager.create_diagnostic_sensors = False
    manager.create_alert_sensors = False
    manager.api.isLANConnection = False

    for zone in system.zone_list:
        zone.demand = None

    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    sensor_list = async_add_entities.call_args[0][0]

    expected_types = [S30ZoneHumidityOperationSensor, S30ZoneDemandSensor]
    if create_sensors:
        expected_types = [S30TempSensor, S30HumiditySensor, *expected_types]
    per_zone = len(expected_types)
    assert len(sensor_list) == per_zone * system.numberOfZones
    for i in range(system.numberOfZones):
        for offset, expected_type in enumerate(expected_types):
            assert isinstance(sensor_list[(i * per_zone) + offset], expected_type)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("humidification_option", "dehumidification_option", "expected"),
    [(False, False, False), (True, False, True), (False, True, True), (True, True, True)],
)
async def test_zone_humidity_operation_sensor_requires_humidity_option(
    hass: HomeAssistant, manager: Manager, humidification_option: bool, dehumidification_option: bool, expected: bool
) -> None:
    """The humidity operation sensor is only created for zones that can humidify or dehumidify."""
    system: lennox_system = manager.api.system_list[0]
    entry = manager.config_entry
    hass.data["lennoxs30"] = {}
    hass.data["lennoxs30"][entry.unique_id] = {MANAGER: manager}

    system.outdoorTemperatureStatus = LENNOX_STATUS_NOT_EXIST
    manager.create_inverter_power = False
    manager.create_sensors = False
    manager.create_diagnostic_sensors = False
    manager.create_alert_sensors = False
    manager.api.isLANConnection = False

    for zone in system.zone_list:
        zone.humidificationOption = humidification_option
        zone.dehumidificationOption = dehumidification_option

    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    sensor_list = async_add_entities.call_args[0][0]

    humidity_operation_sensors = [s for s in sensor_list if isinstance(s, S30ZoneHumidityOperationSensor)]
    assert len(humidity_operation_sensors) == (system.numberOfZones if expected else 0)
    assert len([s for s in sensor_list if isinstance(s, S30ZoneDemandSensor)]) == system.numberOfZones


def _messages_with_zone_humidity_options(humidification_option: bool, dehumidification_option: bool) -> list[dict]:
    """Return the default system messages with the humidity options set on every zone."""
    messages = [loadfile(name, LOCAL_SYSTEM_ID) for name in LOCAL_SYSTEM_MESSAGE_FILES]
    for message in messages:
        for zone in message["Data"].get("zones", []):
            zone["config"]["humidificationOption"] = humidification_option
            zone["config"]["dehumidificationOption"] = dehumidification_option
    return messages


@pytest.mark.parametrize(
    ("lennox_messages", "expected"),
    [
        (_messages_with_zone_humidity_options(False, False), False),
        (_messages_with_zone_humidity_options(True, False), True),
        (_messages_with_zone_humidity_options(False, True), True),
        (_messages_with_zone_humidity_options(True, True), True),
    ],
    ids=["none", "humidification", "dehumidification", "both"],
)
@pytest.mark.usefixtures("platform_sensor", "load_lennox_config_entry")
async def test_zone_humidity_operation_sensor_registered(entity_registry: er.EntityRegistry, expected: bool) -> None:
    """The humidity operation sensor is only registered for active zones that can humidify or dehumidify."""
    for zone_id in range(3):
        entity_id = entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T_ZONE_HUM_OP")
        assert (entity_id is not None) is expected
        assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, f"HD21212121_{zone_id}_T_ZONE_DEMAND") is not None
    # Zone 4 is not active so never gets the sensor.
    assert entity_registry.async_get_entity_id(Platform.SENSOR, DOMAIN, "HD21212121_3_T_ZONE_HUM_OP") is None


@pytest.fixture(name="platform_sensor")
def platform_sensor_fixture():
    """Only load the sensor platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SENSOR]):
        yield


@pytest.mark.usefixtures("entity_registry_enabled_by_default", "platform_sensor", "load_lennox_config_entry")
async def test_sensors_snapshot(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    snapshot: SnapshotAssertion,
    lennox_config_entry: MockConfigEntry,
) -> None:
    """Test the sensor entities created for a local connection."""
    await snapshot_platform(hass, entity_registry, snapshot, lennox_config_entry.entry_id)
