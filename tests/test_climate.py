# pylint: disable=too-many-lines
# pylint: disable=missing-module-docstring
# pylint: disable=missing-function-docstring
# pylint: disable=invalid-name
# pylint: disable=protected-access
# pylint: disable=line-too-long

import logging
from unittest.mock import patch

from custom_components.lennoxs30 import DOMAIN, Manager
from custom_components.lennoxs30.climate import PRESET_CANCEL_AWAY_MODE, PRESET_CANCEL_HOLD, PRESET_SCHEDULE_OVERRIDE, S30Climate
from custom_components.lennoxs30.const import LENNOX_DOMAIN
from lennoxs30api.s30api_async import (
    LENNOX_BAD_STATUS,
    LENNOX_HUMID_OPERATION_DEHUMID,
    LENNOX_HUMID_OPERATION_OFF,
    LENNOX_HUMID_OPERATION_WAITING,
    LENNOX_HUMIDITY_MODE_DEHUMIDIFY,
    LENNOX_HUMIDITY_MODE_HUMIDIFY,
    LENNOX_HUMIDITY_MODE_OFF,
    LENNOX_HVAC_COOL,
    LENNOX_HVAC_EMERGENCY_HEAT,
    LENNOX_HVAC_HEAT,
    LENNOX_HVAC_HEAT_COOL,
    LENNOX_HVAC_OFF,
    LENNOX_PARAMETER_SINGLE_SETPOINT_MODE,
    LENNOX_SA_SETPOINT_STATE_AWAY,
    LENNOX_SA_SETPOINT_STATE_HOME,
    LENNOX_SA_STATE_DISABLED,
    LENNOX_STATUS_GOOD,
    LENNOX_TEMP_OPERATION_COOLING,
    LENNOX_TEMP_OPERATION_OFF,
    LENNOX_ZONING_MODE_CENTRAL,
    LENNOX_ZONING_MODE_ZONED,
    lennox_system,
    lennox_zone,
)
import pytest

from homeassistant.components.climate import ClimateEntityFeature
from homeassistant.components.climate.const import ATTR_MAX_TEMP, ATTR_MIN_TEMP, PRESET_AWAY, PRESET_NONE, HVACAction, HVACMode
from homeassistant.const import Platform, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM, UnitSystem

from tests.conftest import LennoxMessageSender, conf_test_exception_handling, conftest_base_entity_availability, lennox_messages_with_files

# Setpoint limits of zones 0 and 1 in tests/messages/system_04_furn_ac_zoning_zones.json, keyed by the imperial attribute name.
ZONE_0_IMPERIAL_LIMITS = {"minCsp": 61, "maxCsp": 99, "minHsp": 40, "maxHsp": 86}
ZONE_0_METRIC_LIMITS = {"minCsp": 16, "maxCsp": 37, "minHsp": 4.5, "maxHsp": 30}
ZONE_0_CLIMATE = "HD21212121_0_T"
ZONE_1_CLIMATE = "HD21212121_1_T"


def _set_single_setpoint_mode(node: object, value: str) -> None:
    """Set every Single Setpoint Mode parameter found in a message."""
    if isinstance(node, dict):
        if node.get("pid") == LENNOX_PARAMETER_SINGLE_SETPOINT_MODE:
            node["value"] = value
        for child in node.values():
            _set_single_setpoint_mode(child, value)
    elif isinstance(node, list):
        for child in node:
            _set_single_setpoint_mode(child, value)


@pytest.fixture(name="lennox_messages")
def lennox_messages_single_setpoint_fixture(single_setpoint_mode: bool) -> list[dict]:
    """The local system messages, with the system's single setpoint mode set as parametrized."""
    messages = lennox_messages_with_files()
    _set_single_setpoint_mode(messages, "1" if single_setpoint_mode else "0")
    return messages


