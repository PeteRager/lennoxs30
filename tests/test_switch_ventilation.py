"""Tests for the ventilation switch."""

from unittest.mock import MagicMock, patch

from lennoxs30api.s30api_async import LENNOX_VENTILATION_DAMPER, lennox_system
from lennoxs30api.s30exception import S30Exception
import pytest

from custom_components.lennoxs30 import DOMAIN
from custom_components.lennoxs30.const import VENTILATION_EQUIPMENT_ID
from custom_components.lennoxs30.switch import S30VentilationSwitch
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN, SwitchService
from homeassistant.const import STATE_OFF, STATE_ON, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er

from tests.conftest import LOCAL_SYSTEM_ID, LennoxMessageSender, lennox_messages_with_files
from tests.ha_compat import TargetKey

VENTILATION_UNIQUE_ID = "HD21212121_VST"


@pytest.fixture(name="platform_switch", autouse=True)
def platform_switch_fixture():
    """Only load the switch platform."""
    with patch("custom_components.lennoxs30.PLATFORMS", [Platform.SWITCH]):
        yield


@pytest.fixture(name="lennox_messages")
def lennox_messages_fixture() -> list[dict]:
    """Report a ventilation damper so the ventilation switch is registered."""
    damper_message = {
        "SenderID": LOCAL_SYSTEM_ID,
        "MessageType": "PropertyChange",
        "Data": {"system": {"config": {"options": {"ventilation": {"unitType": LENNOX_VENTILATION_DAMPER}}}}},
    }
    return [*lennox_messages_with_files(), damper_message]


@pytest.mark.parametrize(
    ("mode", "remaining_time", "expected"),
    [("on", 0, STATE_ON), ("off", 0, STATE_OFF), ("off", 100, STATE_ON)],
    ids=["always_on", "off", "timed"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_state_follows_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    mode: str,
    remaining_time: int,
    expected: str,
) -> None:
    """The switch is on when ventilation is always on or running a timed cycle."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, VENTILATION_UNIQUE_ID)
    assert entity_id is not None

    await send_lennox_message({"system": {"config": {"ventilationMode": mode}, "status": {"ventilationRemainingTime": remaining_time}}})

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == expected


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_attributes_follow_system(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
) -> None:
    """Timed ventilation exposes the remaining time and runtime reported by the S30."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, VENTILATION_UNIQUE_ID)

    await send_lennox_message(
        {
            "system": {
                "config": {"ventilationMode": "off"},
                "status": {"ventilationRemainingTime": 100, "ventilatingUntilTime": 1234, "diagVentilationRuntime": 9191},
            }
        }
    )

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["ventilationRemainingTime"] == 100
    assert state.attributes["ventilatingUntilTime"] == 1234
    assert state.attributes["diagVentilationRuntime"] == 9191
    assert state.attributes["alwaysOn"] is False
    assert state.attributes["timed"] is True


@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_turn_on(hass: HomeAssistant, entity_registry: er.EntityRegistry) -> None:
    """Turning the switch on starts always-on ventilation."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, VENTILATION_UNIQUE_ID)

    with patch.object(lennox_system, "ventilation_on") as ventilation_on:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SwitchService.TURN_ON,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )
        ventilation_on.assert_awaited_once()


@pytest.mark.parametrize(
    ("mode", "remaining_time", "expected_off_calls", "expected_timed_calls"),
    [
        ("on", 0, 1, 0),
        ("off", 100, 0, 1),
        ("on", 100, 1, 1),
        ("off", 0, 0, 0),
    ],
    ids=["always_on", "timed", "always_on_and_timed", "already_off"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_turn_off_stops_active_modes(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    mode: str,
    remaining_time: int,
    expected_off_calls: int,
    expected_timed_calls: int,
) -> None:
    """Turning off clears always-on and/or timed ventilation, only where it is active."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, VENTILATION_UNIQUE_ID)
    await send_lennox_message({"system": {"config": {"ventilationMode": mode}, "status": {"ventilationRemainingTime": remaining_time}}})

    with (
        patch.object(lennox_system, "ventilation_off") as ventilation_off,
        patch.object(lennox_system, "ventilation_timed") as ventilation_timed,
    ):
        await hass.services.async_call(
            SWITCH_DOMAIN,
            SwitchService.TURN_OFF,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )

    assert ventilation_off.await_count == expected_off_calls
    assert ventilation_timed.await_count == expected_timed_calls
    if expected_timed_calls:
        ventilation_timed.assert_awaited_once_with(0)


@pytest.mark.parametrize(
    ("service", "method", "mode"),
    [(SwitchService.TURN_ON, "ventilation_on", "off"), (SwitchService.TURN_OFF, "ventilation_off", "on")],
    ids=["turn_on", "turn_off"],
)
@pytest.mark.parametrize(
    ("error", "expected_message"),
    [
        (S30Exception("This is the error", 100, 200), "This is the error"),
        (Exception("This is the error"), "unexpected"),
    ],
    ids=["s30_exception", "unexpected_exception"],
)
@pytest.mark.usefixtures("load_lennox_config_entry")
async def test_ventilation_command_error(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    send_lennox_message: LennoxMessageSender,
    service: SwitchService,
    method: str,
    mode: str,
    error: Exception,
    expected_message: str,
) -> None:
    """Failures sending the ventilation command are raised as HomeAssistantError naming the switch."""
    entity_id = entity_registry.async_get_entity_id(Platform.SWITCH, DOMAIN, VENTILATION_UNIQUE_ID)
    await send_lennox_message({"system": {"config": {"ventilationMode": mode}}})

    with patch.object(lennox_system, method, side_effect=error), pytest.raises(HomeAssistantError) as excinfo:
        await hass.services.async_call(
            SWITCH_DOMAIN,
            service,
            {TargetKey.ENTITY_ID: entity_id},
            blocking=True,
        )

    assert expected_message in str(excinfo.value)
    assert "_ventilation" in str(excinfo.value)


@pytest.mark.parametrize(
    ("equip_device_map", "expected_name"),
    [
        pytest.param(None, "HD21212121", id="no_device_map"),
        pytest.param({}, "HD21212121", id="no_ventilation_device"),
        pytest.param(
            {VENTILATION_EQUIPMENT_ID: MagicMock(unique_name="ventilation_device")}, "ventilation_device", id="ventilation_device"
        ),
    ],
)
def test_ventilation_device_info(equip_device_map: dict | None, expected_name: str) -> None:
    """The switch attaches to the ventilation device, falling back to the system device when it is unavailable."""
    system = MagicMock(sysId="sys1", unique_id="HD21212121")
    manager = MagicMock()
    manager.system_equip_device_map = {} if equip_device_map is None else {system.sysId: equip_device_map}

    entity = S30VentilationSwitch(MagicMock(), manager, system)

    assert entity.device_info["identifiers"] == {(DOMAIN, expected_name)}
