"""Tests the equipment parameter reset button."""
# pylint: disable=line-too-long
# pylint: disable=missing-function-docstring
# pylint: disable=protected-access
# pylint: disable=invalid-name

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from lennoxs30api.s30api_async import (
    LENNOX_EQUIPMENT_TYPE_ZONING_CONTROLLER,
    lennox_equipment,
    lennox_system,
)

from custom_components.lennoxs30 import Manager
from custom_components.lennoxs30.button import EquipmentParameterResetButton
from custom_components.lennoxs30.const import (
    LENNOX_DOMAIN,
    UNIQUE_ID_SUFFIX_PARAMETER_RESET_BUTTON,
)
from tests.conftest import (
    conf_test_button_info_async_press,
    conf_test_exception_handling,
    conftest_base_entity_availability,
)


def zoning_controller(system: lennox_system) -> lennox_equipment:
    equipment = system.equipment[3]
    assert equipment.equipType == LENNOX_EQUIPMENT_TYPE_ZONING_CONTROLLER
    return equipment


@pytest.mark.asyncio
async def test_button_parameter_reset_unique_id(hass: HomeAssistant, manager_system_04_furn_ac_zoning: Manager) -> None:
    manager = manager_system_04_furn_ac_zoning
    system: lennox_system = manager.api.system_list[0]
    equipment = zoning_controller(system)
    button = EquipmentParameterResetButton(hass, manager, system, equipment)
    assert button.unique_id == (f"{system.unique_id}{UNIQUE_ID_SUFFIX_PARAMETER_RESET_BUTTON}_3").replace("-", "")


@pytest.mark.asyncio
async def test_button_parameter_reset_name(hass: HomeAssistant, manager_system_04_furn_ac_zoning: Manager) -> None:
    manager = manager_system_04_furn_ac_zoning
    system: lennox_system = manager.api.system_list[0]
    equipment = zoning_controller(system)
    button = EquipmentParameterResetButton(hass, manager, system, equipment)
    assert button.name == f"{system.name}_Zoning_Controller_(zone_1_to_4)_parameter_reset"


@pytest.mark.asyncio
async def test_button_parameter_reset_subscription(hass: HomeAssistant, manager_system_04_furn_ac_zoning: Manager) -> None:
    manager = manager_system_04_furn_ac_zoning
    system: lennox_system = manager.api.system_list[0]
    equipment = zoning_controller(system)
    button = EquipmentParameterResetButton(hass, manager, system, equipment)
    await button.async_added_to_hass()
    conftest_base_entity_availability(manager, system, button)


@pytest.mark.asyncio
async def test_button_parameter_reset_async_press(
    hass: HomeAssistant, manager_system_04_furn_ac_zoning: Manager, caplog: pytest.LogCaptureFixture
) -> None:
    manager = manager_system_04_furn_ac_zoning
    system: lennox_system = manager.api.system_list[0]
    equipment = zoning_controller(system)
    button = EquipmentParameterResetButton(hass, manager, system, equipment)

    manager.parameter_safety_turn_off(system.sysId)
    with patch.object(system, "reset_equipment_parameters") as reset_equipment_parameters:
        await button.async_press()
        assert reset_equipment_parameters.call_count == 1
        assert len(reset_equipment_parameters.await_args[0]) == 1
        assert reset_equipment_parameters.await_args[0][0] == equipment.equipment_id

    manager.parameter_safety_turn_on(system.sysId)

    with patch.object(system, "reset_equipment_parameters") as reset_equipment_parameters:
        ex: HomeAssistantError = None
        try:
            await button.async_press()
        except HomeAssistantError as e:
            ex = e
        assert ex is not None
        assert reset_equipment_parameters.call_count == 0
        s = str(ex)
        assert "Unable to parameter reset" in s
        assert button.name in s
        assert "safety switch is on" in s

    manager.parameter_safety_turn_off(system.sysId)
    await conf_test_exception_handling(system, "reset_equipment_parameters", button, button.async_press)
    await conf_test_button_info_async_press(system, "reset_equipment_parameters", button, caplog)


@pytest.mark.asyncio
async def test_button_parameter_reset_device_info(hass: HomeAssistant, manager_system_04_furn_ac_zoning: Manager) -> None:
    manager = manager_system_04_furn_ac_zoning
    system: lennox_system = manager.api.system_list[0]
    equipment = zoning_controller(system)
    await manager.create_devices()
    button = EquipmentParameterResetButton(hass, manager, system, equipment)

    device = manager.system_equip_device_map[system.sysId][equipment.equipment_id]
    assert device.unique_name != system.unique_id
    identifiers = button.device_info["identifiers"]
    assert len(identifiers) == 1
    for ids in identifiers:
        assert ids[0] == LENNOX_DOMAIN
        assert ids[1] == device.unique_name


def test_button_parameter_reset_entity_category(hass: HomeAssistant, manager_system_04_furn_ac_zoning: Manager) -> None:
    manager = manager_system_04_furn_ac_zoning
    system: lennox_system = manager.api.system_list[0]
    equipment = zoning_controller(system)
    button = EquipmentParameterResetButton(hass, manager, system, equipment)
    assert button.entity_category == "config"