@pytest.mark.asyncio
@pytest.mark.parametrize("unit_system", [METRIC_SYSTEM, US_CUSTOMARY_SYSTEM], ids=["metric", "imperial"])
@pytest.mark.parametrize(
    ("system_mode", "single_setpoint_mode", "min_attr", "max_attr"),
    [
        (LENNOX_HVAC_OFF, True, "minCsp", "maxHsp"),
        (LENNOX_HVAC_COOL, True, "minCsp", "maxCsp"),
        (LENNOX_HVAC_HEAT, True, "minHsp", "maxHsp"),
        (LENNOX_HVAC_EMERGENCY_HEAT, True, "minHsp", "maxHsp"),
        (LENNOX_HVAC_HEAT_COOL, True, "minCsp", "maxHsp"),
        (LENNOX_HVAC_HEAT_COOL, False, "minHsp", "maxCsp"),
    ],
    ids=["off", "cool", "heat", "emergency_heat", "heat_cool_single_setpoint", "heat_cool_dual_setpoint"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_min_max(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    unit_system: UnitSystem,
    system_mode: str,
    min_attr: str,
    max_attr: str,
) -> None:
    """The climate min and max temperatures follow the zone's system mode and the unit system."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    assert entity_id is not None

    await send_lennox_message({"zones": [{"id": 0, "status": {"period": {"systemMode": system_mode}}}]})

    limits = ZONE_0_METRIC_LIMITS if unit_system is METRIC_SYSTEM else ZONE_0_IMPERIAL_LIMITS
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes[ATTR_MIN_TEMP] == limits[min_attr]
    assert state.attributes[ATTR_MAX_TEMP] == limits[max_attr]


@pytest.mark.asyncio
@pytest.mark.parametrize("unit_system", [METRIC_SYSTEM, US_CUSTOMARY_SYSTEM], ids=["metric", "imperial"])
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_min_max_central_zoning(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    unit_system: UnitSystem,
) -> None:
    """Zone min and max temperatures are unchanged when the system switches to central zoning mode."""
    zone_0_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    zone_1_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    assert zone_0_entity_id is not None
    assert zone_1_entity_id is not None

    limits = ZONE_0_METRIC_LIMITS if unit_system is METRIC_SYSTEM else ZONE_0_IMPERIAL_LIMITS
    await send_lennox_message(
        {
            "zones": [
                {"id": 0, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT_COOL}}},
                {"id": 1, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT_COOL}}},
            ]
        }
    )
    for entity_id in (zone_0_entity_id, zone_1_entity_id):
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes[ATTR_MIN_TEMP] == limits["minHsp"]
        assert state.attributes[ATTR_MAX_TEMP] == limits["maxCsp"]

    # Switching to central mode disables all zones except zone 0, which then uses the system setpoints.
    await send_lennox_message({"system": {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}})
    for entity_id in (zone_0_entity_id, zone_1_entity_id):
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes[ATTR_MIN_TEMP] == limits["minHsp"]
        assert state.attributes[ATTR_MAX_TEMP] == limits["maxCsp"]


@pytest.mark.asyncio
async def test_climate_min_max_invalid_mode(hass, manager_mz: Manager, caplog):
    manager: Manager = manager_mz
    manager.is_metric = False
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)

    with caplog.at_level(logging.WARNING):
        caplog.clear()
        zone.systemMode = "INVALID_MODE"
        assert c.min_temp == 44.6
        assert c.max_temp == 95
        assert len(caplog.records) == 2


@pytest.mark.asyncio
async def test_climate_target_temperature_f(hass, manager_mz: Manager):
    manager: Manager = manager_mz
    manager.is_metric = False
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert c.target_temperature == zone.getTargetTemperatureF()
    assert c1.target_temperature == zone1.getTargetTemperatureF()

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL

    assert c.target_temperature == zone.getTargetTemperatureF()
    assert c1.target_temperature is None


@pytest.mark.asyncio
async def test_climate_target_temperature_c(hass, manager_mz: Manager):
    manager: Manager = manager_mz
    manager.is_metric = True
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert c.target_temperature == zone.getTargetTemperatureC()
    assert c1.target_temperature == zone1.getTargetTemperatureC()

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL

    assert c.target_temperature == zone.getTargetTemperatureC()
    assert c1.target_temperature is None


@pytest.mark.asyncio
async def test_climate_target_temperature_high_f(hass, manager_mz: Manager):
    manager: Manager = manager_mz
    manager.is_metric = False
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_high is None
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_high is None

    system.single_setpoint_mode = False
    assert zone.systemMode == LENNOX_HVAC_HEAT
    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_high is None
    assert zone1.systemMode == LENNOX_HVAC_COOL
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_high is None

    zone.systemMode = LENNOX_HVAC_HEAT_COOL
    zone1.systemMode = LENNOX_HVAC_HEAT_COOL

    assert c.is_single_setpoint_active() is False
    assert c.target_temperature_high == zone.csp
    assert c1.target_temperature_high == zone1.csp

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c.target_temperature_high == zone.csp
    assert c1.target_temperature_high is None


@pytest.mark.asyncio
async def test_climate_target_temperature_high_c(hass, manager_mz: Manager):
    manager: Manager = manager_mz
    manager.is_metric = True
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_high is None
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_high is None

    system.single_setpoint_mode = False
    assert zone.systemMode == LENNOX_HVAC_HEAT
    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_high is None
    assert zone1.systemMode == LENNOX_HVAC_COOL
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_high is None

    zone.systemMode = LENNOX_HVAC_HEAT_COOL
    zone1.systemMode = LENNOX_HVAC_HEAT_COOL

    assert c.is_single_setpoint_active() is False
    assert c.target_temperature_high == zone.cspC
    assert c1.target_temperature_high == zone1.cspC

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c.target_temperature_high == zone.cspC
    assert c1.target_temperature_high is None


@pytest.mark.asyncio
async def test_climate_target_temperature_low_f(hass, manager_mz: Manager):
    manager: Manager = manager_mz
    manager.is_metric = False
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_low is None
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_low is None

    system.single_setpoint_mode = False
    assert zone.systemMode == LENNOX_HVAC_HEAT
    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_low is None
    assert zone1.systemMode == LENNOX_HVAC_COOL
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_low is None

    zone.systemMode = LENNOX_HVAC_HEAT_COOL
    zone1.systemMode = LENNOX_HVAC_HEAT_COOL

    assert c.is_single_setpoint_active() is False
    assert c.target_temperature_low == zone.hsp
    assert c1.target_temperature_low == zone1.hsp

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c.target_temperature_low == zone.hsp
    assert c1.target_temperature_low is None


@pytest.mark.asyncio
async def test_climate_target_temperature_low_c(hass, manager_mz: Manager):
    manager: Manager = manager_mz
    manager.is_metric = True
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_low is None
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_low is None

    system.single_setpoint_mode = False
    assert zone.systemMode == LENNOX_HVAC_HEAT
    assert c.is_single_setpoint_active() is True
    assert c.target_temperature_low is None
    assert zone1.systemMode == LENNOX_HVAC_COOL
    assert c1.is_single_setpoint_active() is True
    assert c1.target_temperature_low is None

    zone.systemMode = LENNOX_HVAC_HEAT_COOL
    zone1.systemMode = LENNOX_HVAC_HEAT_COOL

    assert c.is_single_setpoint_active() is False
    assert c.target_temperature_low == zone.hspC
    assert c1.target_temperature_low == zone1.hspC

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c.target_temperature_low == zone.hspC
    assert c1.target_temperature_low is None


@pytest.mark.asyncio
async def test_climate_system_subscription(hass, manager_mz: Manager):
    manager: Manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    await c.async_added_to_hass()

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        update_set = {
            "enabled": not system.sa_enabled,
            "reset": not system.sa_reset,
            "cancel": not system.sa_cancel,
            "state": "Cancelled",
            "setpointState": "a setpoint state",
            "zoningMode": LENNOX_ZONING_MODE_CENTRAL,
        }
        system.attr_updater(update_set, "enabled", "sa_enabled")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 1
        system.attr_updater(update_set, "reset", "sa_reset")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 2
        system.attr_updater(update_set, "cancel", "sa_cancel")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 3
        system.attr_updater(update_set, "state", "sa_state")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 4
        system.attr_updater(update_set, "setpointState", "sa_setpointState")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 5
        system.attr_updater(update_set, "zoningMode", "zoningMode")
        system.executeOnUpdateCallbacks()
        assert update_callback.call_count == 6

    conftest_base_entity_availability(manager, system, c)

    with patch.object(c, "schedule_update_ha_state") as update_callback:
        zone._dirty = True
        zone.executeOnUpdateCallbacks()
        assert update_callback.call_count == 1


@pytest.mark.asyncio
async def test_climate_preset_mode(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert system.get_manual_away_mode() is True
    assert c.preset_mode == PRESET_AWAY
    system.manualAwayMode = False
    assert zone.scheduleId == zone.getManualModeScheduleId()
    assert c.preset_mode == PRESET_NONE
    system.sa_enabled = True
    assert zone.scheduleId == zone.getManualModeScheduleId()
    assert c.preset_mode == PRESET_NONE
    system.sa_setpointState = LENNOX_SA_SETPOINT_STATE_AWAY
    assert c.preset_mode == PRESET_AWAY
    system.sa_setpointState = LENNOX_SA_SETPOINT_STATE_HOME
    assert c.preset_mode == PRESET_NONE

    zone.scheduleId = 2
    assert c.preset_mode == "winter"
    zone.overrideActive = True
    assert c.preset_mode == PRESET_SCHEDULE_OVERRIDE

    # Zoning tests, switching the central mode disabled all zone except zone 0
    zone1.scheduleId = 2
    assert c1.preset_mode == "winter"
    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c.preset_mode == PRESET_SCHEDULE_OVERRIDE
    assert c1.preset_mode is None

    zone.overrideActive = False
    with patch.object(system, "getSchedule") as get_schedule:
        get_schedule.return_value = None
        assert c.preset_mode == PRESET_NONE

    zone.scheduleId = None
    assert c.preset_mode == PRESET_NONE


@pytest.mark.asyncio
async def test_climate_set_preset_mode(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert system.get_manual_away_mode() is True
    assert system.get_smart_away_mode() is False
    with patch.object(system, "set_manual_away_mode") as set_manual_away:
        with patch.object(system, "cancel_smart_away") as cancel_smart_away:
            await c.async_set_preset_mode(PRESET_CANCEL_AWAY_MODE)
            assert set_manual_away.call_count == 1
            arg0 = set_manual_away.await_args[0][0]
            assert arg0 is False
            assert cancel_smart_away.call_count == 0

    system.sa_enabled = True
    system.sa_setpointState = LENNOX_SA_SETPOINT_STATE_AWAY
    assert system.get_manual_away_mode() is True
    assert system.get_smart_away_mode() is True
    with patch.object(system, "set_manual_away_mode") as set_manual_away:
        with patch.object(system, "cancel_smart_away") as cancel_smart_away:
            await c.async_set_preset_mode(PRESET_CANCEL_AWAY_MODE)
            assert set_manual_away.call_count == 1
            arg0 = set_manual_away.await_args[0][0]
            assert arg0 is False
            assert cancel_smart_away.call_count == 1

    system.manualAwayMode = False
    system.sa_enabled = True
    assert system.get_manual_away_mode() is False
    assert system.get_smart_away_mode() is True
    with patch.object(system, "set_manual_away_mode") as set_manual_away:
        with patch.object(system, "cancel_smart_away") as cancel_smart_away:
            await c.async_set_preset_mode(PRESET_CANCEL_AWAY_MODE)
            assert set_manual_away.call_count == 0
            assert cancel_smart_away.call_count == 1

    system.manualAwayMode = False
    system.sa_enabled = False
    assert system.get_manual_away_mode() is False
    assert system.get_smart_away_mode() is False
    with caplog.at_level(logging.WARNING), patch.object(system, "set_manual_away_mode") as set_manual_away:
        with patch.object(system, "cancel_smart_away") as cancel_smart_away:
            caplog.clear()
            await c.async_set_preset_mode(PRESET_CANCEL_AWAY_MODE)
            assert set_manual_away.call_count == 0
            assert cancel_smart_away.call_count == 0
            assert len(caplog.records) == 1
            msg = caplog.messages[0]
            assert "Ignoring request to cancel away mode because system is not in away mode" in msg

    system.manualAwayMode = False
    system.sa_enabled = False
    system.sa_state = LENNOX_SA_STATE_DISABLED
    assert system.get_manual_away_mode() is False
    assert system.get_smart_away_mode() is False
    with patch.object(system, "set_manual_away_mode") as set_manual_away:
        with patch.object(system, "cancel_smart_away") as cancel_smart_away:
            await c.async_set_preset_mode(PRESET_AWAY)
            assert set_manual_away.call_count == 1
            arg0 = set_manual_away.await_args[0][0]
            assert arg0 is True
            assert cancel_smart_away.call_count == 0

    system.manualAwayMode = True
    system.sa_enabled = False
    system.sa_state = LENNOX_SA_STATE_DISABLED
    assert system.get_manual_away_mode() is True
    assert system.get_smart_away_mode() is False
    with patch.object(system, "set_manual_away_mode") as set_manual_away, patch.object(zone, "setSchedule") as zone_set_schedule:
        await c.async_set_preset_mode("winter")
        assert set_manual_away.call_count == 1
        arg0 = set_manual_away.await_args[0][0]
        assert arg0 is False
        assert zone_set_schedule.call_count == 1
        arg0 = zone_set_schedule.await_args[0][0]
        assert arg0 == "winter"

    system.manualAwayMode = False
    system.sa_enabled = True
    system.sa_state = LENNOX_SA_STATE_DISABLED
    assert system.get_manual_away_mode() is False
    assert system.get_smart_away_mode() is True
    with patch.object(system, "cancel_smart_away") as cancel_smart_away, patch.object(zone, "setSchedule") as zone_set_schedule:
        await c.async_set_preset_mode("winter")
        assert cancel_smart_away.call_count == 1
        assert zone_set_schedule.call_count == 1
        arg0 = zone_set_schedule.await_args[0][0]
        assert arg0 == "winter"

    system.manualAwayMode = False
    system.sa_enabled = False
    system.sa_state = LENNOX_SA_STATE_DISABLED
    assert system.get_manual_away_mode() is False
    assert system.get_smart_away_mode() is False
    with patch.object(zone, "setScheduleHold") as zone_set_schedule_hold:
        await c.async_set_preset_mode(PRESET_CANCEL_HOLD)
        assert zone_set_schedule_hold.call_count == 1
        arg0 = zone_set_schedule_hold.await_args[0][0]
        assert arg0 is False

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL

    system.manualAwayMode = False
    system.sa_enabled = False
    system.sa_state = LENNOX_SA_STATE_DISABLED
    assert system.get_manual_away_mode() is False
    assert system.get_smart_away_mode() is False
    with patch.object(zone, "setManualMode") as zone_set_manual_mode:
        await c.async_set_preset_mode(PRESET_NONE)
        assert zone_set_manual_mode.call_count == 1

    with pytest.raises(HomeAssistantError) as hae:
        await c.async_set_preset_mode(PRESET_SCHEDULE_OVERRIDE)
    assert PRESET_SCHEDULE_OVERRIDE in str(hae.value)

    system.manualAwayMode = False
    system.sa_enabled = False
    system.sa_state = LENNOX_SA_STATE_DISABLED
    await conf_test_exception_handling(zone, "setManualMode", c, c.async_set_preset_mode, preset_mode=PRESET_NONE)

    # Should not be able to set preset when zone is disabled.
    with caplog.at_level(logging.ERROR), patch.object(zone1, "setSchedule") as zone_set_scheduele:
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c1.async_set_preset_mode("winter")
        except HomeAssistantError as err:
            ex = err
        assert zone_set_scheduele.call_count == 0
        assert ex is not None
        assert "disabled" in str(ex)

    with caplog.at_level(logging.ERROR), patch.object(zone1, "setSchedule") as zone_set_scheduele:
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_preset_mode("invalid_preset")
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "invalid_preset" in str(ex)


@pytest.mark.asyncio
async def test_climate_extra_state_attributes(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    attrs = c.extra_state_attributes
    assert attrs["allergenDefender"] == zone.allergenDefender
    assert attrs["damper"] == zone.damper
    assert attrs["demand"] == zone.demand
    assert attrs["fan"] == "off"
    assert attrs["humidityMode"] == zone.humidityMode
    assert attrs["humOperation"] == zone.humOperation
    assert attrs["tempOperation"] == zone.tempOperation
    assert attrs["ventilation"] == zone.ventilation
    assert attrs["heatCoast"] == zone.heatCoast
    assert attrs["defrost"] == zone.defrost
    assert attrs["balancePoint"] == zone.balancePoint
    assert attrs["aux"] == zone.aux
    assert attrs["coolCoast"] == zone.coolCoast
    assert attrs["ssr"] == zone.ssr
    assert attrs["zoneEnabled"] is True
    assert attrs["zoningMode"] == system.zoningMode

    zone.fan = True
    attrs = c.extra_state_attributes
    assert attrs["allergenDefender"] == zone.allergenDefender
    assert attrs["damper"] == zone.damper
    assert attrs["demand"] == zone.demand
    assert attrs["fan"] == "on"
    assert attrs["humidityMode"] == zone.humidityMode
    assert attrs["humOperation"] == zone.humOperation
    assert attrs["tempOperation"] == zone.tempOperation
    assert attrs["ventilation"] == zone.ventilation
    assert attrs["heatCoast"] == zone.heatCoast
    assert attrs["defrost"] == zone.defrost
    assert attrs["balancePoint"] == zone.balancePoint
    assert attrs["aux"] == zone.aux
    assert attrs["coolCoast"] == zone.coolCoast
    assert attrs["ssr"] == zone.ssr
    assert attrs["zoneEnabled"] is True
    assert attrs["zoningMode"] == system.zoningMode

    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)
    attrs = c1.extra_state_attributes
    assert attrs["allergenDefender"] == zone1.allergenDefender
    assert attrs["damper"] == zone1.damper
    assert attrs["demand"] == zone1.demand
    assert attrs["fan"] == "on" if zone1.fan else "off"
    assert attrs["humidityMode"] == zone1.humidityMode
    assert attrs["humOperation"] == zone1.humOperation
    assert attrs["tempOperation"] == zone1.tempOperation
    assert attrs["ventilation"] == zone1.ventilation
    assert attrs["heatCoast"] == zone1.heatCoast
    assert attrs["defrost"] == zone1.defrost
    assert attrs["balancePoint"] == zone1.balancePoint
    assert attrs["aux"] == zone1.aux
    assert attrs["coolCoast"] == zone1.coolCoast
    assert attrs["ssr"] == zone1.ssr
    assert attrs["zoneEnabled"] is True
    assert attrs["zoningMode"] == system.zoningMode

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    attrs = c.extra_state_attributes
    assert attrs["allergenDefender"] == zone.allergenDefender
    assert attrs["damper"] == zone.damper
    assert attrs["demand"] == zone.demand
    assert attrs["fan"] == "on" if zone.fan else "off"
    assert attrs["humidityMode"] == zone.humidityMode
    assert attrs["humOperation"] == zone.humOperation
    assert attrs["tempOperation"] == zone.tempOperation
    assert attrs["ventilation"] == zone.ventilation
    assert attrs["heatCoast"] == zone.heatCoast
    assert attrs["defrost"] == zone.defrost
    assert attrs["balancePoint"] == zone.balancePoint
    assert attrs["aux"] == zone.aux
    assert attrs["coolCoast"] == zone.coolCoast
    assert attrs["ssr"] == zone.ssr
    assert attrs["zoneEnabled"] is True
    assert attrs["zoningMode"] == system.zoningMode

    attrs = c1.extra_state_attributes
    assert attrs["allergenDefender"] is None
    assert attrs["damper"] is None
    assert attrs["demand"] is None
    assert attrs["fan"] is None
    assert attrs["humidityMode"] is None
    assert attrs["humOperation"] is None
    assert attrs["tempOperation"] is None
    assert attrs["ventilation"] is None
    assert attrs["heatCoast"] is None
    assert attrs["defrost"] is None
    assert attrs["balancePoint"] is None
    assert attrs["aux"] is None
    assert attrs["coolCoast"] is None
    assert attrs["ssr"] is None
    assert attrs["zoneEnabled"] is False
    assert attrs["zoningMode"] == system.zoningMode


@pytest.mark.asyncio
async def test_climate_supported_features(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    feat = c.supported_features
    assert c.is_single_setpoint_active() is True
    assert feat & ClimateEntityFeature.TARGET_TEMPERATURE != 0
    assert feat & ClimateEntityFeature.TARGET_TEMPERATURE_RANGE == 0
    assert feat & ClimateEntityFeature.TURN_OFF != 0

    c._zone.system.single_setpoint_mode = False
    c._zone.systemMode = LENNOX_HVAC_HEAT_COOL
    feat = c.supported_features
    assert c.is_single_setpoint_active() is False
    assert feat & ClimateEntityFeature.TARGET_TEMPERATURE == 0
    assert feat & ClimateEntityFeature.TARGET_TEMPERATURE_RANGE != 0
    assert feat & ClimateEntityFeature.TURN_OFF != 0

    feat = c.supported_features
    assert c._zone.dehumidificationOption is True
    assert c._zone.humidificationOption is False
    assert c._zone.humidityMode == LENNOX_HUMIDITY_MODE_OFF
    assert feat & ClimateEntityFeature.TARGET_HUMIDITY == 0

    c._zone.humidityMode = LENNOX_HUMIDITY_MODE_DEHUMIDIFY
    feat = c.supported_features
    assert feat & ClimateEntityFeature.TARGET_HUMIDITY != 0

    c._zone.dehumidificationOption = False
    c._zone.humidificationOption = True
    c._zone.humidityMode = LENNOX_HUMIDITY_MODE_OFF
    feat = c.supported_features
    assert feat & ClimateEntityFeature.TARGET_HUMIDITY == 0

    c._zone.humidityMode = LENNOX_HUMIDITY_MODE_HUMIDIFY
    feat = c.supported_features
    assert feat & ClimateEntityFeature.TARGET_HUMIDITY != 0

    c._zone.humidificationOption = False
    feat = c.supported_features
    assert feat & ClimateEntityFeature.TARGET_HUMIDITY == 0
    assert feat & ClimateEntityFeature.PRESET_MODE != 0
    assert feat & ClimateEntityFeature.FAN_MODE != 0

    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)
    feat = c1.supported_features
    assert feat != 0
    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    feat = c1.supported_features
    assert feat == ClimateEntityFeature(0)
    feat = c.supported_features
    assert feat != 0


@pytest.mark.asyncio
async def test_target_max_min_humidity(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)

    assert zone.humidityMode == LENNOX_HUMIDITY_MODE_OFF
    assert c.target_humidity is None
    assert c.max_humidity is None
    assert c.min_humidity is None

    c._zone.humidityMode = LENNOX_HUMIDITY_MODE_DEHUMIDIFY
    assert c.target_humidity == zone.desp
    assert c.max_humidity == zone.maxDehumSp
    assert c.min_humidity == zone.minDehumSp

    c._zone.humidityMode = LENNOX_HUMIDITY_MODE_HUMIDIFY
    assert c.target_humidity == c._zone.husp
    assert c.max_humidity == zone.maxHumSp
    assert c.min_humidity == zone.minHumSp

    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)
    zone1.humidityMode = LENNOX_HUMIDITY_MODE_DEHUMIDIFY
    assert c1.target_humidity == zone1.desp
    assert c1.max_humidity == zone1.maxDehumSp
    assert c1.min_humidity == zone1.minDehumSp
    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c1.target_humidity is None
    assert c1.max_humidity is None
    assert c1.min_humidity is None
    assert c.target_humidity == c._zone.husp
    assert c.max_humidity == zone.maxHumSp
    assert c.min_humidity == zone.minHumSp


@pytest.mark.asyncio
async def test_climate_set_humidity(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)

    assert zone.humidityMode == LENNOX_HUMIDITY_MODE_OFF
    with caplog.at_level(logging.ERROR), patch.object(zone, "perform_humidify_setpoint") as perform_humidify_setpoint:
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_humidity(60)
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "off" in str(ex)
        assert "Unable to set humidity" in str(ex)
        assert perform_humidify_setpoint.call_count == 0

    zone.humidityMode = LENNOX_HUMIDITY_MODE_DEHUMIDIFY
    caplog.clear()
    with caplog.at_level(logging.ERROR), patch.object(zone, "perform_humidify_setpoint") as perform_humidify_setpoint:
        caplog.clear()
        await c.async_set_humidity(60)
        assert len(caplog.records) == 0
        assert perform_humidify_setpoint.call_count == 1
        call = perform_humidify_setpoint.mock_calls[0]
        desp = call.kwargs["r_desp"]
        assert desp == 60
        assert "r_husp" not in call.kwargs

    zone.humidityMode = LENNOX_HUMIDITY_MODE_HUMIDIFY
    caplog.clear()
    with caplog.at_level(logging.ERROR), patch.object(zone, "perform_humidify_setpoint") as perform_humidify_setpoint:
        caplog.clear()
        await c.async_set_humidity(60)
        assert len(caplog.records) == 0
        assert perform_humidify_setpoint.call_count == 1
        call = perform_humidify_setpoint.mock_calls[0]
        husp = call.kwargs["r_husp"]
        assert husp == 60
        assert "r_desp" not in call.kwargs

    zone1: lennox_zone = system.zone_list[1]
    zone1.humidityMode = LENNOX_HUMIDITY_MODE_DEHUMIDIFY
    c1 = S30Climate(hass, manager, system, zone1)
    caplog.clear()
    with caplog.at_level(logging.ERROR), patch.object(zone1, "perform_humidify_setpoint") as perform_humidify_setpoint:
        caplog.clear()
        await c1.async_set_humidity(60)
        assert len(caplog.records) == 0
        assert perform_humidify_setpoint.call_count == 1
        call = perform_humidify_setpoint.mock_calls[0]
        desp = call.kwargs["r_desp"]
        assert desp == 60
        assert "r_husp" not in call.kwargs
    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    caplog.clear()
    with caplog.at_level(logging.ERROR), patch.object(zone1, "perform_humidify_setpoint") as perform_humidify_setpoint:
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c1.async_set_humidity(60)
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "Unable to set" in str(ex)
        assert "is disabled" in str(ex)
        assert perform_humidify_setpoint.call_count == 0

    await conf_test_exception_handling(zone, "perform_humidify_setpoint", c, c.async_set_humidity, humidity=60)


@pytest.mark.asyncio
async def test_climate_current_humidity(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert zone.humidityStatus == LENNOX_STATUS_GOOD
    assert c.current_humidity == zone.humidity

    assert zone1.humidityStatus == LENNOX_STATUS_GOOD
    assert c1.current_humidity == zone1.humidity

    # Zoning mode should not change humidity
    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert zone.humidityStatus == LENNOX_STATUS_GOOD
    assert c.current_humidity == zone.humidity

    assert zone1.humidityStatus == LENNOX_STATUS_GOOD
    assert c1.current_humidity == zone1.humidity

    system.zoningMode = LENNOX_ZONING_MODE_ZONED

    for bad_status in LENNOX_BAD_STATUS:
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            zone.humidityStatus = bad_status
            assert c.current_humidity is None
            assert len(caplog.records) == 1
            msg = caplog.messages[0]
            assert bad_status in msg


@pytest.mark.asyncio
async def test_climate_current_temperature_f(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert zone.temperatureStatus == LENNOX_STATUS_GOOD
    assert c.current_temperature == zone.temperature
    assert zone1.temperatureStatus == LENNOX_STATUS_GOOD
    assert c1.current_temperature == zone1.temperature

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL

    assert zone.temperatureStatus == LENNOX_STATUS_GOOD
    assert c.current_temperature == zone.temperature
    assert zone1.temperatureStatus == LENNOX_STATUS_GOOD
    assert c1.current_temperature == zone1.temperature

    system.zoningMode = LENNOX_ZONING_MODE_ZONED

    for bad_status in LENNOX_BAD_STATUS:
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            zone.temperatureStatus = bad_status
            assert c.current_temperature is None
            warnings = [record for record in caplog.records if "has bad data quality" in record.message]
            assert len(warnings) == 1
            msg = warnings[0].message
            assert bad_status in msg


@pytest.mark.asyncio
async def test_climate_current_temperature_c(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = True
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert zone.temperatureStatus == LENNOX_STATUS_GOOD
    assert c.current_temperature == zone.temperatureC
    assert zone1.temperatureStatus == LENNOX_STATUS_GOOD
    assert c1.current_temperature == zone1.temperatureC

    # Should have no affect
    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL

    assert zone.temperatureStatus == LENNOX_STATUS_GOOD
    assert c.current_temperature == zone.temperatureC
    assert zone1.temperatureStatus == LENNOX_STATUS_GOOD
    assert c1.current_temperature == zone1.temperatureC

    system.zoningMode = LENNOX_ZONING_MODE_ZONED

    for bad_status in LENNOX_BAD_STATUS:
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            zone.temperatureStatus = bad_status
            assert c.current_temperature is None
            warnings = [record for record in caplog.records if "has bad data quality" in record.message]
            assert len(warnings) == 1
            msg = warnings[0].message
            assert bad_status in msg


@pytest.mark.asyncio
async def test_climate_native_temperature_properties_f(hass: HomeAssistant, manager_mz: Manager) -> None:
    manager = manager_mz
    manager.is_metric = False
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    system.single_setpoint_mode = False
    zone.systemMode = LENNOX_HVAC_HEAT_COOL

    assert c.native_temperature_unit == UnitOfTemperature.FAHRENHEIT
    assert c.native_current_temperature == zone.temperature
    assert c.native_target_temperature == zone.getTargetTemperatureF()
    assert c.native_target_temperature_high == zone.csp
    assert c.native_target_temperature_low == zone.hsp


@pytest.mark.asyncio
async def test_climate_native_temperature_properties_c(hass: HomeAssistant, manager_mz: Manager) -> None:
    manager = manager_mz
    manager.is_metric = True
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    system.single_setpoint_mode = False
    zone.systemMode = LENNOX_HVAC_HEAT_COOL

    assert c.native_temperature_unit == UnitOfTemperature.CELSIUS
    assert c.native_current_temperature == zone.temperatureC
    assert c.native_target_temperature == zone.getTargetTemperatureC()
    assert c.native_target_temperature_high == zone.cspC
    assert c.native_target_temperature_low == zone.hspC


@pytest.mark.asyncio
async def test_climate_hvac_mode(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)
    zone1: lennox_zone = system.zone_list[1]
    c1 = S30Climate(hass, manager, system, zone1)

    assert c.hvac_mode == HVACMode.HEAT
    assert c1.hvac_mode == HVACMode.COOL

    zone.systemMode = LENNOX_HVAC_HEAT_COOL
    assert c.hvac_mode == HVACMode.HEAT_COOL

    zone.systemMode = LENNOX_HVAC_EMERGENCY_HEAT
    assert c.hvac_mode == HVACMode.HEAT

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c.hvac_mode == HVACMode.HEAT
    assert c1.hvac_mode == HVACMode.COOL


@pytest.mark.asyncio
async def test_climate_target_temperature_step(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = True
    zone: lennox_zone = system.zone_list[0]
    c = S30Climate(hass, manager, system, zone)

    assert c.target_temperature_step == 0.5
    manager.is_metric = False
    assert c.target_temperature_step == 1.0


@pytest.mark.asyncio
async def test_climate_hvac_modes(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = True
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)

    modes = c.hvac_modes
    assert len(modes) == 4
    assert HVACMode.OFF in modes
    assert HVACMode.HEAT in modes
    assert HVACMode.COOL in modes
    assert HVACMode.HEAT_COOL in modes

    zone.coolingOption = False
    modes = c.hvac_modes
    assert len(modes) == 2
    assert HVACMode.OFF in modes
    assert HVACMode.HEAT in modes

    zone.heatingOption = False
    modes = c.hvac_modes
    assert len(modes) == 1
    assert HVACMode.OFF in modes

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    modes = c.hvac_modes
    assert len(modes) == 0


@pytest.mark.asyncio
async def test_climate_set_hvac_mode(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)

    with caplog.at_level(logging.ERROR), patch.object(zone, "setHVACMode") as setHVACMode:
        caplog.clear()
        await c.async_set_hvac_mode(HVACMode.HEAT)
        assert setHVACMode.call_count == 1
        assert setHVACMode.await_args[0][0] == LENNOX_HVAC_HEAT

    with caplog.at_level(logging.ERROR), patch.object(zone, "setHVACMode") as setHVACMode:
        caplog.clear()
        await c.async_set_hvac_mode(HVACMode.COOL)
        assert setHVACMode.call_count == 1
        assert setHVACMode.await_args[0][0] == LENNOX_HVAC_COOL

    with caplog.at_level(logging.ERROR), patch.object(zone, "setHVACMode") as setHVACMode:
        caplog.clear()
        await c.async_set_hvac_mode(HVACMode.HEAT_COOL)
        assert setHVACMode.call_count == 1
        assert setHVACMode.await_args[0][0] == LENNOX_HVAC_HEAT_COOL

    with caplog.at_level(logging.ERROR), patch.object(zone, "setHVACMode") as setHVACMode:
        caplog.clear()
        await c.async_set_hvac_mode(HVACMode.OFF)
        assert setHVACMode.call_count == 1
        assert setHVACMode.await_args[0][0] == LENNOX_HVAC_OFF

    await conf_test_exception_handling(zone, "setHVACMode", c, c.async_set_hvac_mode, hvac_mode=HVACMode.HEAT_COOL)

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    with caplog.at_level(logging.ERROR), patch.object(zone, "setHVACMode") as setHVACMode:
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_hvac_mode(HVACMode.OFF)
        except HomeAssistantError as err:
            ex = err
        assert setHVACMode.call_count == 0
        assert ex is not None
        assert "disabled" in str(ex)


@pytest.mark.asyncio
async def test_climate_hvac_action(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[0]

    c = S30Climate(hass, manager, system, zone)

    zone.systemMode = LENNOX_HVAC_OFF
    zone.tempOperation = LENNOX_TEMP_OPERATION_OFF
    zone.humOperation = LENNOX_HUMID_OPERATION_OFF
    assert c.hvac_action == "off"

    zone.systemMode = LENNOX_HVAC_COOL
    zone.tempOperation = LENNOX_TEMP_OPERATION_OFF
    zone.humOperation = LENNOX_HUMID_OPERATION_OFF
    assert c.hvac_action == HVACAction.IDLE

    zone.systemMode = LENNOX_HVAC_COOL
    zone.tempOperation = LENNOX_TEMP_OPERATION_COOLING
    zone.humOperation = LENNOX_HUMID_OPERATION_OFF
    assert c.hvac_action == LENNOX_TEMP_OPERATION_COOLING

    zone.systemMode = LENNOX_HVAC_COOL
    zone.tempOperation = LENNOX_TEMP_OPERATION_OFF
    zone.humOperation = LENNOX_HUMID_OPERATION_DEHUMID
    assert c.hvac_action == HVACAction.DRYING

    zone.systemMode = LENNOX_HVAC_COOL
    zone.tempOperation = LENNOX_TEMP_OPERATION_OFF
    zone.humOperation = LENNOX_HUMID_OPERATION_WAITING
    assert c.hvac_action == HVACAction.IDLE

    zone.tempOperation = LENNOX_TEMP_OPERATION_OFF
    zone.humOperation = "unexpected_humdity_operation"
    assert c.hvac_action == "unexpected_humdity_operation"

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    zone.tempOperation = LENNOX_TEMP_OPERATION_COOLING
    assert c.hvac_action == HVACAction.COOLING

    zone.systemMode = LENNOX_HVAC_COOL
    zone.tempOperation = LENNOX_HUMID_OPERATION_WAITING
    zone.humOperation = LENNOX_HUMID_OPERATION_OFF
    assert c.hvac_action == HVACAction.IDLE
    assert c.extra_state_attributes["tempOperation"] == LENNOX_HUMID_OPERATION_WAITING


@pytest.mark.asyncio
async def test_climate_preset_modes(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)

    presets = c.preset_modes
    assert PRESET_AWAY in presets
    assert PRESET_CANCEL_HOLD in presets
    assert PRESET_CANCEL_AWAY_MODE in presets
    assert PRESET_NONE in presets
    assert PRESET_SCHEDULE_OVERRIDE in presets
    assert "save energy" in presets
    assert "spring/fall" in presets
    assert "winter" in presets
    assert "summer" in presets
    assert "schedule IQ" in presets
    assert len(presets) == 10

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    presets = c.preset_modes
    assert len(presets) == 0


@pytest.mark.asyncio
async def test_climate_fan_mode(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)
    assert c.fan_mode == "auto"
    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    assert c.fan_mode is None


@pytest.mark.asyncio
async def test_climate_fan_modes(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)
    modes = c.fan_modes
    assert len(modes) == 3
    assert "auto" in modes
    assert "circulate" in modes
    assert "on" in modes

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    modes = c.fan_modes
    assert len(modes) == 0


@pytest.mark.asyncio
async def test_climate_set_fan_mode(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)
    zone.systemMode = LENNOX_HVAC_HEAT

    with caplog.at_level(logging.ERROR), patch.object(zone, "setFanMode") as setFanMode:
        caplog.clear()
        await c.async_set_fan_mode("circulate")
        assert setFanMode.call_count == 1
        assert setFanMode.await_args[0][0] == "circulate"

    await conf_test_exception_handling(zone, "setFanMode", c, c.async_set_fan_mode, fan_mode="auto")

    system.zoningMode = LENNOX_ZONING_MODE_CENTRAL
    with caplog.at_level(logging.ERROR), patch.object(zone, "setFanMode") as setFanMode:
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_fan_mode("circulate")
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "disabled" in str(ex)


@pytest.mark.asyncio
async def test_climate_device_info(hass, manager_mz: Manager):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)
    identifiers = c.device_info["identifiers"]
    for x in identifiers:
        assert x[0] == LENNOX_DOMAIN
        assert x[1] == zone.unique_id


@pytest.mark.asyncio
async def test_climate_set_temperature(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    manager.is_metric = False
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)

    with patch.object(lennox_zone, "is_zone_disabled") as is_zone_disabled, caplog.at_level(logging.ERROR):
        caplog.clear()
        is_zone_disabled.return_value = True
        ex: HomeAssistantError = None
        try:
            await c.async_set_temperature()
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "is disabled" in str(ex)

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_temperature()
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "no temperature" in str(ex)

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_temperature(temperature=70, target_temp_high=71)
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "provide either temperature or temp_high" in str(ex)
        assert "70" in str(ex)
        assert "71" in str(ex)

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_temperature(temperature=70, target_temp_low=68)
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "provide either temperature or temp_high" in str(ex)
        assert "70" in str(ex)
        assert "68" in str(ex)

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_temperature(target_temp_low=68)
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "must provide both temp_high / low" in str(ex)
        assert "68" in str(ex)

    with caplog.at_level(logging.ERROR):
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_temperature(target_temp_high=72)
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "must provide both temp_high / low" in str(ex)
        assert "72" in str(ex)

    system.single_setpoint_mode = True
    with caplog.at_level(logging.ERROR):
        caplog.clear()
        ex: HomeAssistantError = None
        try:
            await c.async_set_temperature(target_temp_high=72, target_temp_low=60)
        except HomeAssistantError as err:
            ex = err
        assert ex is not None
        assert "zone in single setpoint mode must provide [temperature]" in str(ex)

    assert manager.is_metric is False
    assert zone.systemMode == "cool"
    assert system.single_setpoint_mode is True
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(hvac_mode="heat", temperature=72)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 1
            assert async_set_hvac_mode.call_args[0][0] == "heat"
            assert perform_setpoint.call_count == 1
            assert perform_setpoint.call_args_list[0].kwargs["r_sp"] == 72

    zone.systemMode = "cool"
    system.single_setpoint_mode = False
    assert manager.is_metric is False
    assert zone.systemMode == "cool"
    assert system.single_setpoint_mode is False
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(hvac_mode="heat", temperature=72)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 1
            assert async_set_hvac_mode.call_args[0][0] == "heat"
            assert perform_setpoint.call_count == 1
            assert perform_setpoint.call_args_list[0].kwargs["r_hsp"] == 72
    zone.systemMode = "heat"
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(hvac_mode="heat", temperature=73)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_hsp"] == 73
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(temperature=74)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_hsp"] == 74

    zone.systemMode = None
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            ex: HomeAssistantError = None
            try:
                await c.async_set_temperature(temperature=73)
            except HomeAssistantError as err:
                ex = err
            assert ex is not None
            assert "System Mode is [None]" in str(ex)

    zone.systemMode = "cool"
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(temperature=74)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_csp"] == 74

    zone.systemMode = "off"
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            ex: HomeAssistantError = None
            try:
                await c.async_set_temperature(temperature=73)
            except HomeAssistantError as err:
                ex = err
            assert ex is not None
            assert "System Mode is [off]" in str(ex)

    system.single_setpoint_mode = False
    zone.systemMode = "off"
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            ex: HomeAssistantError = None
            try:
                await c.async_set_temperature(temperature=73)
            except HomeAssistantError as err:
                ex = err
            assert ex is not None
            assert "System Mode is [off]" in str(ex)
    system.single_setpoint_mode = False

    zone.systemMode = "cool"
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(target_temp_high=74, target_temp_low=65)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_hsp"] == 65
            assert perform_setpoint.call_args_list[0].kwargs["r_csp"] == 74

    manager.is_metric = True
    zone.systemMode = "cool"
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(target_temp_high=30, target_temp_low=20)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_hspC"] == 20
            assert perform_setpoint.call_args_list[0].kwargs["r_cspC"] == 30

    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(temperature=30)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_cspC"] == 30

    zone.systemMode = "heat"
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(temperature=20)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_hspC"] == 20

    system.single_setpoint_mode = True
    with patch.object(c, "async_set_hvac_mode") as async_set_hvac_mode, patch.object(zone, "perform_setpoint") as perform_setpoint:
        with caplog.at_level(logging.ERROR):
            caplog.clear()
            await c.async_set_temperature(temperature=20)
            assert len(caplog.records) == 0
            assert async_set_hvac_mode.call_count == 0
            assert perform_setpoint.call_args_list[0].kwargs["r_spC"] == 20

    await conf_test_exception_handling(zone, "perform_setpoint", c, c.async_set_temperature, temperature=20)


@pytest.mark.asyncio
async def test_climate_turn_off(hass, manager_mz: Manager, caplog):
    manager = manager_mz
    system: lennox_system = manager.api.system_list[0]
    zone: lennox_zone = system.zone_list[1]
    c = S30Climate(hass, manager, system, zone)

    with patch.object(zone, "setHVACMode") as setHVACMode:
        await c.async_turn_off()
        assert setHVACMode.call_count == 1
        assert setHVACMode.await_args[0][0] == LENNOX_HVAC_OFF
