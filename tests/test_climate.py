# pylint: disable=too-many-lines
# pylint: disable=missing-module-docstring
# pylint: disable=missing-function-docstring
# pylint: disable=invalid-name
# pylint: disable=protected-access
# pylint: disable=line-too-long

from contextlib import contextmanager
import logging
from unittest.mock import DEFAULT, MagicMock, call, patch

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
    S30Exception,
    lennox_system,
    lennox_zone,
)
import pytest
from syrupy.assertion import SnapshotAssertion

from homeassistant.components.climate import (
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_FAN_MODE,
    SERVICE_SET_HUMIDITY,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_PRESET_MODE,
    ClimateEntityFeature,
)
from homeassistant.components.climate.const import (
    ATTR_FAN_MODE,
    ATTR_FAN_MODES,
    ATTR_HUMIDITY,
    ATTR_HVAC_MODE,
    ATTR_MAX_TEMP,
    ATTR_MIN_TEMP,
    ATTR_PRESET_MODE,
    ATTR_PRESET_MODES,
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    PRESET_AWAY,
    PRESET_NONE,
    HVACAction,
    HVACMode,
)
from homeassistant.const import ATTR_TEMPERATURE, Platform, TargetKey
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceNotSupported
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event, async_track_state_report_event
from homeassistant.util.unit_system import METRIC_SYSTEM, US_CUSTOMARY_SYSTEM, UnitSystem

from tests.conftest import LennoxMessageSender, conf_test_exception_handling, lennox_messages_with_files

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
@pytest.mark.parametrize(
    ("unit_system", "zone_0_target", "zone_1_target"),
    [(METRIC_SYSTEM, 22, 15), (US_CUSTOMARY_SYSTEM, 72, 59)],
    ids=["metric", "imperial"],
)
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_target_temperature(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    unit_system: UnitSystem,
    zone_0_target: float,
    zone_1_target: float,
) -> None:
    """The target temperature is the cool setpoint in each zone, and zone 1 has none in central zoning mode."""
    zone_0_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    zone_1_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    assert zone_0_entity_id is not None
    assert zone_1_entity_id is not None

    # Cool mode targets the cool setpoint (csp / cspC) and heat mode the heat setpoint (hsp / hspC) in the zone status messages.
    await send_lennox_message(
        {
            "zones": [
                {"id": 0, "status": {"period": {"systemMode": LENNOX_HVAC_COOL}}},
                {"id": 1, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT}}},
            ]
        }
    )
    assert hass.states.get(zone_0_entity_id).attributes[ATTR_TEMPERATURE] == zone_0_target
    assert hass.states.get(zone_1_entity_id).attributes[ATTR_TEMPERATURE] == zone_1_target

    await send_lennox_message({"system": {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}})
    assert hass.states.get(zone_0_entity_id).attributes[ATTR_TEMPERATURE] == zone_0_target
    assert ATTR_TEMPERATURE not in hass.states.get(zone_1_entity_id).attributes


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("target_attr", "unit_system", "zone_0_target", "zone_1_target"),
    [
        (ATTR_TARGET_TEMP_HIGH, METRIC_SYSTEM, 22, 22),
        (ATTR_TARGET_TEMP_HIGH, US_CUSTOMARY_SYSTEM, 72, 72),
        (ATTR_TARGET_TEMP_LOW, METRIC_SYSTEM, 18, 15),
        (ATTR_TARGET_TEMP_LOW, US_CUSTOMARY_SYSTEM, 64, 59),
    ],
    ids=["high-metric", "high-imperial", "low-metric", "low-imperial"],
)
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_target_temperature_range(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    target_attr: str,
    unit_system: UnitSystem,
    zone_0_target: float,
    zone_1_target: float,
) -> None:
    """The high and low target temperatures are the zone setpoints in heat and cool mode, and zone 1 has none in central zoning mode."""
    zone_0_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    zone_1_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    assert zone_0_entity_id is not None
    assert zone_1_entity_id is not None

    await send_lennox_message(
        {
            "zones": [
                {"id": 0, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT_COOL}}},
                {"id": 1, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT_COOL}}},
            ]
        }
    )
    assert hass.states.get(zone_0_entity_id).attributes[target_attr] == zone_0_target
    assert hass.states.get(zone_1_entity_id).attributes[target_attr] == zone_1_target

    await send_lennox_message({"system": {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}})
    assert hass.states.get(zone_0_entity_id).attributes[target_attr] == zone_0_target


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("unit_system", "expected_target"),
    [(METRIC_SYSTEM, 22.5), (US_CUSTOMARY_SYSTEM, 73)],
    ids=["metric", "imperial"],
)
@pytest.mark.parametrize("single_setpoint_mode", [True])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_single_setpoint_target_temperature(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    unit_system: UnitSystem,
    expected_target: float,
) -> None:
    """In single setpoint mode the zones expose one target temperature and no high or low targets, even in heat and cool mode."""
    zone_0_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    zone_1_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    assert zone_0_entity_id is not None
    assert zone_1_entity_id is not None

    await send_lennox_message(
        {
            "zones": [
                {"id": 0, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT_COOL}}},
                {"id": 1, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT_COOL}}},
            ]
        }
    )
    for entity_id in (zone_0_entity_id, zone_1_entity_id):
        attributes = hass.states.get(entity_id).attributes
        assert attributes[ATTR_TEMPERATURE] == expected_target
        assert ATTR_TARGET_TEMP_HIGH not in attributes
        assert ATTR_TARGET_TEMP_LOW not in attributes


