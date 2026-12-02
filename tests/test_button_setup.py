"""Tests button setup"""

from unittest.mock import Mock

import pytest
from homeassistant.core import HomeAssistant
from lennoxs30api.s30api_async import LENNOX_EQUIPMENT_TYPE_ZONING_CONTROLLER

from custom_components.lennoxs30 import Manager
from custom_components.lennoxs30.button import (
    EquipmentParameterResetButton,
    EquipmentParameterUpdateButton,
    ResetSmartHubButton,
    async_setup_entry,
)
from custom_components.lennoxs30.const import MANAGER


@pytest.mark.asyncio()
async def test_async_button_setup_entry(hass, manager: Manager):
    """Test button setup"""
    entry = manager.config_entry
    hass.data["lennoxs30"] = {}
    hass.data["lennoxs30"][entry.unique_id] = {MANAGER: manager}

    manager.create_equipment_parameters = False
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 0

    manager.create_equipment_parameters = True
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 1

    button_list = async_add_entities.call_args[0][0]
    assert len(button_list) == 2
    assert isinstance(button_list[0], EquipmentParameterUpdateButton)
    assert isinstance(button_list[1], ResetSmartHubButton)


@pytest.mark.asyncio
async def test_async_button_setup_entry_zoning_controller(hass: HomeAssistant, manager_system_04_furn_ac_zoning: Manager) -> None:
    """Test a parameter reset button is created for the zoning controller."""
    manager = manager_system_04_furn_ac_zoning
    system = manager.api.system_list[0]
    entry = manager.config_entry
    hass.data["lennoxs30"] = {}
    hass.data["lennoxs30"][entry.unique_id] = {MANAGER: manager}

    manager.create_equipment_parameters = False
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 0

    manager.create_equipment_parameters = True
    async_add_entities = Mock()
    await async_setup_entry(hass, entry, async_add_entities)
    assert async_add_entities.called == 1

    button_list = async_add_entities.call_args[0][0]
    assert len(button_list) == 3
    assert isinstance(button_list[0], EquipmentParameterUpdateButton)
    assert isinstance(button_list[1], ResetSmartHubButton)
    assert isinstance(button_list[2], EquipmentParameterResetButton)
    assert button_list[2].equipment.equipment_id == 3
    assert button_list[2].equipment.equipType == LENNOX_EQUIPMENT_TYPE_ZONING_CONTROLLER
    assert len([eq for eq in system.equipment.values() if eq.equipType != LENNOX_EQUIPMENT_TYPE_ZONING_CONTROLLER]) == 3