@pytest.mark.asyncio
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    "message",
    [
        pytest.param({"occupancy": {"manualAway": True}}, id="manualAwayMode"),
        pytest.param({"occupancy": {"smartAway": {"config": {"enabled": True}}}}, id="sa_enabled"),
        pytest.param({"occupancy": {"smartAway": {"config": {"reset": True}}}}, id="sa_reset"),
        pytest.param({"occupancy": {"smartAway": {"config": {"cancel": True}}}}, id="sa_cancel"),
        pytest.param({"occupancy": {"smartAway": {"status": {"state": "Cancelled"}}}}, id="sa_state"),
        pytest.param({"occupancy": {"smartAway": {"status": {"setpointState": "a setpoint state"}}}}, id="sa_setpointState"),
        pytest.param({"system": {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}}, id="zoningMode"),
        pytest.param({"zones": [{"id": 0, "status": {"period": {"systemMode": LENNOX_HVAC_OFF}}}]}, id="zone"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_updates_on_subscribed_message(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    message: dict,
) -> None:
    """Each system or zone value the climate entity subscribes to causes the zone 0 entity to write its state."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    writes: list[str] = []

    @callback
    def _record_write(_event: Event) -> None:
        writes.append(entity_id)

    unsubscribers = [
        async_track_state_change_event(hass, entity_id, _record_write),
        async_track_state_report_event(hass, entity_id, _record_write),
    ]
    await send_lennox_message(message)
    for unsubscribe in unsubscribers:
        unsubscribe()
    assert writes


@pytest.mark.asyncio
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_preset_mode(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, send_lennox_message: LennoxMessageSender
) -> None:
    """The preset mode follows manual away, smart away, the zone schedule, the schedule override, and zoning."""
    zone_0_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    zone_1_entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)

    def preset_mode(entity_id: str) -> str | None:
        return hass.states.get(entity_id).attributes.get(ATTR_PRESET_MODE)

    # Zone 0 starts in manual mode.
    assert preset_mode(zone_0_entity_id) == PRESET_NONE
    await send_lennox_message({"occupancy": {"manualAway": True}})
    assert preset_mode(zone_0_entity_id) == PRESET_AWAY
    await send_lennox_message({"occupancy": {"manualAway": False}})
    assert preset_mode(zone_0_entity_id) == PRESET_NONE
    await send_lennox_message({"occupancy": {"smartAway": {"config": {"enabled": True}}}})
    assert preset_mode(zone_0_entity_id) == PRESET_NONE
    await send_lennox_message({"occupancy": {"smartAway": {"status": {"setpointState": LENNOX_SA_SETPOINT_STATE_AWAY}}}})
    assert preset_mode(zone_0_entity_id) == PRESET_AWAY
    await send_lennox_message({"occupancy": {"smartAway": {"status": {"setpointState": LENNOX_SA_SETPOINT_STATE_HOME}}}})
    assert preset_mode(zone_0_entity_id) == PRESET_NONE

    await send_lennox_message({"schedules": [{"id": 2, "schedule": {"name": "winter"}}]})
    await send_lennox_message({"zones": [{"id": 0, "config": {"scheduleId": 2}}]})
    assert preset_mode(zone_0_entity_id) == "winter"
    await send_lennox_message({"zones": [{"id": 0, "config": {"scheduleHold": {"scheduleId": 32, "enabled": True}}}]})
    assert preset_mode(zone_0_entity_id) == PRESET_SCHEDULE_OVERRIDE

    # Central zoning disables zone 1, so it has no preset while zone 0 keeps its override.
    await send_lennox_message({"zones": [{"id": 1, "config": {"scheduleId": 2}}]})
    assert preset_mode(zone_1_entity_id) == "winter"
    await send_lennox_message({"system": {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}})
    assert preset_mode(zone_0_entity_id) == PRESET_SCHEDULE_OVERRIDE
    assert ATTR_PRESET_MODE not in hass.states.get(zone_1_entity_id).attributes

    # A schedule that does not exist, or no schedule at all, reports none.
    await send_lennox_message({"zones": [{"id": 0, "config": {"scheduleHold": {"scheduleId": 32, "enabled": False}}}]})
    assert preset_mode(zone_0_entity_id) == "winter"
    await send_lennox_message({"zones": [{"id": 0, "config": {"scheduleId": 5}}]})
    assert preset_mode(zone_0_entity_id) == PRESET_NONE
    await send_lennox_message({"zones": [{"id": 0, "config": {"scheduleId": None}}]})
    assert preset_mode(zone_0_entity_id) == PRESET_NONE


MANUAL_AWAY_ON = {"occupancy": {"manualAway": True}}
MANUAL_AWAY_OFF = {"occupancy": {"manualAway": False}}
SMART_AWAY_ON = {"occupancy": {"smartAway": {"config": {"enabled": True}, "status": {"setpointState": LENNOX_SA_SETPOINT_STATE_AWAY}}}}
SMART_AWAY_OFF = {"occupancy": {"smartAway": {"config": {"enabled": False}, "status": {"state": LENNOX_SA_STATE_DISABLED}}}}
CENTRAL_MODE = {"system": {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}}
WINTER_SCHEDULE = {"schedules": [{"id": 2, "schedule": {"name": "winter"}}]}


@contextmanager
def _record_preset_commands():
    """Replace the away, schedule, and hold commands with mocks that record calls in order."""
    recorder = MagicMock()
    with (
        patch.multiple(lennox_system, set_manual_away_mode=DEFAULT, cancel_smart_away=DEFAULT) as system_mocks,
        patch.multiple(lennox_zone, setSchedule=DEFAULT, setScheduleHold=DEFAULT, setManualMode=DEFAULT) as zone_mocks,
    ):
        for name, mock in {**system_mocks, **zone_mocks}.items():
            recorder.attach_mock(mock, name)
        yield recorder


async def _set_preset(hass: HomeAssistant, entity_id: str, preset: str) -> None:
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_PRESET_MODE,
        {TargetKey.ENTITY_ID: entity_id, ATTR_PRESET_MODE: preset},
        blocking=True,
    )


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("setup", "preset", "expected_calls"),
    [
        pytest.param(
            [MANUAL_AWAY_ON, SMART_AWAY_OFF], PRESET_CANCEL_AWAY_MODE, [call.set_manual_away_mode(False)], id="cancel_manual_away"
        ),
        pytest.param(
            [MANUAL_AWAY_ON, SMART_AWAY_ON],
            PRESET_CANCEL_AWAY_MODE,
            [call.set_manual_away_mode(False), call.cancel_smart_away()],
            id="cancel_manual_and_smart_away",
        ),
        pytest.param([MANUAL_AWAY_OFF, SMART_AWAY_ON], PRESET_CANCEL_AWAY_MODE, [call.cancel_smart_away()], id="cancel_smart_away"),
        pytest.param([MANUAL_AWAY_OFF, SMART_AWAY_OFF], PRESET_AWAY, [call.set_manual_away_mode(True)], id="away"),
        pytest.param(
            [MANUAL_AWAY_ON, SMART_AWAY_OFF],
            "winter",
            [call.set_manual_away_mode(False), call.setSchedule("winter")],
            id="schedule_clears_manual_away",
        ),
        pytest.param(
            [MANUAL_AWAY_OFF, SMART_AWAY_ON],
            "winter",
            [call.cancel_smart_away(), call.setSchedule("winter")],
            id="schedule_clears_smart_away",
        ),
        pytest.param([MANUAL_AWAY_OFF, SMART_AWAY_OFF], PRESET_CANCEL_HOLD, [call.setScheduleHold(False)], id="cancel_hold"),
        pytest.param([MANUAL_AWAY_OFF, SMART_AWAY_OFF, CENTRAL_MODE], PRESET_NONE, [call.setManualMode()], id="none"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_preset_mode(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    setup: list[dict],
    preset: str,
    expected_calls: list,
) -> None:
    """Setting a preset clears any conflicting away mode, then sends the matching command to the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    await send_lennox_message(WINTER_SCHEDULE)
    for message in setup:
        await send_lennox_message(message)

    with _record_preset_commands() as recorder:
        await _set_preset(hass, entity_id, preset)

    assert recorder.mock_calls == expected_calls


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_cancel_away_mode_when_not_away(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Cancelling away mode when the system is not away logs a warning and sends nothing."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    await send_lennox_message(MANUAL_AWAY_OFF)
    await send_lennox_message(SMART_AWAY_OFF)

    with caplog.at_level(logging.WARNING), _record_preset_commands() as recorder:
        await _set_preset(hass, entity_id, PRESET_CANCEL_AWAY_MODE)

    assert recorder.mock_calls == []
    assert "Ignoring request to cancel away mode because system is not in away mode" in caplog.text


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("entity_unique_id", "setup", "preset", "expected_message"),
    [
        pytest.param(ZONE_0_CLIMATE, [], PRESET_SCHEDULE_OVERRIDE, PRESET_SCHEDULE_OVERRIDE, id="schedule_override"),
        pytest.param(ZONE_0_CLIMATE, [], "invalid_preset", "invalid_preset", id="unknown_preset"),
        pytest.param(ZONE_1_CLIMATE, [CENTRAL_MODE], "winter", "does not support action", id="zone_disabled"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_preset_mode_rejected(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    entity_unique_id: str,
    setup: list[dict],
    preset: str,
    expected_message: str,
) -> None:
    """Presets that cannot be set are rejected and nothing is sent to the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    await send_lennox_message(WINTER_SCHEDULE)
    for message in setup:
        await send_lennox_message(message)

    with _record_preset_commands() as recorder, pytest.raises(HomeAssistantError) as excinfo:
        await _set_preset(hass, entity_id, preset)

    assert recorder.mock_calls == []
    assert expected_message in str(excinfo.value)


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_preset_mode_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending a preset are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    await send_lennox_message(CENTRAL_MODE)

    with patch.object(lennox_zone, "setManualMode", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await _set_preset(hass, entity_id, PRESET_NONE)

    assert expected_message in str(excinfo.value)


ZONE_EXTRA_STATE_ATTRIBUTES = (
    "allergenDefender",
    "damper",
    "demand",
    "fan",
    "humidityMode",
    "humOperation",
    "tempOperation",
    "ventilation",
    "heatCoast",
    "defrost",
    "balancePoint",
    "aux",
    "coolCoast",
    "ssr",
    "zoneEnabled",
    "zoningMode",
)
ZONE_0_FAN_ON = {"zones": [{"id": 0, "status": {"fan": True}}]}


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("entity_unique_id", "setup"),
    [
        pytest.param(ZONE_0_CLIMATE, [], id="zone_0"),
        pytest.param(ZONE_0_CLIMATE, [ZONE_0_FAN_ON], id="zone_0_fan_on"),
        pytest.param(ZONE_1_CLIMATE, [], id="zone_1"),
        pytest.param(ZONE_0_CLIMATE, [CENTRAL_MODE], id="central_mode"),
        pytest.param(ZONE_1_CLIMATE, [CENTRAL_MODE], id="central_mode_zone_disabled"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_extra_state_attributes(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    snapshot: SnapshotAssertion,
    entity_unique_id: str,
    setup: list[dict],
) -> None:
    """The zone attributes reported in the state match the S30 zone and system state."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    for message in setup:
        await send_lennox_message(message)

    state = hass.states.get(entity_id)
    assert {key: state.attributes.get(key) for key in ZONE_EXTRA_STATE_ATTRIBUTES} == snapshot


SUPPORTED_FEATURES_BASE = ClimateEntityFeature.TURN_OFF | ClimateEntityFeature.PRESET_MODE | ClimateEntityFeature.FAN_MODE


def _zone_humidity_options(zone_id: int, humidify: bool, dehumidify: bool) -> dict:
    return {"zones": [{"id": zone_id, "config": {"humidificationOption": humidify, "dehumidificationOption": dehumidify}}]}


def _zone_humidity_mode(mode: str, zone_id: int = 0) -> dict:
    return {"zones": [{"id": zone_id, "status": {"period": {"humidityMode": mode}}}]}


HUMIDITY_OPTIONS_OFF = _zone_humidity_options(0, humidify=False, dehumidify=False)
HEAT_COOL_SYSTEM_MODE = {"zones": [{"id": 0, "status": {"period": {"systemMode": LENNOX_HVAC_HEAT_COOL}}}]}


@pytest.mark.parametrize(
    ("entity_unique_id", "single_setpoint_mode", "setup", "expected_features"),
    [
        pytest.param(
            ZONE_0_CLIMATE,
            True,
            [HUMIDITY_OPTIONS_OFF],
            SUPPORTED_FEATURES_BASE | ClimateEntityFeature.TARGET_TEMPERATURE,
            id="single_setpoint",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            False,
            [HUMIDITY_OPTIONS_OFF, HEAT_COOL_SYSTEM_MODE],
            SUPPORTED_FEATURES_BASE | ClimateEntityFeature.TARGET_TEMPERATURE_RANGE,
            id="heat_cool_range",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            True,
            [_zone_humidity_options(0, humidify=False, dehumidify=True), _zone_humidity_mode(LENNOX_HUMIDITY_MODE_DEHUMIDIFY)],
            SUPPORTED_FEATURES_BASE | ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TARGET_HUMIDITY,
            id="dehumidify_option_on",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            True,
            [HUMIDITY_OPTIONS_OFF, _zone_humidity_mode(LENNOX_HUMIDITY_MODE_HUMIDIFY)],
            SUPPORTED_FEATURES_BASE | ClimateEntityFeature.TARGET_TEMPERATURE,
            id="humidify_mode_option_off",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            True,
            [_zone_humidity_options(0, humidify=True, dehumidify=False), _zone_humidity_mode(LENNOX_HUMIDITY_MODE_HUMIDIFY)],
            SUPPORTED_FEATURES_BASE | ClimateEntityFeature.TARGET_TEMPERATURE | ClimateEntityFeature.TARGET_HUMIDITY,
            id="humidify_option_on",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            True,
            [_zone_humidity_options(0, humidify=False, dehumidify=True), _zone_humidity_mode(LENNOX_HUMIDITY_MODE_OFF)],
            SUPPORTED_FEATURES_BASE | ClimateEntityFeature.TARGET_TEMPERATURE,
            id="humidity_mode_off",
        ),
        pytest.param(
            ZONE_1_CLIMATE,
            True,
            [_zone_humidity_options(1, humidify=False, dehumidify=False)],
            SUPPORTED_FEATURES_BASE | ClimateEntityFeature.TARGET_TEMPERATURE,
            id="zone_1_zoned",
        ),
        pytest.param(
            ZONE_1_CLIMATE,
            True,
            [CENTRAL_MODE],
            ClimateEntityFeature(0),
            id="zone_1_central_disabled",
        ),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_supported_features(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    entity_unique_id: str,
    single_setpoint_mode: bool,
    expected_features: ClimateEntityFeature,
    setup: list[dict],
) -> None:
    """The supported features follow the setpoint mode, humidity options and zone state."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    for message in setup:
        await send_lennox_message(message)

    state = hass.states.get(entity_id)
    assert state.attributes["supported_features"] == expected_features


HUMIDITY_LIMITS = {"maxHumSp": 50, "minHumSp": 20, "maxDehumSp": 60, "minDehumSp": 35}
HUMIDITY_SETPOINTS = {"desp": 45, "husp": 30}


def _zone_humidity_messages(zone_id: int, mode: str) -> list[dict]:
    return [
        {"zones": [{"id": zone_id, "config": HUMIDITY_LIMITS}]},
        {"zones": [{"id": zone_id, "status": {"period": {"humidityMode": mode, **HUMIDITY_SETPOINTS}}}]},
    ]


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("entity_unique_id", "setup", "expected"),
    [
        pytest.param(
            ZONE_0_CLIMATE,
            _zone_humidity_messages(0, LENNOX_HUMIDITY_MODE_OFF),
            {"humidity": None, "min_humidity": None, "max_humidity": None},
            id="zone_0_humidity_off",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            _zone_humidity_messages(0, LENNOX_HUMIDITY_MODE_DEHUMIDIFY),
            {"humidity": 45, "min_humidity": 35, "max_humidity": 60},
            id="zone_0_dehumidify",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            _zone_humidity_messages(0, LENNOX_HUMIDITY_MODE_HUMIDIFY),
            {"humidity": 30, "min_humidity": 20, "max_humidity": 50},
            id="zone_0_humidify",
        ),
        pytest.param(
            ZONE_1_CLIMATE,
            _zone_humidity_messages(1, LENNOX_HUMIDITY_MODE_DEHUMIDIFY),
            {"humidity": 45, "min_humidity": 35, "max_humidity": 60},
            id="zone_1_dehumidify",
        ),
        pytest.param(
            ZONE_1_CLIMATE,
            [CENTRAL_MODE, *_zone_humidity_messages(1, LENNOX_HUMIDITY_MODE_DEHUMIDIFY)],
            {"humidity": None, "min_humidity": None, "max_humidity": None},
            id="zone_1_central_disabled",
        ),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_humidity_attributes(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    entity_unique_id: str,
    setup: list[dict],
    expected: dict,
) -> None:
    """The humidity attributes follow the zone humidity mode and are unavailable when the zone is disabled."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    for message in setup:
        await send_lennox_message(message)

    state = hass.states.get(entity_id)
    assert {key: state.attributes.get(key) for key in expected} == expected


async def _set_humidity(hass: HomeAssistant, entity_id: str, humidity: int) -> None:
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_HUMIDITY,
        {TargetKey.ENTITY_ID: entity_id, ATTR_HUMIDITY: humidity},
        blocking=True,
    )


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("entity_unique_id", "setup", "expected_kwargs"),
    [
        pytest.param(
            ZONE_0_CLIMATE,
            _zone_humidity_messages(0, LENNOX_HUMIDITY_MODE_DEHUMIDIFY),
            {"r_desp": 40},
            id="zone_0_dehumidify",
        ),
        pytest.param(
            ZONE_0_CLIMATE,
            _zone_humidity_messages(0, LENNOX_HUMIDITY_MODE_HUMIDIFY),
            {"r_husp": 40},
            id="zone_0_humidify",
        ),
        pytest.param(
            ZONE_1_CLIMATE,
            _zone_humidity_messages(1, LENNOX_HUMIDITY_MODE_DEHUMIDIFY),
            {"r_desp": 40},
            id="zone_1_dehumidify",
        ),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_humidity(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    entity_unique_id: str,
    setup: list[dict],
    expected_kwargs: dict,
) -> None:
    """Setting humidity sends the setpoint for the active humidity mode to the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    for message in setup:
        await send_lennox_message(message)

    with patch.object(lennox_zone, "perform_humidify_setpoint") as perform_humidify_setpoint:
        await _set_humidity(hass, entity_id, 40)

    perform_humidify_setpoint.assert_called_once_with(**expected_kwargs)


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("entity_unique_id", "setup"),
    [
        pytest.param(ZONE_0_CLIMATE, _zone_humidity_messages(0, LENNOX_HUMIDITY_MODE_OFF), id="humidity_off"),
        pytest.param(
            ZONE_1_CLIMATE,
            [CENTRAL_MODE, *_zone_humidity_messages(1, LENNOX_HUMIDITY_MODE_DEHUMIDIFY)],
            id="zone_disabled_central",
        ),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_humidity_not_supported(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    entity_unique_id: str,
    setup: list[dict],
) -> None:
    """When humidity is off or the zone is disabled the entity has no humidity feature, so the service is rejected."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    for message in setup:
        await send_lennox_message(message)

    with patch.object(lennox_zone, "perform_humidify_setpoint") as perform_humidify_setpoint, pytest.raises(ServiceNotSupported):
        await _set_humidity(hass, entity_id, 40)

    perform_humidify_setpoint.assert_not_called()


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_humidity_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending a humidity setpoint are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    for message in _zone_humidity_messages(0, LENNOX_HUMIDITY_MODE_DEHUMIDIFY):
        await send_lennox_message(message)

    with patch.object(lennox_zone, "perform_humidify_setpoint", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await _set_humidity(hass, entity_id, 60)

    assert expected_message in str(excinfo.value)


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("entity_unique_id", "zoning_messages"),
    [
        pytest.param(ZONE_0_CLIMATE, [], id="zone_0_zoned"),
        pytest.param(ZONE_0_CLIMATE, [CENTRAL_MODE], id="zone_0_central"),
        pytest.param(ZONE_1_CLIMATE, [], id="zone_1_zoned"),
        pytest.param(ZONE_1_CLIMATE, [CENTRAL_MODE], id="zone_1_central"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_current_humidity(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    entity_unique_id: str,
    zoning_messages: list[dict],
) -> None:
    """The current humidity is reported from the zone status, regardless of zoning mode."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    zone_id = 0 if entity_unique_id == ZONE_0_CLIMATE else 1
    await send_lennox_message({"zones": [{"id": zone_id, "status": {"humidity": 45, "humidityStatus": LENNOX_STATUS_GOOD}}]})
    for message in zoning_messages:
        await send_lennox_message(message)

    assert hass.states.get(entity_id).attributes.get("current_humidity") == 45


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize("bad_status", sorted(LENNOX_BAD_STATUS))
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_current_humidity_bad_status(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
    bad_status: str,
) -> None:
    """A bad humidity status hides the current humidity and logs a warning."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    await send_lennox_message({"zones": [{"id": 0, "status": {"humidity": 45, "humidityStatus": LENNOX_STATUS_GOOD}}]})

    with caplog.at_level(logging.WARNING):
        await send_lennox_message({"zones": [{"id": 0, "status": {"humidityStatus": bad_status}}]})

    assert hass.states.get(entity_id).attributes.get("current_humidity") is None
    assert f"humidityStatus [{bad_status}]" in caplog.text


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize("unit_system", [METRIC_SYSTEM, US_CUSTOMARY_SYSTEM], ids=["metric", "imperial"])
@pytest.mark.parametrize(
    ("entity_unique_id", "zoning_messages"),
    [
        pytest.param(ZONE_0_CLIMATE, [], id="zone_0_zoned"),
        pytest.param(ZONE_0_CLIMATE, [CENTRAL_MODE], id="zone_0_central"),
        pytest.param(ZONE_1_CLIMATE, [], id="zone_1_zoned"),
        pytest.param(ZONE_1_CLIMATE, [CENTRAL_MODE], id="zone_1_central"),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_current_temperature(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    unit_system: UnitSystem,
    entity_unique_id: str,
    zoning_messages: list[dict],
) -> None:
    """The current temperature is reported in the unit system, regardless of zoning mode."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, entity_unique_id)
    zone_id = 0 if entity_unique_id == ZONE_0_CLIMATE else 1
    temperature = 70 if unit_system is US_CUSTOMARY_SYSTEM else 21
    await send_lennox_message(
        {"zones": [{"id": zone_id, "status": {"temperature": 70, "temperatureC": 21, "temperatureStatus": LENNOX_STATUS_GOOD}}]}
    )
    for message in zoning_messages:
        await send_lennox_message(message)

    assert hass.states.get(entity_id).attributes.get("current_temperature") == temperature


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize("unit_system", [METRIC_SYSTEM, US_CUSTOMARY_SYSTEM], ids=["metric", "imperial"])
@pytest.mark.parametrize("bad_status", sorted(LENNOX_BAD_STATUS))
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_current_temperature_bad_status(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    caplog: pytest.LogCaptureFixture,
    unit_system: UnitSystem,
    bad_status: str,
) -> None:
    """A bad temperature status hides the current temperature and logs a warning."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    await send_lennox_message(
        {"zones": [{"id": 0, "status": {"temperature": 70, "temperatureC": 21, "temperatureStatus": LENNOX_STATUS_GOOD}}]}
    )

    with caplog.at_level(logging.WARNING):
        await send_lennox_message({"zones": [{"id": 0, "status": {"temperatureStatus": bad_status}}]})

    assert hass.states.get(entity_id).attributes.get("current_temperature") is None
    assert f"temperatureStatus [{bad_status}]" in caplog.text


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("zone_unique_id", "system_mode", "central_zoning", "expected_state"),
    [
        (ZONE_0_CLIMATE, LENNOX_HVAC_HEAT_COOL, False, HVACMode.HEAT_COOL),
        (ZONE_0_CLIMATE, LENNOX_HVAC_EMERGENCY_HEAT, False, HVACMode.HEAT),
        (ZONE_0_CLIMATE, LENNOX_HVAC_COOL, False, HVACMode.COOL),
        (ZONE_0_CLIMATE, LENNOX_HVAC_EMERGENCY_HEAT, True, HVACMode.HEAT),
        # A zone disabled by central zoning keeps reporting its system mode.
        (ZONE_1_CLIMATE, LENNOX_HVAC_COOL, True, HVACMode.COOL),
    ],
    ids=["zone0_heat_cool", "zone0_emergency_heat", "zone0_cool", "zone0_central", "zone1_central_disabled"],
)
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_hvac_mode(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    zone_unique_id: str,
    system_mode: str,
    central_zoning: bool,
    expected_state: HVACMode,
) -> None:
    """The hvac mode is the zone system mode, with emergency heat reported as heat and heat cool as heat_cool."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, zone_unique_id)
    assert entity_id is not None

    zone_id = 0 if zone_unique_id == ZONE_0_CLIMATE else 1
    messages = {"zones": [{"id": zone_id, "status": {"period": {"systemMode": system_mode}}}]}
    if central_zoning:
        messages["system"] = {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}
    await send_lennox_message(messages)

    assert hass.states.get(entity_id).state == expected_state


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("cooling_option", "heating_option", "central_zoning", "expected_modes"),
    [
        (True, True, False, ["off", "heat", "cool", "heat_cool"]),
        (False, True, False, ["off", "heat"]),
        (True, False, False, ["off", "cool"]),
        (False, False, False, ["off"]),
        # A zone disabled by central zoning offers no hvac modes.
        (True, True, True, []),
    ],
    ids=["heat_and_cool", "heat_only", "cool_only", "neither", "central_zoning_disabled"],
)
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_hvac_modes(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    cooling_option: bool,
    heating_option: bool,
    central_zoning: bool,
    expected_modes: list[str],
) -> None:
    """The hvac modes depend on the zone's heating and cooling options, and a disabled zone offers none."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    assert entity_id is not None

    messages = {"zones": [{"id": 1, "config": {"coolingOption": cooling_option, "heatingOption": heating_option}}]}
    if central_zoning:
        messages["system"] = {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}
    await send_lennox_message(messages)

    assert sorted(hass.states.get(entity_id).attributes["hvac_modes"]) == sorted(expected_modes)


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("hvac_mode", "expected_lennox_mode"),
    [
        (HVACMode.HEAT, LENNOX_HVAC_HEAT),
        (HVACMode.COOL, LENNOX_HVAC_COOL),
        (HVACMode.HEAT_COOL, LENNOX_HVAC_HEAT_COOL),
        (HVACMode.OFF, LENNOX_HVAC_OFF),
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_hvac_mode(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    hvac_mode: HVACMode,
    expected_lennox_mode: str,
) -> None:
    """Setting an hvac mode sends the matching system mode to the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)

    with patch.object(lennox_zone, "setHVACMode") as set_hvac_mode:
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_HVAC_MODE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_HVAC_MODE: hvac_mode},
            blocking=True,
        )

    set_hvac_mode.assert_awaited_once_with(expected_lennox_mode)


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_hvac_mode_zone_disabled(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """A zone disabled by central zoning cannot be set, so nothing is sent to the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    await send_lennox_message(CENTRAL_MODE)

    with patch.object(lennox_zone, "setHVACMode") as set_hvac_mode, pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_HVAC_MODE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_HVAC_MODE: HVACMode.OFF},
            blocking=True,
        )

    set_hvac_mode.assert_not_called()


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_hvac_mode_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending an hvac mode are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)

    with patch.object(lennox_zone, "setHVACMode", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(
            CLIMATE_DOMAIN,
            SERVICE_SET_HVAC_MODE,
            {TargetKey.ENTITY_ID: entity_id, ATTR_HVAC_MODE: HVACMode.COOL},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("central_zoning", "system_mode", "temp_operation", "hum_operation", "expected_action"),
    [
        (False, LENNOX_HVAC_OFF, LENNOX_TEMP_OPERATION_OFF, LENNOX_HUMID_OPERATION_OFF, HVACAction.OFF),
        (False, LENNOX_HVAC_COOL, LENNOX_TEMP_OPERATION_OFF, LENNOX_HUMID_OPERATION_OFF, HVACAction.IDLE),
        (False, LENNOX_HVAC_COOL, LENNOX_TEMP_OPERATION_COOLING, LENNOX_HUMID_OPERATION_OFF, HVACAction.COOLING),
        (False, LENNOX_HVAC_COOL, LENNOX_TEMP_OPERATION_OFF, LENNOX_HUMID_OPERATION_DEHUMID, HVACAction.DRYING),
        (False, LENNOX_HVAC_COOL, LENNOX_TEMP_OPERATION_OFF, LENNOX_HUMID_OPERATION_WAITING, HVACAction.IDLE),
        (False, LENNOX_HVAC_COOL, LENNOX_TEMP_OPERATION_OFF, "unexpected_humdity_operation", "unexpected_humdity_operation"),
        (True, LENNOX_HVAC_COOL, LENNOX_TEMP_OPERATION_COOLING, LENNOX_HUMID_OPERATION_OFF, HVACAction.COOLING),
        # A temperature operation that is not a known action is reported as idle.
        (True, LENNOX_HVAC_COOL, LENNOX_HUMID_OPERATION_WAITING, LENNOX_HUMID_OPERATION_OFF, HVACAction.IDLE),
    ],
    ids=[
        "off",
        "cool_idle",
        "cooling",
        "drying",
        "humidity_waiting",
        "unexpected_humidity_operation",
        "central_cooling",
        "unknown_temperature_operation",
    ],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_hvac_action(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    central_zoning: bool,
    system_mode: str,
    temp_operation: str,
    hum_operation: str,
    expected_action: str,
) -> None:
    """The hvac action combines the zone's temperature and humidity operations, and reports unknown temperature operations as idle."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_0_CLIMATE)
    messages = {
        "zones": [
            {
                "id": 0,
                "status": {"period": {"systemMode": system_mode}, "tempOperation": temp_operation, "humOperation": hum_operation},
            }
        ]
    }
    if central_zoning:
        messages["system"] = {"status": {"zoningMode": LENNOX_ZONING_MODE_CENTRAL}}
    await send_lennox_message(messages)

    state = hass.states.get(entity_id)
    assert state.attributes.get("hvac_action") == expected_action
    assert state.attributes.get("tempOperation") == temp_operation


@pytest.mark.asyncio
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_preset_modes_central_zoning(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, send_lennox_message: LennoxMessageSender
) -> None:
    """Zones offer presets when zoning is enabled, and none while the system is in central zoning."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    assert hass.states.get(entity_id).attributes.get(ATTR_PRESET_MODES)

    await send_lennox_message(CENTRAL_MODE)
    assert not hass.states.get(entity_id).attributes.get(ATTR_PRESET_MODES)


@pytest.mark.asyncio
@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_fan_mode_central_zoning(
    hass: HomeAssistant, entity_registry: er.EntityRegistry, send_lennox_message: LennoxMessageSender
) -> None:
    """A zone offers and reports fan modes while zoning is enabled, and none in central zoning."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    attributes = hass.states.get(entity_id).attributes
    assert attributes.get(ATTR_FAN_MODE) == "auto"
    assert sorted(attributes.get(ATTR_FAN_MODES)) == ["auto", "circulate", "on"]

    await send_lennox_message(CENTRAL_MODE)
    attributes = hass.states.get(entity_id).attributes
    assert attributes.get(ATTR_FAN_MODE) is None
    assert attributes.get(ATTR_FAN_MODES, []) == []


async def _set_fan_mode(hass: HomeAssistant, entity_id: str, fan_mode: str) -> None:
    await hass.services.async_call(
        CLIMATE_DOMAIN,
        SERVICE_SET_FAN_MODE,
        {TargetKey.ENTITY_ID: entity_id, ATTR_FAN_MODE: fan_mode},
        blocking=True,
    )


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize("fan_mode", ["auto", "circulate", "on"])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_fan_mode(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    fan_mode: str,
) -> None:
    """Setting a fan mode sends it to the zone."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)

    with patch.object(lennox_zone, "setFanMode") as set_fan_mode:
        await _set_fan_mode(hass, entity_id, fan_mode)

    set_fan_mode.assert_awaited_once_with(fan_mode)


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_fan_mode_zone_disabled(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """A zone disabled by central zoning has no fan mode feature, so the service is rejected."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)
    await send_lennox_message(CENTRAL_MODE)

    with patch.object(lennox_zone, "setFanMode") as set_fan_mode, pytest.raises(ServiceNotSupported):
        await _set_fan_mode(hass, entity_id, "circulate")

    set_fan_mode.assert_not_called()


@pytest.mark.parametrize("single_setpoint_mode", [False])
@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_climate_set_fan_mode_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending a fan mode are raised as HomeAssistantError."""
    entity_id = entity_registry.async_get_entity_id(Platform.CLIMATE, DOMAIN, ZONE_1_CLIMATE)

    with patch.object(lennox_zone, "setFanMode", side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await _set_fan_mode(hass, entity_id, "circulate")

    assert expected_message in str(excinfo.value)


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
